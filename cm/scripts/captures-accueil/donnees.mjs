// Données de démo des captures de l'accueil : une session fictive et les réponses de l'API qu'elle lit. Noms de
// comptes inventés, aucune vraie personne. Les formes suivent les types de cm/src/api.ts et cm/src/api/*.ts.
// Réseaux montrés : ceux qu'un client peut connecter tant que l'accès Meta est standard (aucun réseau Meta).

/** Heure figée du navigateur : mercredi matin, au milieu de la semaine affichée par le planning. */
export const NOW = '2026-12-09T09:41:00+01:00'
const NOW_MS = Date.parse(NOW)
const DAY = 86_400_000

const at = (day, hm) => new Date(`2026-12-${String(day).padStart(2, '0')}T${hm}:00+01:00`).toISOString()
const isoDay = ms => new Date(ms).toISOString().slice(0, 10)

function avatar(letters, color) {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" fill="${color}"/>`
    + `<text x="32" y="41" font-family="Arial,sans-serif" font-size="24" font-weight="700" fill="#fff" text-anchor="middle">${letters}</text></svg>`
  return `data:image/svg+xml,${encodeURIComponent(svg)}`
}

function thumb(from, to) {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 90 160"><defs><linearGradient id="g" x2="0" y2="1">`
    + `<stop offset="0" stop-color="${from}"/><stop offset="1" stop-color="${to}"/></linearGradient></defs>`
    + '<rect width="90" height="160" fill="url(#g)"/><path d="M38 66v28l22-14z" fill="#fff" opacity=".85"/></svg>'
  return `data:image/svg+xml,${encodeURIComponent(svg)}`
}

const ME = {
  id: 4201, email: 'demo@brindille.example', name: 'Maison Brindille', avatar_url: avatar('MB', '#c93f17'),
  auth_source: 'local', is_superadmin: false, email_verified: true, app: 'cm', is_platform_owner: false,
  memberships: [{ app: 'cm', status: 'active', role: 'member' }],
  nickname: null, first_name: 'Maison', last_name: 'Brindille', birth_date: '1990-04-12',
}

const LAUNCH_ME = {
  available: true, maintenance: false, maintenance_end: null, access: 'ok', staff: false, beta: true, entry: null,
  position: null, total: 0, play_test_url: null, email_confirmed: true,
}

const stats = (followers, views, likes, videos, dFollowers, dViews) => ({
  followers, views, likes, videos, updated_at: at(9, '08:00'), error: null,
  delta_followers: dFollowers, delta_views: dViews, source: 'api',
})

const account = (platform, id, name, handle, color, groups, accountStats, extra = {}) => ({
  platform, id, name, avatar_url: avatar(name.split(/\s+/).filter(w => /\w/.test(w)).map(w => w[0]).join('').slice(0, 2).toUpperCase(), color),
  needs_reconnect: false, can_publish: true, stats_available: true, connected_at: '2026-10-02T10:00:00Z',
  mode: 'api', can_direct: true, can_draft: true, handle, username: handle, status: 'connected',
  org_id: null, owner: null, mine: true, groups, role: 'admin', stats: accountStats, ...extra,
})

const ACCOUNTS = [
  account('tiktok', 11, 'Maison Brindille', 'maisonbrindille', '#c93f17', [1], stats(18400, 412000, 36100, 96, 230, 18500)),
  account('youtube', 21, 'Maison Brindille', 'maisonbrindille', '#c93f17', [1], stats(6200, 238000, 9100, 74, 41, 7400), { long_uploads: true }),
  account('podcast', 51, 'Brindille, le podcast', 'brindille-podcast', '#6d28d9', [1], stats(null, 9400, null, 22, null, 640)),
  // LinkedIn publie mais ne fournit aucun chiffre : relevé du jour sans valeur, comme l'adaptateur de l'API.
  account('linkedin', 61, 'Maison Brindille', 'maison-brindille', '#c93f17', [1], stats(null, null, null, null, null, null), { stats_available: false }),
  account('tiktok', 12, 'Sentiers & Cie', 'sentiersetcie', '#2f6b3a', [2], stats(7400, 151000, 12800, 61, 95, 6200)),
  account('youtube', 22, 'Sentiers & Cie', 'sentiersetcie', '#2f6b3a', [2], stats(3100, 97000, 4300, 40, 22, 3100)),
]
const byKey = Object.fromEntries(ACCOUNTS.map(a => [`${a.platform}:${a.id}`, a]))
/** Comptes qui ont des chiffres : les seuls présents dans les statistiques. */
const MEASURED = ACCOUNTS.filter(a => a.stats_available)

