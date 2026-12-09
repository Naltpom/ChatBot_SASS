import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { BetaAdmin, BetaRisk, BetaRow } from '../api.ts'
import {
  authMethodBadge, captchaLabel, confirmationBadge, deviceLabel, filterCounts, originLabel, placeLabel, removeRefusal,
  riskBadge, riskReasons, rowNetworks, rowStep, toggleId, withRisk, withoutRow,
} from './beta-admin-logic.ts'

test('méthode d’inscription : Google, Apple, E-mail', () => {
  assert.deepEqual(authMethodBadge('google'), { label: 'Google', tone: 'method' })
  assert.deepEqual(authMethodBadge('apple'), { label: 'Apple', tone: 'method' })
  assert.deepEqual(authMethodBadge('local'), { label: 'E-mail', tone: 'method' })
})

test('méthode inconnue : « Autre », neutre', () => {
  assert.deepEqual(authMethodBadge('facebook'), { label: 'Autre', tone: 'neutral' })
  assert.deepEqual(authMethodBadge('GOOGLE'), { label: 'Autre', tone: 'neutral' })
})

test('méthode absente de la réponse : pas de pastille', () => {
  assert.equal(authMethodBadge(undefined), null)
  assert.equal(authMethodBadge(null), null)
  assert.equal(authMethodBadge(''), null)
})

test('adresse e-mail confirmée ou non', () => {
  assert.deepEqual(confirmationBadge(true), { label: 'Confirmé', tone: 'ok' })
  assert.deepEqual(confirmationBadge(false), { label: 'Non confirmé', tone: 'warn' })
  assert.equal(confirmationBadge(undefined), null)
  assert.equal(confirmationBadge(null), null)
})

test('pastille de risque : faible neutre, à surveiller orange, suspect rouge', () => {
  assert.deepEqual(riskBadge({ level: 'low', suspect: false }), { label: 'Risque faible', tone: 'low' })
  assert.deepEqual(riskBadge({ level: 'watch', suspect: false }), { label: 'À surveiller', tone: 'watch' })
  assert.deepEqual(riskBadge({ level: 'suspect', suspect: true }), { label: 'Suspect', tone: 'suspect' })
})

test('pastille de risque : le marquage de l’admin prime sur le score', () => {
  assert.deepEqual(riskBadge({ level: 'low', suspect: true }), { label: 'Suspect', tone: 'suspect' })
  assert.deepEqual(riskBadge({ level: 'suspect', suspect: false }), { label: 'Pas suspect', tone: 'neutral' })
})

test('pastille de risque : niveau inconnu neutre, pas de relevé : pas de pastille', () => {
  assert.deepEqual(riskBadge({ level: 'extreme' as BetaRisk['level'], suspect: false }), { label: 'Risque inconnu', tone: 'neutral' })
  assert.equal(riskBadge(null), null)
  assert.equal(riskBadge(undefined), null)
})

test('raisons du score : une phrase par code, les plus lourdes d’abord, code inconnu tel quel', () => {
  const r = riskReasons([{ code: 'burst', points: 1 }, { code: 'nouveau_code', points: 2 }, { code: 'automation_ua', points: 3 }])
  assert.deepEqual(r.map(x => [x.points, x.known]), [[3, true], [2, false], [1, true]])
  assert.equal(r[0].label, 'Navigateur absent ou automatisé (robot, script).')
  assert.equal(r[1].label, 'nouveau_code')
  assert.deepEqual(riskReasons(null), [])
})

test('raisons du score : chaque code de l’API a sa phrase', () => {
  const codes = ['guard_would_reject', 'unprotected_client', 'no_captcha', 'disposable_email', 'same_subnet', 'burst', 'geo_mismatch', 'automation_ua']
  for (const code of codes) assert.equal(riskReasons([{ code, points: 1 }])[0].known, true, code)
})

test('détail du relevé : anti-robot, appareil, page d’origine', () => {
  assert.deepEqual(captchaLabel('verified'), { label: 'Vérifié', known: true })
  assert.deepEqual(captchaLabel('absent'), { label: 'Absent', known: true })
  assert.deepEqual(captchaLabel('failed'), { label: 'Refusé (en observation)', known: true })
  assert.deepEqual(captchaLabel('autre'), { label: 'autre', known: false })
  assert.equal(captchaLabel(null), null)
  assert.deepEqual(deviceLabel('desktop'), { label: 'Ordinateur', known: true })
  assert.deepEqual(originLabel('login'), { label: 'Page de connexion', known: true })
  assert.deepEqual(originLabel('ailleurs'), { label: 'ailleurs', known: false })
})

