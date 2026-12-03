// FICHIER COPIÉ depuis shared/cm-core/api-base.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { ALL, APP_HEADER, APP_ID, ApiError, LANG_HEADER, apiErrorOf, apiHeaders, jsonInit, scopeQuery } from './api-base.ts'
import type { Translate } from './i18n.ts'

// Traducteur espion (pas nommé `t` : i18n:check lirait ses appels comme des textes) : relève la clé et ses valeurs,
// et rend « EN:clé » rempli, pour voir que le repli passe bien par la traduction avec ses {valeurs}.
const asked: { key: string; vars?: Record<string, unknown> }[] = []
const tr: Translate = (key, vars) => {
  asked.push({ key, vars })
  return 'EN:' + key.replace(/\{(\w+)\}/g, (_, n) => String(vars?.[n] ?? ''))
}
const err = (status: number, body: unknown) => { asked.length = 0; return apiErrorOf(status, body, tr) }

test('ApiError : statut, message, détail ; une vraie Error', () => {
  const e = new ApiError(409, 'Déjà connecté', { code: 'account_taken' })
  assert.ok(e instanceof Error)
  assert.ok(e instanceof ApiError)
  assert.equal(e.status, 409)
  assert.equal(e.message, 'Déjà connecté')
  assert.deepEqual(e.data, { code: 'account_taken' })
  assert.equal(new ApiError(0, 'x').data, undefined)
})

test('erreur : detail chaîne = message du serveur, jamais retraduit', () => {
  assert.deepEqual(err(404, { detail: 'Compte introuvable' }), { message: 'Compte introuvable' })
  assert.equal(asked.length, 0)
})

test('erreur : detail objet avec message → message et data', () => {
  const taken = err(409, { detail: { message: 'Déjà connecté', code: 'account_taken', claim_token: 'k' } })
  assert.equal(taken.message, 'Déjà connecté')
  assert.deepEqual(taken.data, { message: 'Déjà connecté', code: 'account_taken', claim_token: 'k' })
  assert.equal(asked.length, 0)
  // Objet sans message : on passe aux replis.
  assert.equal(err(400, { detail: { code: 'x' } }).message, 'EN:Erreur 400')
})

test('erreur : liste pydantic → « Champ invalide » traduit avec sa valeur', () => {
  const r = err(422, { detail: [{ msg: 'trop long', loc: ['body', 'title'] }] })
  assert.equal(r.message, 'EN:Champ invalide : trop long')
  assert.deepEqual(asked, [{ key: 'Champ invalide : {detail}', vars: { detail: 'trop long' } }])
  assert.equal(r.data, undefined)
  // Liste vide : replis.
  assert.equal(err(422, { detail: [] }).message, 'EN:Erreur 422')
})

test('erreur : message à la racine du corps', () => {
  assert.deepEqual(err(400, { message: 'Format refusé' }), { message: 'Format refusé' })
  assert.equal(err(400, { message: 3 }).message, 'EN:Erreur 400')
  assert.equal(err(400, { message: '' }).message, 'EN:Erreur 400')
})

test('erreur : replis traduits selon le statut (réseau, 429, 5xx, autre)', () => {
  assert.equal(err(0, null).message, 'EN:Connexion impossible : vérifiez votre réseau.')
  assert.equal(err(429, 'x').message, 'EN:Trop de tentatives : réessayez dans un moment.')
  assert.equal(err(500, null).message, 'EN:Le serveur ne répond pas : réessayez dans un moment.')
  assert.equal(err(502, '<html>').message, 'EN:Le serveur ne répond pas : réessayez dans un moment.')
  assert.equal(err(503, {}).message, 'EN:Le serveur ne répond pas : réessayez dans un moment.')
  const other = err(418, null)
  assert.equal(other.message, 'EN:Erreur 418')
  // La clé est le modèle, la valeur part à côté : le dictionnaire anglais la trouve (bug corrigé de l'app).
  assert.deepEqual(asked, [{ key: 'Erreur {status}', vars: { status: 418 } }])
  // Le serveur passe toujours avant les replis.
  assert.equal(err(503, { detail: 'Maintenance en cours' }).message, 'Maintenance en cours')
  assert.equal(err(429, { detail: 'Attendez 30 s' }).message, 'Attendez 30 s')
})