const GROUPS = [
  { id: 1, org_id: null, name: 'Maison Brindille', color: 'orange', mine: true, owner_name: null, description: 'Boulangerie et café',
    avatar_url: ACCOUNTS[0].avatar_url, accounts: ACCOUNTS.filter(a => a.groups.includes(1)).map(({ platform, id }) => ({ platform, id })) },
  { id: 2, org_id: null, name: 'Sentiers & Cie', color: 'green', mine: true, owner_name: null, description: 'Randonnées',
    avatar_url: ACCOUNTS[4].avatar_url, accounts: ACCOUNTS.filter(a => a.groups.includes(2)).map(({ platform, id }) => ({ platform, id })) },
]

const CONFIG = {
  tiktok: true, youtube: true, instagram_api: true, threads: true, facebook: true, linkedin: true, podcast: true,
  max_upload_bytes: 3_700_000_000, part_size: 16_000_000, tiktok_title_max: 2200, youtube_title_max: 100,
  youtube_max_duration_sec: 180, youtube_long_max_duration_sec: 43_200, youtube_daily_posts: 10,
  instagram_caption_max: 2200, instagram_max_duration_sec: 900, tiktok_stats: true,
  post_kinds: {
    video: ['tiktok', 'youtube', 'instagram', 'threads', 'facebook', 'linkedin'],
    image: ['instagram', 'threads', 'facebook', 'linkedin'],
    text: ['threads', 'facebook', 'linkedin'],
    carousel: ['instagram', 'threads', 'linkedin'],
    story: ['instagram'],
    audio: ['podcast'],
    poll: ['threads'],
    long_text: ['threads'],
    thread: ['threads'],
    document: ['linkedin'],
  },
  features: { flags: true, references: true },
  apps: { content: true, community: true, clip: true, chain: true },
}

const SPACES = [{ org_id: null, name: null, role: 'owner', cm_role: 'admin', owner: true, accounts: ACCOUNTS.length,
  storage: { used_bytes: 4_200_000_000, state: 'ok', connected: false, email: null, quota_gb: null, drive_free_bytes: null,
    retention: null, delete_after_days: null, provider: 'chapote', quota_bytes: 20_000_000_000 } }]

const CAPABILITIES = {
  can_publish_any: true,
  accounts: ACCOUNTS.map(a => ({ key: `${a.platform}:${a.id}`, platform: a.platform, id: a.id, org_id: null, role: 'admin', owner: null, mine: true })),
}

// Planning : une semaine de publications, du lundi au dimanche autour de NOW.
const POSTS = [
  { id: 301, title: 'Le croissant feuilleté en 60 secondes', kind: 'video', day: 7, hm: '18:30', on: ['tiktok:11', 'youtube:21', 'linkedin:61'] },
  { id: 302, title: 'Boucle des crêtes : 12 km en Cévennes', kind: 'video', day: 8, hm: '12:00', on: ['tiktok:12', 'youtube:22'] },
  { id: 303, title: 'Au fournil à 5 h du matin', kind: 'video', day: 9, hm: '07:30', on: ['tiktok:11'] },
  { id: 304, title: 'Pourquoi on travaille au levain', kind: 'video', day: 9, hm: '12:00', on: ['youtube:21', 'linkedin:61'] },
  { id: 305, title: 'Épisode 23 · Le pain d’hiver', kind: 'audio', day: 9, hm: '17:00', on: ['podcast:51'] },
  { id: 306, title: 'Le refuge du col, en hiver', kind: 'video', day: 9, hm: '18:30', on: ['tiktok:12', 'youtube:22'] },
  { id: 307, title: 'Nouvelle carte des galettes', kind: 'image', day: 10, hm: '11:00', on: ['linkedin:61'] },
  { id: 308, title: 'La brioche du dimanche', kind: 'video', day: 11, hm: '18:30', on: ['tiktok:11', 'youtube:21'] },
  { id: 309, title: 'Préparer son sac pour la neige', kind: 'video', day: 12, hm: '10:00', on: ['tiktok:12', 'youtube:22'] },
  { id: 310, title: 'Épisode 24 · Les fêtes au fournil', kind: 'audio', day: 13, hm: '09:00', on: ['podcast:51'] },
]
const CAPTION = 'Pâte feuilletée maison, beurre de baratte et 48 h de patience.'

