import { test } from 'node:test'
import assert from 'node:assert/strict'
import { DEFAULT_AUDIENCE, accountsFor, buildProps, mergeData, parsePrefs, requestsFor, whenLabel, withoutNulls, type Ctx, type WidgetData } from './logic.ts'

const t = (key: string, vars?: Record<string, string | number>) =>
  key.replaceAll(/\{(\w+)\}/g, (_, k: string) => String(vars?.[k] ?? `{${k}}`))
const NOW = new Date(2026, 11, 23, 10, 0)
const ctx: Ctx = { t, locale: 'fr-FR', now: NOW, link: p => `chapotecm://${p.replace(/^\//, '')}` }

const data = (over: Partial<WidgetData> = {}): WidgetData => ({
  generated_at: '2026-12-23T09:00:00Z',
  accounts: [{ key: 'tiktok:1', platform: 'tiktok', id: 1, name: 'kiwi', avatar_url: null, needs_reconnect: false, followers: 100, followers_delta: 5, views: 1000, views_delta: -10, likes: 50 }],
  totals: { followers: 100, followers_delta: 5, views: 1000, views_delta: -10, likes: 50 },
  upcoming: [], upcoming_count: 0, comments: { unread: 0, latest: [] }, failed: 0, last_video: null,
  ...over,
})

test('préférences relues : valeurs invalides écartées, widget sans choix absent', () => {
  assert.deepEqual(parsePrefs(null), { accounts: null, perWidget: {}, audienceStats: DEFAULT_AUDIENCE })
  assert.deepEqual(parsePrefs('pas du json'), { accounts: null, perWidget: {}, audienceStats: DEFAULT_AUDIENCE })
  const p = parsePrefs(JSON.stringify({ accounts: [{ org: null, platform: 'tiktok', id: 1 }, { platform: 'x' }], perWidget: { Comments: [], NewPost: [{ org: null, platform: 'tiktok', id: 2 }] } }))
  assert.deepEqual(p.accounts, [{ org: null, platform: 'tiktok', id: 1 }])
  assert.deepEqual(p.perWidget, { Comments: [] })
  assert.deepEqual(accountsFor(p, 'Comments'), [])
  assert.deepEqual(accountsFor(p, 'Audience'), [{ org: null, platform: 'tiktok', id: 1 }])
})

test('une lecture par espace, clé stable quel que soit l’ordre ; vide ou null = tout mon espace', () => {
  assert.deepEqual(requestsFor(null), { key: 'all', queries: [{ org: null, accounts: null }] })
  assert.equal(requestsFor([]).key, 'all')
  const a = requestsFor([{ org: -4, platform: 'youtube', id: 9 }, { org: null, platform: 'tiktok', id: 2 }, { org: null, platform: 'instagram', id: 1 }])
  const b = requestsFor([{ org: null, platform: 'instagram', id: 1 }, { org: -4, platform: 'youtube', id: 9 }, { org: null, platform: 'tiktok', id: 2 }])
  assert.equal(a.key, b.key)
  assert.deepEqual(a.queries, [{ org: -4, accounts: 'youtube:9' }, { org: null, accounts: 'instagram:1,tiktok:2' }])
})

test('réponses de deux espaces réunies : sommes, tri des prochaines publications, vidéo la plus récente', () => {
  const v = (id: number, at: string) => ({ id, platform: 'tiktok' as const, account_id: 1, account_name: 'a', title: 't', thumbnail_url: null, published_at: at, views: 1, likes: 1, comments: 0, compare: null })
  const up = (id: number, at: string) => ({ id, post_id: id, platform: 'tiktok' as const, account_id: 1, account_name: 'a', title: `p${id}`, kind: 'video', scheduled_at: at })
  const m = mergeData([
    data({ upcoming: [up(1, '2026-12-24T10:00:00Z')], upcoming_count: 1, comments: { unread: 2, latest: [] }, last_video: v(1, '2026-12-20T10:00:00Z') }),
    data({ totals: { followers: 20, followers_delta: null, views: null, views_delta: 3, likes: 1 }, upcoming: [up(2, '2026-12-23T12:00:00Z')], upcoming_count: 4, comments: { unread: 3, latest: [] }, last_video: v(2, '2026-12-22T10:00:00Z') }),
  ])
  assert.ok(m)
  assert.deepEqual(m.totals, { followers: 120, followers_delta: 5, views: 1000, views_delta: -7, likes: 51 })
  assert.deepEqual(m.upcoming.map(u => u.id), [2, 1])
  assert.equal(m.upcoming_count, 5)
  assert.equal(m.comments.unread, 5)
  assert.equal(m.last_video?.id, 2)
  assert.equal(mergeData([]), null)
})

test('heure d’une publication : l’heure seule aujourd’hui, « demain », le jour dans la semaine, sinon la date', () => {
  assert.match(whenLabel(new Date(2026, 11, 23, 18, 30).toISOString(), ctx), /^18:30$/)
  assert.match(whenLabel(new Date(2026, 11, 24, 9, 0).toISOString(), ctx), /^demain 09:00$/)
  assert.match(whenLabel(new Date(2026, 11, 26, 9, 0).toISOString(), ctx), /^sam\. 09:00$/)
  assert.match(whenLabel(new Date(2027, 0, 5, 9, 0).toISOString(), ctx), /^5 janv\. 09:00$/)
})

