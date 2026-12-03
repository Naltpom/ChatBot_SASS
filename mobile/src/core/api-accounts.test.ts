// FICHIER COPIÉ depuis shared/cm-core/api-accounts.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Appels des comptes : chemins, méthodes et corps EXACTS d'avant la mise en commun (transport factice), corps du
// début de connexion (Meta / autres, groupe, essai des commentaires), droits du propriétaire.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { CallInit, Transport } from './api-base.ts'
import { accountAdminCalls, accountsCalls, canManage, canReconnect, oauthStartBody, type Account } from './api-accounts.ts'

function fake() {
  const sent: [string, string, string | undefined][] = []
  const t: Transport = {
    call: async <T>(path: string, init?: CallInit) => { sent.push([init?.method ?? 'GET', path, init?.body]); return {} as T },
    callPage: async <T>(path: string) => { sent.push(['PAGE', path, undefined]); return { items: [] as T[], next: null } },
  }
  return { api: { ...accountsCalls(t), ...accountAdminCalls(t) }, sent }
}
const acc = (platform: Account['platform'], id: number, o: Partial<Account> = {}): Account => ({
  platform, id, name: 'n', avatar_url: null, needs_reconnect: false, can_publish: true, stats_available: true, connected_at: null,
  mode: 'api', stats: null, ...o,
})

test('début de connexion : Meta prend le tiroir (et le groupe), les autres disent aussi « app: cm »', () => {
  assert.deepEqual(oauthStartBody('instagram', null), { org_id: null })
  assert.deepEqual(oauthStartBody('facebook', -3, { groupId: 7, commentsTest: true }), { org_id: -3, group_id: 7 })
  assert.deepEqual(oauthStartBody('tiktok', 5), { org_id: 5, app: 'cm' })
  assert.deepEqual(oauthStartBody('youtube', null, { commentsTest: true }), { org_id: null, app: 'cm', comments_test: true })
  assert.deepEqual(oauthStartBody('tiktok', null, { groupId: 2 }), { org_id: null, app: 'cm', group_id: 2 })
})

test('liste, synchronisation, connexion, déconnexion, options du créateur', async () => {
  const { api, sent } = fake()
  await api.getAccounts({ org: -2, group: 4 })
  await api.getAccounts(null, { q: 'a b', sort: 'name', order: 'asc' })
  await api.getAllAccounts()
  await api.syncAccount(-2, acc('tiktok', 3))
  await api.setYoutubeAccount(null, 9, { public_domain_only: true })
  await api.startOAuth('tiktok', null)
  await api.startOAuth('youtube', -1, { commentsTest: true })
  await api.startOAuth('instagram', null, { commentsTest: true })
  await api.startOAuthInGroup('threads', -5, 8)
  await api.startOAuthInGroup('tiktok', null, 8)
  await api.exchangeOAuth('youtube', 'c', 's')
  await api.addRoutineAccount(null, 'kiwi.signal')
  await api.disconnect(-2, acc('tiktok', 3))
  await api.disconnect(-2, acc('instagram', 4))
  await api.creatorInfo(3)
  await api.getCapabilities()
  assert.deepEqual(sent, [
    ['GET', '/api/cm/accounts?org_id=-2&group_id=4', undefined],
    ['GET', '/api/cm/accounts?q=a+b&sort=name&order=asc', undefined],
    ['GET', '/api/cm/accounts?scope=all&disconnected=1', undefined],
    ['POST', '/api/cm/accounts/tiktok/3/sync?org_id=-2', undefined],
    ['PATCH', '/api/cm/accounts/youtube/9', '{"public_domain_only":true}'],
    ['POST', '/api/tiktok/oauth/start', '{"org_id":null,"app":"cm"}'],
    ['POST', '/api/youtube/oauth/start', '{"org_id":-1,"app":"cm","comments_test":true}'],
    ['POST', '/api/cm/instagram/oauth/start', '{"org_id":null}'],
    ['POST', '/api/cm/threads/oauth/start', '{"org_id":-5,"group_id":8}'],
    ['POST', '/api/tiktok/oauth/start', '{"org_id":null,"app":"cm","group_id":8}'],
    ['POST', '/api/youtube/oauth/exchange', '{"code":"c","state":"s"}'],
    ['POST', '/api/cm/instagram/routine-accounts', '{"org_id":null,"username":"kiwi.signal"}'],
    // TikTok et YouTube : sans tiroir dans l'adresse ; Meta : avec.
    ['DELETE', '/api/tiktok/accounts/3', undefined],
    ['DELETE', '/api/cm/instagram/accounts/4?org_id=-2', undefined],
    ['GET', '/api/tiktok/accounts/3/creator-info', undefined],
    ['GET', '/api/cm/me/capabilities', undefined],
  ])
})