test('détail du relevé : ville et pays dans la langue du site', () => {
  assert.equal(placeLabel('FR', 'Paris', 'fr'), 'Paris, France')
  assert.equal(placeLabel('de', null, 'en'), 'Germany')
  assert.equal(placeLabel(null, null, 'fr'), null)
})

const risk = (suspect: boolean, source: BetaRisk['suspect_source'] = null): BetaRisk => ({
  level: 'low', score: 0, reasons: [], suspect, suspect_source: source, kind: 'signup', method: 'google', app: 'cm',
  country: null, city: null, ip_prefix: null, ua: { browser: null, os: null, device: null }, langs: [], tz: null,
  origin: 'register', select_by: null, azp: null, captcha: 'absent', elapsed_ms: null, same_subnet_24h: 0, created_at: null,
})
const row = (user_id: number, r: BetaRisk | null) => ({ user_id, risk: r }) as BetaRow
const admin = (rows: BetaRow[], suspect?: number) => ({ rows, stats: { suspect } }) as unknown as BetaAdmin

test('« Marquer suspect » / « Pas suspect » : ligne et chiffre des suspects mis à jour', () => {
  const data = admin([row(1, risk(false)), row(2, risk(true, 'score'))], 1)
  const marked = withRisk(data, 1, risk(true, 'admin'))
  assert.equal(marked.rows[0].risk?.suspect_source, 'admin')
  assert.equal(marked.stats.suspect, 2)
  assert.equal(withRisk(marked, 2, risk(false, 'admin')).stats.suspect, 1)
  assert.equal(withRisk(data, 99, risk(true)), data)
})

test('« Retirer » : ligne enlevée, chiffre des suspects recalculé', () => {
  const data = admin([row(1, risk(true, 'admin')), row(2, null)], 1)
  const left = withoutRow(data, 1)
  assert.deepEqual(left.rows.map(r => r.user_id), [2])
  assert.equal(left.stats.suspect, 0)
  assert.equal(withoutRow(data, 2).stats.suspect, 1)
  assert.equal(withoutRow(admin([row(3, risk(true))]), 3).stats.suspect, undefined)
})

test('« Retirer » refusé : 409 not_removable et already_removed reconnus, le reste laissé au message de l’API', () => {
  assert.equal(removeRefusal({ status: 409, data: { code: 'not_removable' } }), 'not_removable')
  assert.equal(removeRefusal({ status: 409, data: { code: 'already_removed' } }), 'already_removed')
  assert.equal(removeRefusal({ status: 409, data: { code: 'autre' } }), null)
  assert.equal(removeRefusal({ status: 400, data: { code: 'already_removed' } }), null)
  assert.equal(removeRefusal({ status: 404 }), null)
  assert.equal(removeRefusal(null), null)
})

test('nombres des filtres : tous = confirmés + non confirmés, suspects ; Android, Bêta, En attente sans nombre', () => {
  assert.deepEqual(filterCounts({ total: 23, unconfirmed: 2, suspect: 3 }), { '': 25, waiting: null, android: null, beta: null, suspect: 3 })
  assert.equal(filterCounts({ total: 23 })[''], 23)
  assert.equal(filterCounts({ total: 0 }).suspect, null)
  assert.equal(filterCounts({ total: 0, suspect: 0 }).suspect, 0)
})

test('étape du questionnaire : bornée, finalisée sans étape comptée comme finie', () => {
  assert.equal(rowStep({ step: 3, filled_at: null }, 7), 3)
  assert.equal(rowStep({ step: 12, filled_at: null }, 7), 7)
  assert.equal(rowStep({ step: -1, filled_at: null }, 7), 0)
  assert.equal(rowStep({ step: undefined as unknown as number, filled_at: '2026-12-01T10:00:00Z' }, 7), 7)
  assert.equal(rowStep({ step: undefined as unknown as number, filled_at: null }, 7), 0)
})

test('réseaux : liste du questionnaire, sinon champs fixes remplis', () => {
  const nets = [{ p: 'threads' as const, h: 'marie' }]
  assert.deepEqual(rowNetworks({ networks: nets, instagram: 'x', tiktok: null, youtube: null }), nets)
  assert.deepEqual(rowNetworks({ networks: [], instagram: 'ig', tiktok: null, youtube: '@yt' }),
    [{ p: 'instagram', h: 'ig' }, { p: 'youtube', h: '@yt' }])
  assert.deepEqual(rowNetworks({ networks: [], instagram: null, tiktok: null, youtube: null }), [])
})

test('lignes dépliées : ajout, retrait, ensemble d’origine intact', () => {
  const open = new Set([1])
  assert.deepEqual([...toggleId(open, 2)].sort(), [1, 2])
  assert.deepEqual([...toggleId(open, 1)], [])
  assert.deepEqual([...open], [1])
})
