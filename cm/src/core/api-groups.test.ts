// FICHIER COPIÉ depuis shared/cm-core/api-groups.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Appels des groupes : chemins, méthodes et corps EXACTS d'avant la mise en commun (transport factice).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { CallInit, Transport } from './api-base.ts'
import { groupsCalls } from './api-groups.ts'

function fake() {
  const sent: [string, string, string | undefined][] = []
  const t: Transport = {
    call: async <T>(path: string, init?: CallInit) => { sent.push([init?.method ?? 'GET', path, init?.body]); return {} as T },
    callPage: async <T>(path: string) => { sent.push(['PAGE', path, undefined]); return { items: [] as T[], next: null } },
  }
  return { api: groupsCalls(t), sent }
}

test('groupes : liste (tiroir, périmètre, tous), création, modification, suppression, ajout en lot', async () => {
  const { api, sent } = fake()
  await api.getGroups(null)
  await api.getGroups(-3)
  await api.getGroups({ org: null, group: 4 })
  // getAllGroups de l'app : la même adresse qu'avant (vue combinée « all »).
  await api.getAllGroups()
  await api.createGroup(-3, { name: 'Musique', color: 'blue', accounts: [{ platform: 'tiktok', account_id: 2 }] })
  await api.updateGroup(null, 4, { avatar_url: null, description: 'd' })
  await api.updateGroup(-3, 4, { name: 'N' })
  await api.deleteGroup(-3, 4)
  await api.addAccountsToGroup(null, { group_name: 'Nouveau' }, [{ platform: 'youtube', account_id: 9 }])
  await api.addAccountsToGroup(-1, { group_id: 4 }, [])
  assert.deepEqual(sent, [
    ['GET', '/api/cm/groups', undefined],
    ['GET', '/api/cm/groups?org_id=-3', undefined],
    ['GET', '/api/cm/groups?group_id=4', undefined],
    ['GET', '/api/cm/groups?scope=all', undefined],
    ['POST', '/api/cm/groups', '{"org_id":-3,"name":"Musique","color":"blue","accounts":[{"platform":"tiktok","account_id":2}]}'],
    ['PATCH', '/api/cm/groups/4', '{"avatar_url":null,"description":"d"}'],
    ['PATCH', '/api/cm/groups/4?org_id=-3', '{"name":"N"}'],
    ['DELETE', '/api/cm/groups/4?org_id=-3', undefined],
    ['POST', '/api/cm/groups/add-accounts', '{"group_name":"Nouveau","accounts":[{"platform":"youtube","account_id":9}]}'],
    ['POST', '/api/cm/groups/add-accounts?org_id=-1', '{"group_id":4,"accounts":[]}'],
  ])
})
