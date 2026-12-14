// FICHIER COPIÉ depuis shared/cm-core/apps/espace/settings/account-deletion.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  DELETION_DAYS, PRIVACY_EMAIL, REAUTH_MINUTES, deletionDone, deletionErrorCode, deletionErrorOutcome, deletionFallback,
  deletionFallsBackToEmail, deletionMethod, deletionNeedsPassword, deletionOutcome, deletionReauthHint, deletionRequest,
  deletionWarning,
} from './account-deletion.ts'
import type { Translate } from '../../../socle/planning-actions.ts'

const t: Translate = (k, p = {}) => k.replaceAll(/\{(\w+)\}/g, (_, n) => String(p[n] ?? `{${n}}`))

test('délais et adresse annoncés', () => {
  assert.equal(DELETION_DAYS, 7)
  assert.equal(REAUTH_MINUTES, 15)
  assert.equal(PRIVACY_EMAIL, 'rgpd@chapote.fr')
})

test('mot de passe redemandé seulement pour un compte à mot de passe', () => {
  assert.equal(deletionNeedsPassword('form'), true)
  assert.equal(deletionNeedsPassword('local'), true)
  assert.equal(deletionNeedsPassword(null), true)
  assert.equal(deletionNeedsPassword(undefined), true)
  assert.equal(deletionNeedsPassword('google'), false)
  assert.equal(deletionNeedsPassword('apple'), false)
})

test('méthode de compte_supprime : google et apple tels quels, tout le reste en email', () => {
  assert.equal(deletionMethod('google'), 'google')
  assert.equal(deletionMethod('apple'), 'apple')
  assert.equal(deletionMethod('local'), 'email')
  assert.equal(deletionMethod(null), 'email')
  assert.equal(deletionMethod(undefined), 'email')
})

test('avertissement exact, avec le délai', () => {
  assert.equal(deletionWarning(t),
    'Votre compte sera fermé tout de suite et toutes vos données Chapote supprimées sous 7 jours (comptes connectés, planning, bibliothèque, commentaires). C’est le même compte que sur chapote.fr et music : il y sera fermé aussi. C’est définitif.')
})

test('rappel de connexion récente pour Google et Apple seulement', () => {
  const hint = 'Si votre dernière connexion date de plus de 15 minutes, déconnectez-vous puis reconnectez-vous d’abord.'
  assert.equal(deletionReauthHint('google', t), hint)
  assert.equal(deletionReauthHint('apple', t), hint)
  assert.equal(deletionReauthHint('local', t), null)
  assert.equal(deletionReauthHint(null, t), null)
})

test('fin de suppression', () => {
  assert.equal(deletionDone(t), 'Votre compte est fermé. Vos données seront supprimées sous 7 jours.')
})

test('repli par e-mail : réseau, route inconnue, panne du serveur', () => {
  for (const s of [0, 404, 405, 500, 502, 503, 504, 599]) assert.equal(deletionFallsBackToEmail(s), true, String(s))
})

test('pas de repli sur un refus du serveur', () => {
  for (const s of [200, 400, 401, 403, 409, 422, 429, 600]) assert.equal(deletionFallsBackToEmail(s), false, String(s))
})

test('e-mail de demande encodé, avec l’adresse du compte', () => {
  const r = deletionRequest('ana+test@example.com')
  assert.equal(r.to, 'rgpd@chapote.fr')
  assert.equal(r.subject, 'Suppression de mon compte Chapote')
  assert.match(r.body, /Compte : ana\+test@example\.com\n/)
  assert.ok(r.href.startsWith('mailto:rgpd@chapote.fr?subject='))
  const url = new URL(r.href)
  assert.equal(url.searchParams.get('subject'), r.subject)
  assert.equal(url.searchParams.get('body'), r.body)
  assert.ok(!/[\s+]/.test(r.href), 'espaces, retours à la ligne et + encodés')
})

test('e-mail de demande sans adresse connue', () => {
  assert.match(deletionRequest(null).body, /Compte : \n/)
  assert.match(deletionRequest(undefined).body, /Compte : \n/)
})

test('texte et lien du repli', () => {
  const f = deletionFallback('ana@example.com', t)
  assert.equal(f.text, 'Écrivez à rgpd@chapote.fr depuis ana@example.com.')
  assert.equal(f.href, deletionRequest('ana@example.com').href)
  assert.equal(deletionFallback(null, t).text, 'Écrivez à rgpd@chapote.fr depuis .')
})

test('suite d’un échec : second facteur, repli par e-mail ou message du serveur', () => {
  assert.equal(deletionOutcome(403, 'twofa_session_required'), 'stepup')
  assert.equal(deletionOutcome(0, null), 'mailto')
  assert.equal(deletionOutcome(404, undefined), 'mailto')
  assert.equal(deletionOutcome(405, null), 'mailto')
  assert.equal(deletionOutcome(503, 'internal'), 'mailto')
  assert.equal(deletionOutcome(403, 'reauth_failed'), 'message')
  assert.equal(deletionOutcome(403, 'reauth_required'), 'message')
  assert.equal(deletionOutcome(403, 'account_admin'), 'message')
  assert.equal(deletionOutcome(409, 'subscription_active'), 'message')
  assert.equal(deletionOutcome(429, null), 'message')
  assert.equal(deletionOutcome(401, null), 'message')
})

class ApiError extends Error {
  status: number
  data?: Record<string, unknown>
  constructor(status: number, message: string, data?: Record<string, unknown>) { super(message); this.status = status; this.data = data }
}

test('code d’une erreur : refus structuré ou détail en chaîne', () => {
  assert.equal(deletionErrorCode(new ApiError(403, 'Mot de passe incorrect.', { code: 'reauth_failed', message: 'Mot de passe incorrect.' })), 'reauth_failed')
  assert.equal(deletionErrorCode(new ApiError(403, 'twofa_session_required')), 'twofa_session_required')
  assert.equal(deletionErrorCode(new ApiError(409, 'Erreur 409', { message: 'sans code' })), null)
  assert.equal(deletionErrorCode(new ApiError(429, 'Trop de tentatives.')), null)
  assert.equal(deletionErrorCode(null), null)
  assert.equal(deletionErrorCode('texte'), null)
})

test('suite d’une erreur levée par le client HTTP', () => {
  assert.equal(deletionErrorOutcome(new ApiError(403, 'twofa_session_required')), 'stepup')
  assert.equal(deletionErrorOutcome(new ApiError(403, 'Message', { code: 'account_admin', message: 'Message' })), 'message')
  assert.equal(deletionErrorOutcome(new ApiError(409, 'Message', { code: 'subscription_active', message: 'Message' })), 'message')
  assert.equal(deletionErrorOutcome(new ApiError(0, 'Connexion impossible : vérifiez votre réseau.')), 'mailto')
  assert.equal(deletionErrorOutcome(new ApiError(405, 'Erreur 405')), 'mailto')
  assert.equal(deletionErrorOutcome(new ApiError(502, 'Erreur 502')), 'mailto')
})

test('erreur sans statut HTTP (re-vérification du second facteur) : son message, pas de repli par e-mail', () => {
  assert.equal(deletionErrorOutcome(new Error('Activez d’abord la vérification en deux étapes.')), 'message')
  assert.equal(deletionErrorOutcome(new TypeError('Failed to fetch')), 'message')
  assert.equal(deletionErrorOutcome(undefined), 'message')
})
