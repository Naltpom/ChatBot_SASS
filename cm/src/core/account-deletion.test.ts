// FICHIER COPIÉ depuis shared/cm-core/account-deletion.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  DELETION_DAYS, PRIVACY_EMAIL, deletionDone, deletionFallback, deletionFallsBackToEmail, deletionNeedsPassword, deletionRequest,
  deletionSsoHint, deletionWarning, type Translate,
} from './account-deletion.ts'

// Traduction de test : remplace les {valeurs} comme le t() des deux projets, et marque le texte traduit.
const fr: Translate = (s, vars) => s.replace(/\{(\w+)\}/g, (m, k) => (vars && vars[k] != null ? String(vars[k]) : m))
const en: Translate = (s, vars) => `EN:${fr(s, vars)}`

test('revérification : mot de passe pour un compte à mot de passe, rien à saisir pour Google ou Apple', () => {
  assert.equal(deletionNeedsPassword('local'), true)
  assert.equal(deletionNeedsPassword(undefined), true)
  assert.equal(deletionNeedsPassword('google'), false)
  assert.equal(deletionNeedsPassword('apple'), false)
  assert.equal(deletionSsoHint('local', fr), null)
  assert.match(deletionSsoHint('apple', fr) ?? '', /^Compte Apple : .*15 minutes/)
  assert.match(deletionSsoHint('google', fr) ?? '', /^Compte Google/)
})

test('textes passés par la traduction du projet, délai de 7 jours', () => {
  assert.equal(DELETION_DAYS, 7)
  assert.ok(deletionWarning(en).startsWith('EN:Votre compte sera fermé tout de suite'))
  assert.match(deletionWarning(fr), /sous 7 jours/)
  assert.equal(deletionDone(fr), 'Votre compte est fermé. Vos données seront supprimées sous 7 jours.')
  assert.equal(deletionFallback('ana@example.com', fr), 'Écrivez à rgpd@chapote.fr depuis ana@example.com.')
})

test('repli par e-mail : seulement si le serveur ne sait pas supprimer ou ne répond pas', () => {
  for (const s of [0, 404, 405, 500, 502]) assert.equal(deletionFallsBackToEmail(s), true, String(s))
  for (const s of [400, 401, 403, 422, 429]) assert.equal(deletionFallsBackToEmail(s), false, String(s))
})

test('e-mail de repli : adresse RGPD, en français (il part vers l’équipe), compte cité', () => {
  const r = deletionRequest('ana@example.com')
  assert.equal(PRIVACY_EMAIL, 'rgpd@chapote.fr')
  assert.equal(r.to, PRIVACY_EMAIL)
  assert.equal(r.subject, 'Suppression de mon compte Chapote')
  assert.match(r.body, /Compte : ana@example\.com\n/)
  assert.ok(r.href.startsWith('mailto:rgpd@chapote.fr?subject='))
  assert.ok(!deletionRequest(undefined).body.includes('undefined'))
})

test('lien mailto : sujet et corps encodés (espaces, retours à la ligne, @), relus à l’identique', () => {
  const r = deletionRequest('a+b@example.com')
  const [subject, body] = r.href.split('?')[1].split('&').map(p => decodeURIComponent(p.slice(p.indexOf('=') + 1)))
  assert.equal(subject, r.subject)
  assert.equal(body, r.body)
  assert.ok(!/[\s]/.test(r.href), 'aucun espace ni retour à la ligne brut dans le lien')
})
