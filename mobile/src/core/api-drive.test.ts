// FICHIER COPIÉ depuis shared/cm-core/api-drive.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Appels du Drive (stockage d'un espace, Drive d'archivage) : chemins, méthodes et corps EXACTS d'avant la mise en
// commun (transport factice).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { CallInit, Transport } from './api-base.ts'
import { driveCalls } from './api-drive.ts'

function fake() {
  const sent: [string, string, string | undefined][] = []
  const t: Transport = {
    call: async <T>(path: string, init?: CallInit) => { sent.push([init?.method ?? 'GET', path, init?.body]); return {} as T },
    callPage: async <T>(path: string) => { sent.push(['PAGE', path, undefined]); return { items: [] as T[], next: null } },
  }
  return { api: driveCalls(t), sent }
}

test('Drive : archive, connexion Google, stockage, plusieurs stockages', async () => {
  const { api, sent } = fake()
  await api.getDriveArchive(null)
  await api.startDriveOAuth(-2)
  await api.startDriveOAuth(null, 'Drive 2')
  await api.exchangeDriveOAuth('c', 's')
  await api.disconnectDriveArchive(-2)
  await api.getStorage(null)
  await api.putStorage(-2, { quota_gb: 10, retention: 'delete_after_days', delete_after_days: 30 })
  await api.getStorages(-2)
  await api.addStorage(null, 3, 'Drive 2')
  await api.patchStorage(-2, 4, { assign: { groups: [1] } })
  await api.removeStorage(null, 4)
  assert.deepEqual(sent, [
    ['GET', '/api/cm/drive/archive', undefined],
    ['POST', '/api/cm/drive/oauth/start', '{"org_id":-2}'],
    ['POST', '/api/cm/drive/oauth/start', '{"org_id":null,"name":"Drive 2"}'],
    ['POST', '/api/cm/drive/oauth/exchange', '{"code":"c","state":"s"}'],
    ['DELETE', '/api/cm/drive/archive?org_id=-2', undefined],
    ['GET', '/api/cm/drive/storage', undefined],
    ['PUT', '/api/cm/drive/storage?org_id=-2', '{"quota_gb":10,"retention":"delete_after_days","delete_after_days":30}'],
    ['GET', '/api/cm/drive/storages?org_id=-2', undefined],
    ['POST', '/api/cm/drive/storages', '{"from_id":3,"name":"Drive 2"}'],
    ['PATCH', '/api/cm/drive/storages/4?org_id=-2', '{"assign":{"groups":[1]}}'],
    ['DELETE', '/api/cm/drive/storages/4', undefined],
  ])
})