test('jsonInit : corps en JSON, rien sans corps', () => {
  assert.deepEqual(jsonInit('POST', { a: 1 }), { method: 'POST', body: '{"a":1}' })
  assert.deepEqual(jsonInit('DELETE'), { method: 'DELETE', body: undefined })
  assert.deepEqual(jsonInit('PUT', null), { method: 'PUT', body: 'null' })
  assert.deepEqual(jsonInit('POST', {}), { method: 'POST', body: '{}' })
})

test('scopeQuery : un tiroir seul (nombre) ou rien', () => {
  assert.equal(scopeQuery(null), '')
  assert.equal(scopeQuery(-3), '?org_id=-3')
  assert.equal(scopeQuery(0), '?org_id=0')
  assert.equal(scopeQuery(null, { days: 30 }), '?days=30')
})

test('scopeQuery : tiroir puis compte, à défaut groupe', () => {
  assert.equal(scopeQuery({ org: null, group: null }), '')
  assert.equal(scopeQuery({ org: -3, group: 5 }), '?org_id=-3&group_id=5')
  assert.equal(scopeQuery({ org: -3, group: 5, account: 'tiktok:12' }), '?org_id=-3&account=tiktok%3A12')
  assert.equal(scopeQuery({ org: null, group: 5 }), '?group_id=5')
  assert.equal(scopeQuery({ org: null, group: null, account: 'youtube:2' }, { days: 7 }), '?account=youtube%3A2&days=7')
})

test('scopeQuery : vue combinée (scope du site, sel de l’app) → seulement scope=', () => {
  assert.equal(scopeQuery(ALL), '?scope=all')
  assert.equal(scopeQuery({ org: -3, group: 5, account: 'tiktok:1', scope: 'group:3,group:5' }), '?scope=group%3A3%2Cgroup%3A5')
  assert.equal(scopeQuery({ org: -3, group: 5, sel: ['group:3', 'acc:tiktok:7'] }, { limit: 30 }), '?scope=group%3A3%2Cacc%3Atiktok%3A7&limit=30')
  // scope l'emporte sur sel ; sel vide : pas de vue combinée.
  assert.equal(scopeQuery({ org: null, group: null, scope: 'all', sel: ['group:3'] }), '?scope=all')
  assert.equal(scopeQuery({ org: -3, group: null, sel: [] }), '?org_id=-3')
  assert.equal(scopeQuery({ org: -3, group: null, scope: '' }), '?org_id=-3')
})

test('scopeQuery : paramètres vides ou absents ignorés, espace en « + »', () => {
  assert.equal(scopeQuery(-3, { q: '', cursor: undefined, limit: 0, sort: 'views' }), '?org_id=-3&limit=0&sort=views')
  assert.equal(scopeQuery(null, { q: 'mon chat' }), '?q=mon+chat')
  assert.equal(scopeQuery(null, { q: '', cursor: undefined }), '')
})

test('en-têtes : langue, et client seulement s’il est donné', () => {
  assert.equal(LANG_HEADER, 'X-Chapote-Lang')
  assert.equal(APP_HEADER, 'X-Chapote-App')
  assert.deepEqual(APP_ID, { web: 'cm', mobile: 'cm-mobile' })
  assert.deepEqual(apiHeaders('en', APP_ID.web), { 'X-Chapote-App': 'cm', 'X-Chapote-Lang': 'en' })
  assert.deepEqual(apiHeaders('fr', APP_ID.mobile), { 'X-Chapote-App': 'cm-mobile', 'X-Chapote-Lang': 'fr' })
  assert.deepEqual(apiHeaders('fr'), { 'X-Chapote-Lang': 'fr' })
})
