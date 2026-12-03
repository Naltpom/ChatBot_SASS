// FICHIER COPIÉ depuis shared/cm-core/api-planning.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Appels des publications : chemins, méthodes et corps EXACTS, ceux qu'envoyaient le site et l'app avant la mise en
// commun (transport factice qui enregistre chaque appel).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { CallInit, Transport } from './api-base.ts'
import { planningCalls } from './api-planning.ts'

/** Transport factice : [méthode, chemin, corps] de chaque appel (« PAGE » pour callPage). */
function fake() {
  const sent: [string, string, string | undefined][] = []
  const t: Transport = {
    call: async <T>(path: string, init?: CallInit) => { sent.push([init?.method ?? 'GET', path, init?.body]); return {} as T },
    callPage: async <T>(path: string) => { sent.push(['PAGE', path, undefined]); return { items: [] as T[], next: null } },
  }
  return { api: planningCalls(t), sent }
}

const start = new Date('2026-12-01T00:00:00Z'), end = new Date('2026-12-08T00:00:00Z')
const S = encodeURIComponent(start.toISOString()), E = encodeURIComponent(end.toISOString())

test('lectures : publications, calendrier, publication, brouillons', async () => {
  const { api, sent } = fake()
  await api.getPosts({ org: -3, group: 5 }, start, end)
  await api.getPosts(null, start, end, { q: 'clair de lune', status: 'action', order: 'desc', limit: 20 })
  await api.getCalendar({ org: null, group: null, account: 'tiktok:12' }, start, end)
  await api.getCalendar({ org: null, group: null, scope: 'all' }, start, end, 'piano')
  await api.getPost(7)
  await api.getDrafts({ org: null, group: null, sel: ['group:3', 'group:5'] })
  await api.getDraftCount(-2)
  assert.deepEqual(sent, [
    ['GET', `/api/cm/posts?org_id=-3&group_id=5&start=${S}&end=${E}`, undefined],
    ['GET', `/api/cm/posts?start=${S}&end=${E}&q=clair+de+lune&status=action&order=desc&limit=20`, undefined],
    ['GET', `/api/cm/calendar?account=tiktok%3A12&start=${S}&end=${E}`, undefined],
    ['GET', `/api/cm/calendar?scope=all&start=${S}&end=${E}&q=piano`, undefined],
    ['GET', '/api/cm/posts/7', undefined],
    ['GET', '/api/cm/drafts?scope=group%3A3%2Cgroup%3A5', undefined],
    ['GET', '/api/cm/drafts/count?org_id=-2', undefined],
  ])
})

test('publication : création, envoi, annulation, brouillon, programmation', async () => {
  const { api, sent } = fake()
  await api.createPost({ title: 'T', targets: [] })
  await api.submitPost(7)
  await api.deletePost(7)
  await api.deletePost(7, [1, 2])
  await api.deletePost(7, [])
  await api.holdPost(7)
  await api.holdPost(7, [3])
  await api.scheduleDraft(7)
  await api.scheduleDraft(7, { now: true })
  await api.patchPost(7, { rights: 'protected', rights_note: 'reprise' })
  await api.patchPost(7, { references: { url_music: 'https://x', vieux: null } })
  await api.downloadLink(7, 'thumbnail')
  assert.deepEqual(sent, [
    ['POST', '/api/cm/posts', '{"title":"T","targets":[]}'],
    ['POST', '/api/cm/posts/7/submit', undefined],
    ['DELETE', '/api/cm/posts/7', undefined],
    ['DELETE', '/api/cm/posts/7?only_targets=1,2', undefined],
    // Liste vide (étape sans cible confirmée) : le paramètre part vide, le serveur n'annule rien d'autre.
    ['DELETE', '/api/cm/posts/7?only_targets=', undefined],
    ['POST', '/api/cm/posts/7/hold', undefined],
    ['POST', '/api/cm/posts/7/hold?only_targets=3', undefined],
    // Sans corps donné : {} (le site l'avait par défaut, l'app le passait toujours).
    ['POST', '/api/cm/posts/7/schedule', '{}'],
    ['POST', '/api/cm/posts/7/schedule', '{"now":true}'],
    ['PATCH', '/api/cm/posts/7', '{"rights":"protected","rights_note":"reprise"}'],
    ['PATCH', '/api/cm/posts/7', '{"references":{"url_music":"https://x","vieux":null}}'],
    ['POST', '/api/cm/posts/7/download-link?kind=thumbnail', undefined],
  ])
})

test('cibles : modification, publier, annuler, retirer, relancer, publiée à la main, lien, brouillon TikTok', async () => {
  const { api, sent } = fake()
  await api.patchTarget(4, { scheduled_at: '2026-12-02T10:00:00.000Z' })
  await api.publishNow(4)
  await api.cancelTarget(4)
  await api.removePublished(4)
  await api.removeVideo(9)
  await api.retryTarget(4)
  await api.markPublished(4)
  await api.markPublished(4, 'https://vm.tiktok.com/a')
  await api.publishedByHand(4)
  await api.publishedByHand(4, 'https://youtu.be/x')
  await api.fixLink(4, '')
  await api.resendDraft(4)
  assert.deepEqual(sent, [
    ['PATCH', '/api/cm/targets/4', '{"scheduled_at":"2026-12-02T10:00:00.000Z"}'],
    ['POST', '/api/cm/targets/4/publish-now', undefined],
    ['POST', '/api/cm/targets/4/cancel', undefined],
    ['DELETE', '/api/cm/targets/4/published', undefined],
    ['DELETE', '/api/cm/videos/9', undefined],
    ['POST', '/api/cm/targets/4/retry', '{}'],
    ['POST', '/api/cm/targets/4/published', '{}'],
    ['POST', '/api/cm/targets/4/published', '{"url":"https://vm.tiktok.com/a"}'],
    ['POST', '/api/cm/targets/4/published-by-hand', '{}'],
    ['POST', '/api/cm/targets/4/published-by-hand', '{"url":"https://youtu.be/x"}'],
    ['PUT', '/api/cm/targets/4/link', '{"url":""}'],
    ['POST', '/api/cm/targets/4/resend-draft', undefined],
  ])
})
