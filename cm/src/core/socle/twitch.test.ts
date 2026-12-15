// FICHIER COPIÉ depuis shared/cm-core/socle/twitch.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  TWITCH_ERROR_LABEL, TWITCH_RETURN_PATH, isTwitchAuthorizeUrl, readTwitchCallback, twitchErrorCode, twitchErrorLabel, twitchName,
  twitchNeedsReconnect, twitchRubric, twitchStatusView,
} from './twitch.ts'
import { twitchAccountsPath, twitchOAuthPath } from './api-paths.ts'

test('état : « Connectée » pour ok, « À reconnecter » pour reconnect et pour un état inconnu', () => {
  assert.deepEqual(twitchStatusView({ status: 'ok' }), { label: 'Connectée', tone: 'ok' })
  assert.deepEqual(twitchStatusView({ status: 'reconnect' }), { label: 'À reconnecter', tone: 'warn' })
  assert.deepEqual(twitchStatusView({ status: 'revoked' as 'ok' }), { label: 'À reconnecter', tone: 'warn' })
})

test('nom : nom affiché, sinon identifiant de connexion', () => {
  assert.equal(twitchName({ display_name: 'Ma Chaîne', login: 'machaine' }), 'Ma Chaîne')
  assert.equal(twitchName({ display_name: '', login: 'machaine' }), 'machaine')
})

test('erreurs : chaque code du contrat a son libellé, lu dans data.code', () => {
  const codes = ['twitch_disabled', 'twitch_too_many', 'twitch_bad_state', 'twitch_code_invalid', 'twitch_scope_missing',
    'twitch_not_found', 'twitch_reconnect', 'twitch_rate_limited', 'twitch_unavailable']
  assert.deepEqual(Object.keys(TWITCH_ERROR_LABEL).sort(), [...codes].sort())
  for (const code of codes) {
    const e = Object.assign(new Error('message du serveur'), { status: 400, data: { code, message: 'x' } })
    assert.equal(twitchErrorCode(e), code)
    assert.equal(twitchErrorLabel(e), TWITCH_ERROR_LABEL[code as keyof typeof TWITCH_ERROR_LABEL])
  }
})

test('erreurs : autre code, pas de data ou valeur quelconque → null (le message de l’erreur s’affiche)', () => {
  assert.equal(twitchErrorLabel(Object.assign(new Error('x'), { data: { code: 'clip_off' } })), null)
  assert.equal(twitchErrorLabel(Object.assign(new Error('x'), { data: { code: 'toString' } })), null)
  assert.equal(twitchErrorLabel(new Error('x')), null)
  assert.equal(twitchErrorLabel(null), null)
  assert.equal(twitchErrorLabel('twitch_disabled'), null)
})

test('retour : access_denied → annulée, sans code à échanger', () => {
  assert.deepEqual(readTwitchCallback('?error=access_denied&error_description=The+user+denied&state=abc'), { kind: 'cancelled' })
})

test('retour : code et state → échange, valeurs décodées', () => {
  assert.deepEqual(readTwitchCallback('?code=ab%2Fc&scope=channel%3Amanage%3Aclips&state=x.y.z'),
    { kind: 'exchange', code: 'ab/c', state: 'x.y.z' })
  assert.deepEqual(readTwitchCallback('code=1&state=2'), { kind: 'exchange', code: '1', state: '2' })
})

test('retour : autre erreur de Twitch ou réponse incomplète → erreur, sans échange', () => {
  assert.deepEqual(readTwitchCallback('?error=server_error&error_description=Appelez+le+0600000000'),
    { kind: 'error', text: 'Connexion Twitch interrompue ({reason}).', vars: { reason: 'server_error' } })
  const long = readTwitchCallback(`?error=${'x'.repeat(500)}`)
  assert.equal(long.kind === 'error' ? long.vars.reason.length : 0, 120)
  assert.deepEqual(readTwitchCallback('?error=invalid_scope'),
    { kind: 'error', text: 'Connexion Twitch interrompue ({reason}).', vars: { reason: 'invalid_scope' } })
  assert.equal(readTwitchCallback('?code=1').kind, 'error')
  assert.equal(readTwitchCallback('?state=1').kind, 'error')
  assert.equal(readTwitchCallback('').kind, 'error')
  assert.equal(readTwitchCallback('?code=%E0&state=1').kind, 'error')
})

test('adresse d’autorisation : seule la page d’autorisation de id.twitch.tv', () => {
  assert.equal(isTwitchAuthorizeUrl('https://id.twitch.tv/oauth2/authorize?client_id=a&state=b'), true)
  assert.equal(isTwitchAuthorizeUrl('http://id.twitch.tv/oauth2/authorize?client_id=a'), false)
  assert.equal(isTwitchAuthorizeUrl('https://id.twitch.tv.example.com/oauth2/authorize?x=1'), false)
  assert.equal(isTwitchAuthorizeUrl('https://evil.example/https://id.twitch.tv/oauth2/authorize?x=1'), false)
  assert.equal(isTwitchAuthorizeUrl('https://id.twitch.tv/oauth2/token?x=1'), false)
})

test('chemins de l’API et page de retour', () => {
  assert.equal(twitchOAuthPath('start'), '/api/cm/twitch/oauth/start')
  assert.equal(twitchOAuthPath('exchange'), '/api/cm/twitch/oauth/exchange')
  assert.equal(twitchAccountsPath(), '/api/cm/twitch/accounts')
  assert.equal(twitchAccountsPath(7), '/api/cm/twitch/accounts/7')
  assert.equal(TWITCH_RETURN_PATH, '/comptes')
})

test('rubrique de Mes réseaux : chargement, prête, cachée sans Clip Maker ou sans Twitch, erreur sinon', () => {
  assert.equal(twitchRubric(null, null), 'loading')
  assert.equal(twitchRubric({ enabled: true }, null), 'ready')
  assert.equal(twitchRubric({ enabled: false }, null), 'hidden')
  const clipOff = Object.assign(new Error('Clip Maker n’est pas ouvert pour votre compte.'), { status: 403, data: { code: 'clip_off' } })
  assert.equal(twitchRubric(null, clipOff), 'hidden')
  assert.equal(twitchRubric({ enabled: true }, clipOff), 'hidden')
  assert.equal(twitchRubric(null, Object.assign(new Error('x'), { status: 403, data: 'age_blocked' })), 'hidden')
  assert.equal(twitchRubric(null, Object.assign(new Error('x'), { status: 502, data: { code: 'twitch_unavailable' } })), 'error')
  assert.equal(twitchRubric(null, new Error('réseau')), 'error')
})

test('reconnexion proposée pour une chaîne à reconnecter ou d’état inconnu, jamais pour une chaîne connectée', () => {
  assert.equal(twitchNeedsReconnect({ status: 'ok' }), false)
  assert.equal(twitchNeedsReconnect({ status: 'reconnect' }), true)
  assert.equal(twitchNeedsReconnect({ status: 'revoked' as 'ok' }), true)
})