const calendarItems = () => POSTS.flatMap(p => p.on.map((key, i) => {
  const a = byKey[key]
  const when = at(p.day, p.hm)
  const done = Date.parse(when) < NOW_MS
  return {
    kind: 'target', at: when, title: p.title, post_kind: p.kind, item_count: null, rights: null, variant_of: null,
    id: p.id * 10 + i, post_id: p.id, platform: a.platform, account_id: a.id, account_name: a.name, scheduled_at: when,
    options: {}, status: done ? 'PUBLISHED' : 'SCHEDULED', external_id: done ? `ext-${p.id}-${i}` : null,
    url: done ? 'https://example.com/' : null, fail_reason: null, error_message: null, notice: null,
    published_at: done ? when : null, can_edit: !done, can_retry: false, can_cancel: !done, is_draft: false,
  }
}))

const calendarDays = () => [7, 8, 9, 10, 11, 12, 13].map(d => ({
  day: `2026-12-${String(d).padStart(2, '0')}`, followers: d <= 9 ? 35100 + d * 60 : null, views: d <= 9 ? 939000 + d * 4200 : null,
  followers_delta: d <= 9 ? 58 + d * 3 : null, views_delta: d <= 9 ? 4100 + d * 150 : null,
}))

const POST_SAMPLE = {
  id: 303, org_id: null, title: POSTS[2].title, caption: CAPTION, file_name: 'fournil.mp4', video_size: 48_000_000,
  duration_sec: 42, status: 'published', has_media: true, created_at: at(6, '15:00'), targets: [], kind: 'video',
}

// Statistiques : séries de `days` jours qui finissent à NOW.
const VIDEOS = [
  ['Le croissant feuilleté en 60 secondes', 'tiktok:11', 84200, 7400, 312, 820, 1300, ['#f6c177', '#c93f17']],
  ['Boucle des crêtes : 12 km en Cévennes', 'youtube:22', 41800, 2100, 96, 140, 410, ['#86b18a', '#2f6b3a']],
  ['Au fournil à 5 h du matin', 'tiktok:11', 37500, 3300, 141, 260, 520, ['#e9b384', '#7c3a10']],
  ['Pourquoi on travaille au levain', 'youtube:21', 22900, 1200, 88, 61, 230, ['#f2d0a4', '#a0522d']],
  ['Le refuge du col, en hiver', 'tiktok:12', 19300, 1700, 73, 120, 260, ['#b8d4e3', '#35607a']],
  ['Épisode 22 · Farines anciennes', 'podcast:51', 1900, null, null, null, null, ['#c4b5fd', '#6d28d9']],
].map(([title, key, views, likes, comments, shares, saves, colors], i) => {
  const a = byKey[key]
  return {
    id: 501 + i, platform: a.platform, account_id: a.id, account_name: a.name, external_id: `v${501 + i}`, title,
    url: 'https://example.com/', thumbnail_url: thumb(...colors), published_at: new Date(NOW_MS - (2 + i * 4) * DAY).toISOString(),
    duration_sec: 45, views, likes, comments, shares, saves, via_chapote: true,
  }
})

