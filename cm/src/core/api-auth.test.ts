// FICHIER COPIÉ depuis shared/cm-core/api-auth.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Compte et sécurité : chemins, méthodes et corps EXACTS (transport factice), défi du second facteur, corps des
// connexions. Le texte des chemins /api/auth/… ne doit pas changer : l'app choisit le domaine d'après lui.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { CallInit, Transport } from './api-base.ts'
import {
  authCalls, codeLoginBody, codeLoginPath, DELETE_ACCOUNT_PATH, FORGOT_PASSWORD_PATH, GOOGLE_LOGIN_PATH, isChallenge, LOGIN_PATH, loginBody, LOGOUT_PATH,
  REGISTER_PATH, registerBody, securityCalls,
} from './api-auth.ts'

function fake() {
  const sent: [string, string, string | undefined][] = []
  const t: Transport = {
    call: async <T>(path: string, init?: CallInit) => { sent.push([init?.method ?? 'GET', path, init?.body]); return {} as T },
    callPage: async <T>(path: string) => { sent.push(['PAGE', path, undefined]); return { items: [] as T[], next: null } },
  }
  return { api: { ...authCalls(t), ...securityCalls(t) }, sent }
}

test('compte : moi, nom, mot de passe, lien oublié, double authentification, appareils, identité', async () => {
  const { api, sent } = fake()
  await api.getMe()
  await api.saveName('Nathan')
  await api.changePassword('a', 'b')
  await api.forgotPassword('a@x.fr')
  await api.get2fa()
  await api.getSessions()
  await api.revokeSession({ kind: 'mobile', id: 3 })
  await api.revokeOtherSessions()
  await api.revokeTrusted(4)
  await api.totpSetup()
  await api.totpEnable('123456')
  await api.totpDisable('123456')
  await api.regenerateCodes('123456')
  await api.removePasskey(5)
  await api.getIdentity()
  await api.putIdentity({ first_name: 'A', last_name: 'B', birth_date: '2000-01-01', accept_terms: true })
  await api.deleteAccount('secret')
  await api.deleteAccount()
  assert.deepEqual(sent, [
    ['GET', '/api/auth/me', undefined],
    ['PATCH', '/api/auth/me', '{"name":"Nathan"}'],
    ['POST', '/api/auth/password', '{"current_password":"a","new_password":"b"}'],
    ['POST', '/api/auth/password/forgot', '{"email":"a@x.fr"}'],
    ['GET', '/api/auth/2fa/status', undefined],
    ['GET', '/api/auth/sessions', undefined],
    ['DELETE', '/api/auth/sessions/mobile/3', undefined],
    ['POST', '/api/auth/sessions/revoke-others', undefined],
    ['DELETE', '/api/auth/trusted-devices/4', undefined],
    ['POST', '/api/auth/2fa/totp/setup', undefined],
    ['POST', '/api/auth/2fa/totp/enable', '{"code":"123456"}'],
    ['POST', '/api/auth/2fa/totp/disable', '{"code":"123456"}'],
    ['POST', '/api/auth/2fa/recovery/regenerate', '{"code":"123456"}'],
    ['DELETE', '/api/auth/2fa/webauthn/credentials/5', undefined],
    ['GET', '/api/cm/mobile/identity', undefined],
    ['PUT', '/api/cm/mobile/identity', '{"first_name":"A","last_name":"B","birth_date":"2000-01-01","accept_terms":true}'],
    // Suppression : mot de passe d'un compte à mot de passe, corps vide pour Google ou Apple.
    ['DELETE', DELETE_ACCOUNT_PATH, '{"password":"secret"}'],
    ['DELETE', '/api/auth/me', '{}'],
  ])
})

test('connexion : chemins et corps communs (le texte des chemins ne change pas)', () => {
  assert.deepEqual([LOGIN_PATH, REGISTER_PATH, GOOGLE_LOGIN_PATH, FORGOT_PASSWORD_PATH, LOGOUT_PATH],
    ['/api/auth/login', '/api/auth/register', '/api/auth/google', '/api/auth/password/forgot', '/api/auth/logout'])
  assert.equal(JSON.stringify(loginBody('a@x.fr', 'p')), '{"email":"a@x.fr","password":"p"}')
  assert.equal(JSON.stringify(registerBody('a', 'a@x.fr', 'p')), '{"name":"a","email":"a@x.fr","password":"p","account_type":"perso","invites":[]}')
  assert.equal(codeLoginPath(false), '/api/auth/2fa/login/totp')
  assert.equal(codeLoginPath(true), '/api/auth/2fa/login/recovery')
  // Le site envoie « C'est mon appareil » ; l'app ne l'envoie pas (jeton d'appareil).
  assert.equal(JSON.stringify(codeLoginBody('c', '123456', false)), '{"challenge":"c","code":"123456","remember_device":false}')
  assert.equal(JSON.stringify(codeLoginBody('c', '123456')), '{"challenge":"c","code":"123456"}')
})

test('isChallenge : seulement un vrai défi (twofa_required à true et un challenge)', () => {
  assert.equal(isChallenge({ id: 1, email: 'a@t.dev', twofa_required: false }), false)
  assert.equal(isChallenge({ twofa_required: true, challenge: 'c', methods: { totp: true, passkey: false, recovery: true } }), true)
  assert.equal(isChallenge({ twofa_required: true }), false)
  assert.equal(isChallenge(null), false)
})