test('dernière vidéo : écart à l’habitude au même âge, couleur selon le verdict', () => {
  const compare = { hours: 24, sample: 6, views_usual: 250, views_ratio: 1.42, views_verdict: 'better' as const, likes_usual: null, likes_ratio: null, likes_verdict: null }
  const last = { id: 7, platform: 'tiktok' as const, account_id: 1, account_name: 'kiwi', title: 'Le phare\n#horreur', thumbnail_url: null, published_at: '2026-12-22T09:00:00Z', views: 355, likes: 40, comments: 2, compare }
  const better = buildProps({ LastVideo: data({ last_video: last }) }, ctx).LastVideo
  assert.equal(better.headline, '+42 %')
  assert.equal(better.sentence, 'Vues comparées à d’habitude, à 24 h')
  assert.equal(better.tone, 'good')
  assert.equal(better.name, 'Le phare')
  assert.equal(better.url, 'chapotecm://video/7')
  const worse = buildProps({ LastVideo: data({ last_video: { ...last, compare: { ...compare, views_ratio: 0.5, views_verdict: 'worse' } } }) }, ctx).LastVideo
  assert.equal(worse.headline, '−50 %')
  assert.equal(worse.tone, 'bad')
  const usual = buildProps({ LastVideo: data({ last_video: { ...last, compare: { ...compare, views_ratio: 1.05, views_verdict: 'usual' } } }) }, ctx).LastVideo
  assert.equal(usual.headline, 'Comme d’habitude')
  assert.equal(usual.tone, 'neutral')
  const few = buildProps({ LastVideo: data({ last_video: { ...last, compare: { ...compare, sample: 1, views_usual: null, views_ratio: null, views_verdict: null } } }) }, ctx).LastVideo
  assert.equal(few.headline, '355')
  assert.equal(few.sentence, 'Vues ; pas encore assez de vidéos pour comparer')
  assert.equal(buildProps({}, ctx).LastVideo.sentence, 'Pas encore de vidéo publiée')
})

test('prochaines publications, commentaires et audience prêts à afficher', () => {
  const up = (id: number) => ({ id, post_id: id, platform: 'tiktok' as const, account_id: 1, account_name: 'kiwi', title: `Vidéo ${id}`, kind: 'video', scheduled_at: new Date(2026, 11, 23, 12 + id).toISOString() })
  const p = buildProps({
    UpcomingPosts: data({ upcoming: [up(1), up(2), up(3), up(4)], upcoming_count: 5 }),
    Comments: data({ comments: { unread: 12, latest: [{ id: 1, platform: 'instagram', account_id: 3, account_name: 'kiwi', author: null, text: '  trop   bien\n !', published_at: null }] } }),
    Audience: data(),
  }, ctx)
  assert.equal(p.UpcomingPosts.items.length, 3)
  assert.equal(p.UpcomingPosts.items[0].account, 'kiwi · TikTok')
  assert.equal(p.UpcomingPosts.more, '+ 2 autres')
  assert.equal(p.UpcomingPosts.newUrl, 'chapotecm://new')
  assert.equal(p.Comments.count, '12')
  assert.equal(p.Comments.countLine, '12 à traiter')
  assert.deepEqual(p.Comments.items[0], { author: 'Quelqu’un', text: 'trop bien !', account: 'kiwi · Instagram' })
  assert.equal(p.Comments.url, 'chapotecm://comments')
  assert.deepEqual(p.Audience.rows.map(r => [r.value, r.delta, r.tone]), [['100', '+5', 'good'], ['1\u202f000', '-10', 'bad'], ['50', null, 'neutral']])
  assert.equal(p.Audience.subtitle, 'kiwi · TikTok')
})

test('props envoyées au widget : aucune valeur null, même au fond d’une liste', () => {
  const props = buildProps({ Audience: null }, ctx)
  assert.ok(JSON.stringify(props.Audience).includes('null'))
  assert.ok(!JSON.stringify(withoutNulls(props)).includes('null'))
  assert.deepEqual(withoutNulls({ a: null, b: [{ c: null, d: 'x' }, null], e: 0, f: '' }), { b: [{ d: 'x' }], e: 0, f: '' })
})

test('audience : chiffres choisis dans l’ordre, choix invalides écartés, au plus 3', () => {
  assert.deepEqual(parsePrefs(null).audienceStats, DEFAULT_AUDIENCE)
  assert.deepEqual(parsePrefs('{"audienceStats":["videos","x","videos","likes","views","followers"]}').audienceStats, ['videos', 'likes', 'views'])
  assert.deepEqual(parsePrefs('{"audienceStats":[]}').audienceStats, DEFAULT_AUDIENCE)
  const data = { accounts: [], totals: { followers: 10, followers_delta: 2, views: 5, views_delta: null, likes: 3, likes_delta: -1, videos: 7, videos_delta: 1 } }
  const rows = buildProps({ Audience: data as never }, ctx, ['likes', 'videos']).Audience.rows
  assert.deepEqual(rows.map(r => [r.label, r.value, r.delta, r.tone]), [["J'aime", '3', '-1', 'bad'], ['Vidéos', '7', '+1', 'good']])
})