const PLATFORM_SHARE = { tiktok: 0.64, youtube: 0.35, podcast: 0.01 }
const series = days => Array.from({ length: days }, (_, i) => {
  const ms = NOW_MS - (days - 1 - i) * DAY
  const wave = 1 + 0.35 * Math.sin(i / 2.2) + (i % 7 === 5 ? 0.4 : 0)
  const gained = Math.round(9800 * wave * (0.8 + i / days / 2))
  const views = 820_000 + i * 10_500
  const by = Object.fromEntries(Object.entries(PLATFORM_SHARE).map(([p, k]) => [p, {
    views: Math.round(views * k), followers: p === 'podcast' ? null : Math.round(34_700 * k + i * 9 * k),
    views_gained: Math.round(gained * k), followers_gained: p === 'podcast' ? null : Math.round(70 * wave * k), posts: i % 3 === 0 ? 1 : 0, posts_gained: Math.floor(i / 3),
  }]))
  return { day: isoDay(ms), views, followers: 34_700 + i * 15, views_gained: gained, followers_gained: Math.round(70 * wave),
    posts: i % 2 === 0 ? 2 : 1, posts_gained: Math.floor(i * 1.5), by_platform: by }
})

const row = (posts, views, likes, comments, shares, saves, followers, followersDelta) => ({
  posts, views, likes, comments, shares, saves, interactions: (likes ?? 0) + (comments ?? 0) + (shares ?? 0) + (saves ?? 0),
  engagement_rate: views && likes != null ? Math.round(((likes + (comments ?? 0) + (shares ?? 0)) / views) * 1000) / 1000 : null,
  avg_views: posts ? Math.round(views / posts) : null, followers, followers_delta: followersDelta,
})

const METRICS = {
  tiktok: ['followers', 'views', 'likes', 'comments', 'shares'], youtube: ['followers', 'views', 'likes', 'comments'],
  instagram: ['followers', 'views', 'likes', 'comments', 'shares', 'saves'], threads: ['followers', 'views', 'likes', 'comments', 'shares'],
  facebook: ['followers', 'views', 'likes', 'comments'], podcast: ['views'], linkedin: [],
}

function detailedStats(days) {
  const accounts = [
    { ...row(14, 196_000, 17_200, 690, 1500, null, 18_400, 230), platform: 'tiktok', id: 11 },
    { ...row(9, 88_000, 3600, 270, null, null, 6200, 41), platform: 'youtube', id: 21 },
    { ...row(4, 4200, null, null, null, null, null, null), platform: 'podcast', id: 51 },
    { ...row(10, 71_000, 6100, 240, 420, null, 7400, 95), platform: 'tiktok', id: 12 },
    { ...row(6, 44_500, 2300, 120, null, null, 3100, 22), platform: 'youtube', id: 22 },
  ].map(r => ({ ...r, name: byKey[`${r.platform}:${r.id}`].name, avatar_url: byKey[`${r.platform}:${r.id}`].avatar_url, stats_available: true }))
  const sum = (list, k) => list.some(r => r[k] != null) ? list.reduce((s, r) => s + (r[k] ?? 0), 0) : null
  const total = list => row(sum(list, 'posts'), sum(list, 'views'), sum(list, 'likes'), sum(list, 'comments'), sum(list, 'shares'),
    sum(list, 'saves'), sum(list, 'followers'), sum(list, 'followers_delta'))
  const platforms = ['tiktok', 'youtube', 'podcast'].map(p => {
    const list = accounts.filter(r => r.platform === p)
    return { ...total(list), platform: p, accounts: list.length, metrics: METRICS[p] }
  })
  const groups = GROUPS.map(g => {
    const list = accounts.filter(r => byKey[`${r.platform}:${r.id}`].groups.includes(g.id))
    return { ...total(list), id: g.id, name: g.name, color: g.color, avatar_url: g.avatar_url, accounts: list.length,
      platforms: [...new Set(list.map(r => r.platform))] }
  })
  const posts = Array.from({ length: 48 }, (_, i) => ({
    platform: ['tiktok', 'youtube', 'tiktok', 'podcast'][i % 4],
    published_at: new Date(NOW_MS - (i % days) * DAY - ((i * 5) % 12) * 3_600_000 + (i % 3 === 0 ? 9 : 0) * 3_600_000).toISOString(),
    views: 2000 + ((i * 7919) % 9000) + (i % 5 === 0 ? 12_000 : 0), interactions: 150 + ((i * 131) % 700),
  }))
  return { days, totals: { ...total(accounts), accounts: accounts.length }, platforms, accounts, groups, posts, metrics: METRICS }
}

