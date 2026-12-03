// FICHIER COPIÉ depuis shared/cm-core/api-stats.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Appels des chiffres : chemins EXACTS d'avant la mise en commun (transport factice qui enregistre chaque appel).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { CallInit, Transport } from './api-base.ts'
import { statsCalls } from './api-stats.ts'

function fake() {
  const sent: [string, string, string | undefined][] = []
  const t: Transport = {
    call: async <T>(path: string, init?: CallInit) => { sent.push([init?.method ?? 'GET', path, init?.body]); return {} as T },
    callPage: async <T>(path: string) => { sent.push(['PAGE', path, undefined]); return { items: [] as T[], next: null } },
  }
  return { api: statsCalls(t), sent }
}

test('vue d’ensemble, vidéos, statistiques, fiche vidéo', async () => {
  const { api, sent } = fake()
  await api.getOverview({ org: null, group: 3 }, 30)
  await api.getVideos(null, { platform: 'tiktok', sort: 'views', order: 'desc', limit: 5, days: 7 })
  await api.getVideosPage({ org: -2, group: null }, { q: 'piano', cursor: null })
  await api.getVideosPage(null, { cursor: 'abc', limit: 30 })
  await api.getStats({ org: null, group: null, scope: 'all' }, 90)
  await api.getStats(null, 28, { q: 'x', sort: 'views', order: 'asc' })
  // Fiche vidéo : le tiroir seul (app) ou le périmètre affiché (site).
  await api.getVideoSheet(-4, 12)
  await api.getVideoSheet(null, 12)
  await api.getVideoSheet({ org: null, group: 2 }, 12)
  assert.deepEqual(sent, [
    ['GET', '/api/cm/overview?group_id=3&days=30', undefined],
    ['GET', '/api/cm/videos?platform=tiktok&sort=views&order=desc&limit=5&days=7', undefined],
    ['PAGE', '/api/cm/videos?org_id=-2&q=piano', undefined],
    ['PAGE', '/api/cm/videos?cursor=abc&limit=30', undefined],
    ['GET', '/api/cm/stats?scope=all&days=90', undefined],
    ['GET', '/api/cm/stats?days=28&q=x&sort=views&order=asc', undefined],
    ['GET', '/api/cm/videos/12/sheet?org_id=-4', undefined],
    ['GET', '/api/cm/videos/12/sheet', undefined],
    ['GET', '/api/cm/videos/12/sheet?group_id=2', undefined],
  ])
})