test('transferts, demandes de reprise, suppression des données', async () => {
  const { api, sent } = fake()
  await api.transferAccount(null, acc('youtube', 2), { to_email: 'a@b.fr' })
  await api.getTransfers()
  await api.acceptTransfer(5, -3)
  await api.declineTransfer(5)
  await api.cancelTransfer(5)
  await api.getAccountRequests()
  await api.requestAccount('jeton', null)
  await api.requestAccount('jeton', -1, 'svp')
  await api.acceptAccountRequest(6)
  await api.declineAccountRequest(6)
  await api.cancelAccountRequest(6)
  await api.disputeAccountRequest(6, 'à moi')
  const gone = { platform: 'tiktok' as const, id: 3, org_id: -2 }
  await api.erasePreview(gone, 'future')
  await api.eraseCode(gone)
  await api.eraseAccount({ platform: 'tiktok', id: 3 }, { posts: 'all', drive: true, ticket: 't', code: '123456' })
  assert.deepEqual(sent, [
    ['POST', '/api/cm/accounts/youtube/2/transfer', '{"org_id":null,"to_email":"a@b.fr"}'],
    ['GET', '/api/cm/transfers', undefined],
    ['POST', '/api/cm/transfers/5/accept', '{"org_id":-3}'],
    ['POST', '/api/cm/transfers/5/decline', undefined],
    ['DELETE', '/api/cm/transfers/5', undefined],
    ['GET', '/api/cm/account-requests', undefined],
    ['POST', '/api/cm/account-requests', '{"claim_token":"jeton","org_id":null}'],
    ['POST', '/api/cm/account-requests', '{"claim_token":"jeton","org_id":-1,"message":"svp"}'],
    ['POST', '/api/cm/account-requests/6/accept', undefined],
    ['POST', '/api/cm/account-requests/6/decline', undefined],
    ['DELETE', '/api/cm/account-requests/6', undefined],
    ['POST', '/api/cm/account-requests/6/dispute', '{"message":"à moi"}'],
    ['GET', '/api/cm/accounts/tiktok/3/erase?org_id=-2&posts=future', undefined],
    ['POST', '/api/cm/accounts/tiktok/3/erase/code?org_id=-2', undefined],
    ['POST', '/api/cm/accounts/tiktok/3/erase', '{"posts":"all","drive":true,"ticket":"t","code":"123456"}'],
  ])
})

test('droits du propriétaire : can_manage du serveur, sinon admin et à moi ; reconnecter', () => {
  assert.equal(canManage(acc('tiktok', 1)), true)
  assert.equal(canManage(acc('tiktok', 1, { role: 'editor' })), false)
  assert.equal(canManage(acc('tiktok', 1, { mine: false })), false)
  assert.equal(canManage({ ...acc('tiktok', 1, { mine: false }), can_manage: true }), true)
  assert.equal(canReconnect(acc('tiktok', 1, { mine: false, role: 'admin' })), true)
  assert.equal(canReconnect(acc('tiktok', 1, { role: 'viewer' })), false)
  assert.equal(canReconnect({ ...acc('tiktok', 1, { role: 'viewer' }), can_reconnect: true }), true)
})