function overview(days) {
  const s = series(days)
  return {
    days, series: s, accounts: MEASURED, top_videos: VIDEOS.slice(0, 3),
    totals: { views: s.at(-1).views, followers: s.at(-1).followers, likes: 39_200, views_gained: s.reduce((n, p) => n + p.views_gained, 0),
      followers_gained: s.reduce((n, p) => n + p.followers_gained, 0), accounts: MEASURED.length, upcoming: 12, published: 43, failed_recent: 0 },
  }
}

// Commentaires de Community Manager : chaînes YouTube (commentaires lisibles par l'API).
const FLAGS = [
  ['question', 'Question', 'blue', 'intent'], ['compliment', 'Compliment', 'emerald', 'tone'],
  ['commande', 'Commande', 'amber', 'intent'], ['a_moderer', 'À modérer', 'red', 'moderation'],
].map(([key, label, color, kind], i) => ({
  id: 801 + i, key, label, color, kind, description: null, value_label: null, reply_mode: kind === 'moderation' ? 'never' : 'suggest',
  accounts: [], groups: [], position: i, status: 'active', created_by: 'user', client: null, system: false, can_edit: true,
}))
const flag = key => {
  const f = FLAGS.find(x => x.key === key)
  return { key, label: f.label, color: f.color, kind: f.kind, source: 'ai', client: null, confidence: 0.92, value: null, confirmed: true, proposed: false }
}

const COMMENTS = [
  ['youtube:21', 'Pourquoi on travaille au levain', 'Julien_rando84', 'Vous livrez le levain en pot ? Je voudrais tester à la maison 😊', 12, 'new', ['question', 'commande'], 18],
  ['youtube:21', 'Le croissant feuilleté en 60 secondes', 'lafouine_gourmande', 'Le feuilletage est incroyable, on voit chaque couche 🤩', 34, 'new', ['compliment'], 46],
  ['youtube:22', 'Boucle des crêtes : 12 km en Cévennes', 'MarcheurDuDimanche', 'Le parking du départ est accessible en hiver ?', 5, 'new', ['question'], 95],
  ['youtube:21', 'Pourquoi on travaille au levain', 'cuisine.de.mamie', 'Merci pour l’astuce de la température de l’eau, ça change tout.', 21, 'replied', ['compliment'], 160],
  ['youtube:22', 'Le refuge du col, en hiver', 'PetiteRando', 'Quel équipement vous conseillez pour la neige ?', 3, 'new', ['question'], 240],
  ['youtube:21', 'Au fournil à 5 h du matin', 'nico.boulange', 'Respect pour les horaires, courage à toute l’équipe !', 17, 'new', ['compliment'], 330],
].map(([key, video, author, text, likes, status, flags, minutesAgo], i) => {
  const a = byKey[key]
  return {
    id: 901 + i, platform: a.platform, account_id: a.id, account_name: a.name, media_id: `m-${video.length}`, video_title: video,
    video_url: 'https://example.com/', external_id: `c${901 + i}`, parent_id: null, author, text, like_count: likes,
    published_at: new Date(NOW_MS - minutesAgo * 60_000).toISOString(), status,
    reply_text: status === 'replied' ? 'Avec plaisir, bonne fournée !' : null, replied_at: status === 'replied' ? new Date(NOW_MS - 90 * 60_000).toISOString() : null,
    private_replied_at: null, pending: null, error: null, profile_url: null, dm_url: null, count: 1, can_private_reply: false,
    video_id: null, video_thumb: null, flags: flags.map(flag), reply_mode: 'suggest', classified_at: new Date(NOW_MS - minutesAgo * 50_000).toISOString(),
    own: false, agent: null,
  }
})

const INBOX_ACCOUNTS = ACCOUNTS.filter(a => a.platform === 'youtube').map(a => ({
  platform: a.platform, id: a.id, name: a.name, new: COMMENTS.filter(c => c.account_id === a.id && c.status === 'new').length,
  read: true, reply: true, hide: true, private_reply: false, messages: false, source: 'api', notice: null, flags_open: true,
}))

const unread = () => {
  const comments = COMMENTS.filter(c => c.status === 'new').length
  return { comments, messages: 0, total: comments }
}

const query = (url, k) => url.searchParams.get(k)

/** Réponses de l'API : [méthode, chemin sans la requête, réponse lue de l'URL]. Une route absente fait échouer le script. */
export const ROUTES = [
  ['GET', '/api/auth/me', () => ME],
  ['GET', '/api/auth/2fa/status', () => ({ totp_enabled: true, recovery_remaining: 8, required: false, enabled: true,
    passkeys: [{ id: 1, name: 'Téléphone', created_at: '2026-10-02T10:00:00Z', last_used_at: at(8, '08:12') }] })],
  ['GET', '/api/cm/launch/me', () => LAUNCH_ME],
  ['GET', '/api/cm/launch/status', () => ({ available: true, maintenance: false, maintenance_end: null })],
  ['GET', '/api/cm/public-config', () => ({ google_client_id: null, app_url: 'https://chapote.fr', turnstile_site_key: null })],
  ['GET', '/api/cm/mobile/identity', () => ({ done: true, first_name: 'Maison', last_name: 'Brindille', birth_date: '1990-04-12',
    blocked_until: null, min_age: 15, legal: { cgu: '2026-11-01', cgv: '2026-11-01', privacy: '2026-11-01' } })],
  ['GET', '/api/cm/legal/pending', () => ({ pending: [] })],
  ['GET', '/api/cm/config', () => CONFIG],
  ['GET', '/api/cm/spaces', () => SPACES],
  ['GET', '/api/cm/groups', () => GROUPS],
  ['GET', '/api/cm/accounts', () => ACCOUNTS],
  ['GET', '/api/cm/me/capabilities', () => CAPABILITIES],
  ['GET', '/api/cm/invitations', () => []],
  ['GET', '/api/cm/profile', () => ({ palette: 'warm', language: 'fr', prefs_rev: 3 })],
  ['GET', '/api/cm/profile/apps', () => ({ open: 'last', last: 'content', seen: ['content', 'community', 'clip', 'chain'], portal_new: true })],
  ['GET', '/api/cm/notifications', () => ({ items: [], unread: 0 })],
  ['GET', '/api/cm/changelog/unseen', () => ({ unseen: 0 })],
  ['GET', '/api/cm/proposals/count', () => ({ open: 0 })],
  ['GET', '/api/cm/drafts/count', () => ({ n: 0 })],
  ['GET', '/api/cm/inbox/unread', unread],
  ['GET', '/api/cm/library/robot', () => ({ enabled: false, email: null })],
  ['GET', '/api/cm/calendar', () => ({ start: at(7, '00:00'), end: at(14, '00:00'), items: calendarItems(), days: calendarDays() })],
  ['GET', '/api/cm/posts', ({ url }) => (query(url, 'status') ? [] : [POST_SAMPLE])],
  ['GET', '/api/cm/stats', ({ url }) => detailedStats(Number(query(url, 'days')) || 28)],
  ['GET', '/api/cm/stats/funnel', ({ url }) => ({ days: Number(query(url, 'days')) || 28, totals: null, series: [], accounts: [] })],
  ['GET', '/api/cm/overview', ({ url }) => overview(Number(query(url, 'days')) || 28)],
  ['GET', '/api/cm/videos', ({ url }) => VIDEOS.slice(0, Number(query(url, 'limit')) || VIDEOS.length)],
  ['GET', '/api/cm/flags', () => FLAGS],
  ['GET', '/api/cm/inbox/accounts', () => INBOX_ACCOUNTS],
  ['GET', '/api/cm/inbox/comments', ({ url }) => {
    const status = query(url, 'status')
    if (!status || status === 'all') return COMMENTS
    return COMMENTS.filter(c => (status === 'todo' ? ['new'] : status.split(',')).includes(c.status))
  }],
]

/** Stockage local posé avant chaque page : thème clair, langue et couleur du compte déjà synchronisées. */
export const SETUP = {
  'cm.appearance': JSON.stringify({ palette: 'warm', theme: 'light', language: 'fr', rev: 3 }),
  'cm.sel.v2': JSON.stringify({ groups: [], account: null }),
}
