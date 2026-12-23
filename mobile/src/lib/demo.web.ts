// Version web de démonstration, pour les captures d'écran : l'API est simulée avec de fausses données.
// État choisi par l'adresse : ?demo=out | new | young | welcome | drive | groups | popup | full (défaut)
// | waitlist | waitlist-saved (bêta privée) | maintenance | admin (admin de CM : Réglages → Administration).
// Fausses données figées (comptes TikTok, YouTube, Instagram) : les tests de plateforme ci-dessous imitent les
// réponses du serveur pour ces comptes-là, ils ne suivent pas le registre des plateformes (lib/platforms.ts).
type S = 'out' | 'new' | 'young' | 'welcome' | 'drive' | 'groups' | 'popup' | 'full' | 'empty' | 'waitlist' | 'waitlist-saved' | 'maintenance' | 'admin'
const qs = new URLSearchParams(globalThis.location?.search || '')
const state = (qs.get('demo') || globalThis.sessionStorage?.getItem('cm.demo') || 'full') as S
try { if (qs.get('demo')) { sessionStorage.setItem('cm.demo', state); localStorage.clear() } } catch { /* */ }
if (state !== 'popup') try { for (const k of ['push', 'lock', '2fa']) localStorage.setItem(`cm.ask.1.${k}`, 'no') } catch { /* */ }
;(globalThis as { __CM_DEMO__?: { signedIn: boolean } }).__CM_DEMO__ = { signedIn: state !== 'out' }

const now = Date.now()
const H = 3600_000, D = 24 * H
const iso = (t: number) => new Date(t).toISOString()
const day = (t: number) => iso(t).slice(0, 10)
const at = (d: number, h: number, m = 0) => { const x = new Date(now + d * D); x.setHours(h, m, 0, 0); return x.toISOString() }
const stats = (f: number, v: number) => ({ followers: f, views: v, likes: Math.round(v / 12), videos: 48, updated_at: iso(now - H), error: null, delta_followers: Math.round(f / 90), delta_views: Math.round(v / 20) })
const own = ['new', 'young', 'welcome'].includes(state) ? [] : [
  { platform: 'tiktok', id: 1, name: 'Contes du soir', handle: 'contesdusoir', stats: stats(18400, 912000) },
  { platform: 'youtube', id: 2, name: 'Contes du soir', handle: '@contesdusoir', long_uploads: 'allowed', stats: stats(6300, 254000) },
  { platform: 'instagram', id: 3, name: 'contes.du.soir', handle: 'contes.du.soir', stats: stats(9100, 388000) },
].map(a => ({ avatar_url: null, needs_reconnect: false, can_publish: true, stats_available: true, connected_at: iso(now - 40 * D),
  mode: 'api', can_direct: true, can_draft: true, org_id: null, owner: 'Nathan', mine: true, groups: state === 'full' || state === 'popup' ? [1] : [], role: 'admin', ...a }))
const storage = state === 'drive' ? null : { connected: true, email: 'nathan@gmail.com', quota_gb: null, used_bytes: 3.2e9, drive_free_bytes: 11.8e9, retention: 'delete_after_publish', delete_after_days: null, state: 'ok', count: 1, folder_url: 'https://drive.google.com' }
// Groupe de démonstration : photo du premier compte par défaut (avatar_url null), titre et description.
const groups = state === 'full' || state === 'popup' ? [{ id: 1, name: 'Contes', color: 'purple', org_id: null, avatar_url: null, description: 'Les contes du soir, publiés chaque jour.',
  mine: true, owner_name: 'Nathan', can_share: true, can_rename: true, my_role: 'admin', accounts: own.map(a => ({ platform: a.platform, id: a.id })) }] : []
type DemoAccount = { platform: string; id: number; name: string }
const tgt = (id: number, post: number, acc: DemoAccount, when: string, status: string, extra: Record<string, unknown> = {}) => ({
  id, post_id: post, platform: acc.platform, account_id: acc.id, account_name: acc.name, scheduled_at: when, options: {}, status,
  external_id: null, url: status === 'PUBLISHED' ? 'https://example.com' : null, fail_reason: null, error_message: null, notice: null,
  published_at: status === 'PUBLISHED' ? when : null, can_edit: status === 'SCHEDULED', can_retry: status === 'FAILED', ...extra })
const titles = ['Le Petit Chaperon rouge — partie 1', 'Hansel et Gretel', 'Le Joueur de flûte de Hamelin', 'Blanche-Neige — partie 2', 'Les Musiciens de Brême', 'Le Roi Grenouille']
const posts = own.length && state !== 'empty' ? titles.map((title, i) => {
  const d = i - 2, when = at(d, 18, 30)
  const status = d < 0 ? 'PUBLISHED' : d === 0 && i === 2 ? 'SCHEDULED' : 'SCHEDULED'
  const targets = own.map((a, j) => tgt(i * 10 + j, i + 1, a, when, i === 1 && a.platform === 'tiktok' ? 'INBOX' : i === 0 && a.platform === 'instagram' ? 'FAILED' : status,
    i === 0 && a.platform === 'instagram' ? { error_message: 'Vidéo trop longue pour un Reel (plus de 90 s).' } : {}))
  return { id: i + 1, title, caption: `${title} 🌙 Un conte des frères Grimm, raconté pour s'endormir. #conte #grimm`, file_name: 'conte.mp4',
    video_size: 48e6, duration_sec: 74, status: 'active', has_media: true, created_at: iso(now - 5 * D), targets, rights: 'public_domain' }
}) : []
const cal = { start: iso(now - 7 * D), end: iso(now + 7 * D), days: [], items: posts.flatMap(p => p.targets.map(t => ({ ...t, kind: 'target', at: t.scheduled_at, title: p.title, rights: 'public_domain' }))) }
const comment = (id: number, acc: DemoAccount, author: string, text: string, vt: string) => ({ id, platform: acc.platform, account_id: acc.id, account_name: acc.name,
  media_id: 'm', video_title: vt, video_url: 'https://example.com', external_id: String(id), parent_id: null, author, text, like_count: 3,
  published_at: iso(now - id * H), status: 'new', reply_text: null, replied_at: null, private_replied_at: null, pending: null, error: null,
  profile_url: null, dm_url: null, can_private_reply: acc.platform === 'instagram', video_id: 1, video_thumb: null })
const comments = own.length && state !== 'empty' ? [
  comment(1, own[0], 'lea.r', 'Ma fille ne s’endort plus sans vos histoires 😍', titles[3]),
  comment(2, own[2], 'marc_dupuis', 'Vous pourriez faire La Belle au bois dormant ?', titles[3]),
  comment(3, own[1], 'Sophie M.', 'Superbe voix, merci pour ce moment', titles[4]),
  comment(4, own[0], 'tom.b', 'La partie 2 arrive quand ?', titles[0]),
] : []
const video = (i: number, a: DemoAccount) => ({ id: i, platform: a.platform, account_id: a.id, account_name: a.name, external_id: String(i), title: titles[i % 6],
  url: 'https://example.com', thumbnail_url: null, published_at: iso(now - (i + 1) * D), duration_sec: 74, views: 52000 - i * 6100, likes: 4100 - i * 300,
  comments: 120 - i * 9, shares: 80, saves: 210, via_chapote: true })
const videos = own.length ? [0, 1, 2, 3, 4].map(i => video(i, own[i % own.length])) : []
const row = (v: number) => ({ posts: 12, views: v, likes: Math.round(v / 12), comments: Math.round(v / 400), shares: Math.round(v / 600), saves: Math.round(v / 300), interactions: Math.round(v / 9), engagement_rate: 0.061, avg_views: Math.round(v / 12), followers: 33800, followers_delta: 1240 })
const series = Array.from({ length: 28 }, (_, i) => ({ day: day(now - (27 - i) * D), views: 30000 + Math.round(Math.sin(i / 3) * 9000) + i * 900, followers: 32000 + i * 60, by_platform: {} }))
const asset = (i: number) => ({ id: i, source_id: 1, source_name: 'Contes', group_id: 1, name: `conte-${i}.mp4`, title: titles[i % 6], caption: null, caption_from: null,
  folder: 'contes/KHM-0' + (20 + i), mime_type: 'video/mp4', size: 4.1e7, duration_sec: 74, width: 1080, height: 1920, drive_created_at: iso(now - i * D),
  thumbnail: null, drive_url: 'https://drive.google.com', removed: false, kind: i < 2 ? 'published' : i < 4 ? 'reserve' : null, moved_published: false, scheduled: 0, published: i < 2 ? 3 : 0, last_published_at: null })
const assets = own.length ? [1, 2, 3, 4, 5, 6].map(asset) : []
// Sous-dossiers directs de `path` et vidéos posées dedans, comptés comme api/src/cm/apps/content/library/router.py (source_folders).
const folderView = (sourceId: number, path: string) => {
  const base = path.replaceAll(/^\/+|\/+$/g, '')
  const children = new Map<string, number>()
  let here = 0
  for (const { folder } of assets) {
    if (folder === base) { here++; continue }
    if (base && !folder.startsWith(`${base}/`)) continue
    const name = (base ? folder.slice(base.length + 1) : folder).split('/')[0]
    children.set(name, (children.get(name) || 0) + 1)
  }
  const folders = [...children].sort(([a], [b]) => a.localeCompare(b)).map(([name, videos]) => ({ name, path: base ? `${base}/${name}` : name, videos }))
  return { source_id: sourceId, name: 'Contes', path: base, videos: here, folders }
}
const me = { id: 1, email: 'nathan@exemple.fr', name: 'Nathan Provost', avatar_url: null, auth_source: 'local', twofa_enabled: state === 'admin', is_superadmin: state === 'admin' }
const identity = { done: state !== 'new', first_name: state === 'new' ? null : 'Nathan', last_name: state === 'new' ? null : 'Provost',
  birth_date: state === 'new' ? null : state === 'young' ? day(now - 13 * 365 * D) : '1995-04-12', terms_version: '2026-11', terms_current: '2026-11',
  terms_ok: state !== 'new', min_age: 15, blocked_until: state === 'young' ? day(now + 2 * 365 * D) : null,
  legal: { cgu: 'https://chapote.fr/legal/cgu', cgv: 'https://chapote.fr/legal/cgv', privacy: 'https://chapote.fr/legal/confidentialite' } }

// Lancement (bêta privée, maintenance) : api/src/cm/core/launch.py.
const launchStatus = { available: !state.startsWith('waitlist'), maintenance: state === 'maintenance', maintenance_end: state === 'maintenance' ? iso(now + 2 * H + 15 * 60_000) : null }
const betaEntry = state === 'waitlist-saved' ? { role: 'cm', accounts: '6-20', price: '10-20', instagram: 'contes.du.soir', tiktok: 'contesdusoir', youtube: '@contesdusoir', android: true,
  play_email: 'nathan.phone@gmail.com', notify: true, message: null, created_at: iso(now - 2 * D), invited_at: null, filled_at: iso(now - 2 * D) }
  : { role: null, accounts: null, price: null, instagram: null, tiktok: null, youtube: null, android: false, play_email: null, notify: true, message: null,
      created_at: iso(now - 5 * 60_000), invited_at: null, filled_at: null }
const launchMe = () => ({ ...launchStatus, access: state.startsWith('waitlist') ? 'waitlist' : state === 'maintenance' ? 'maintenance' : 'ok', staff: false, beta: false,
  entry: state.startsWith('waitlist') ? betaEntry : null, position: state === 'waitlist-saved' ? 512 : 619, total: 142, play_test_url: null })


// Administration (?demo=admin) : api/src/cm/apps/admin/admin/router.py.
const actor = (label: string, kind: 'human' | 'service' = 'human') => ({ kind, client: kind === 'service' ? 'routine' : null, user_id: kind === 'human' ? 1 : null, name: label, label })
const stories = [
  { id: 41, title: 'Administration dans l’app mobile', story: 'En tant qu’admin de CM, je veux gérer la plateforme depuis mon téléphone, afin de ne pas attendre d’être devant un ordinateur.', details: '- Tableau de bord\n- User stories, nouveautés, utilisateurs\n- Re-vérification par le second facteur', area: 'app', status: 'in_progress', priority: 'high' },
  { id: 40, title: 'Étiquettes des commentaires', story: 'En tant que routine, je veux étiqueter les commentaires, afin de trier ce qui demande une réponse.', details: null, area: 'commentaires', status: 'done', priority: 'medium' },
  { id: 39, title: 'Suivi d’audience quotidien', story: 'En tant qu’admin, je veux un bilan chaque matin, afin de voir ce qui marche.', details: null, area: 'analytics', status: 'planned', priority: 'medium' },
  { id: 38, title: 'Programmer depuis la galerie', story: 'En tant que créateur, je veux partager une vidéo de ma galerie vers cm, afin de la programmer en deux gestes.', details: null, area: 'app', status: 'idea', priority: 'low' },
  { id: 37, title: 'Réponses rapides', story: 'En tant que créateur, je veux des réponses toutes faites, afin de répondre plus vite.', details: null, area: 'commentaires', status: 'idea', priority: 'medium' },
  { id: 36, title: 'Export CSV des statistiques', story: 'En tant qu’agence, je veux exporter les chiffres, afin de les envoyer à mes clients.', details: null, area: 'stats', status: 'dropped', priority: 'low' },
].map((x, i) => ({ ...x, created_at: iso(now - (12 + i) * D), updated_at: iso(now - i * 7 * H) }))
const storyDetail = (id: number) => {
  const x = stories.find(y => y.id === id) || stories[0]
  return { ...x,
    comments: [{ id: 1, story_id: x.id, body: 'Maquettes faites, on part sur une ligne « Administration » dans Réglages.', author: actor('Nathan Provost'), created_at: iso(now - 30 * H), edited_at: null },
      { id: 2, story_id: x.id, body: 'Écrans faits : tableau de bord, stories, nouveautés, utilisateurs, diffusion, notifications, textes légaux, RGPD.', author: actor('Claude (jeton de service · routine)', 'service'), created_at: iso(now - 2 * H), edited_at: null }],
    media: [{ id: 1, story_id: x.id, comment_id: null, filename: 'parcours-admin.mmd', content_type: 'text/plain', kind: 'mermaid', size: 1200, caption: 'Parcours de la re-vérification', uploaded_by: actor('Claude (jeton de service · routine)', 'service'), url: '', created_at: iso(now - 2 * H) }],
    history: [
      { id: 1, story_id: x.id, story_ref: x.id, story_title: x.title, kind: 'created', field: null, old_value: null, new_value: null, actor: actor('Nathan Provost'), created_at: iso(now - 12 * D) },
      { id: 2, story_id: x.id, story_ref: x.id, story_title: x.title, kind: 'status', field: 'status', old_value: 'idea', new_value: 'planned', actor: actor('Nathan Provost'), created_at: iso(now - 3 * D) },
      { id: 3, story_id: x.id, story_ref: x.id, story_title: x.title, kind: 'status', field: 'status', old_value: 'planned', new_value: 'in_progress', actor: actor('Claude (jeton de service · routine)', 'service'), created_at: iso(now - 5 * H) },
      { id: 4, story_id: x.id, story_ref: x.id, story_title: x.title, kind: 'comment', field: 'comment', old_value: null, new_value: null, actor: actor('Claude (jeton de service · routine)', 'service'), created_at: iso(now - 2 * H) },
    ] }
}
const news = [
  { id: 9, title: 'Administration dans l’app', body: 'Les admins de CM gèrent la plateforme depuis leur téléphone.', platform: 'app', published: false, date: iso(now), state: 'draft' },
  { id: 8, title: 'Étiquettes des commentaires', body: 'Triez vos commentaires par étiquette : question, avis, demande de partition…', platform: 'all', published: true, date: iso(now + 2 * D), state: 'scheduled' },
  { id: 7, title: 'Miniatures TikTok', body: 'Choisissez l’image de couverture de vos vidéos TikTok.', platform: 'all', published: true, date: iso(now - 4 * D), state: 'published' },
  { id: 6, title: 'Mode sombre', body: 'L’app suit le thème de votre téléphone.', platform: 'app', published: true, date: iso(now - 11 * D), state: 'published' },
].map(x => ({ ...x, title_en: null, body_en: null, lead: null, lead_en: null, accent: null, cover: null, blocks: null, files: [] }))
const newsShot = (url: string, width: number, height: number) => ({ id: 1, filename: 'apercu.webp', size: 1, kind: 'image', width, height, url, poster: null })
const newsPic = { web: newsShot('https://cm.chapote.fr/promo/ecrans/app/planning.webp', 1280, 800), app: newsShot('https://cm.chapote.fr/promo/ecrans/mobile/planning.webp', 390, 844) }
const newsRead = [
  { id: 12, title: 'Votre semaine d’un coup d’œil', body: 'Le planning montre toute la semaine.', platform: 'all', date: iso(now - D), new: true, lead: 'Le planning montre toutes vos publications, réseau par réseau.', accent: 'violet', cover: newsPic, blocks: [
    { type: 'text', text: 'Chaque jour affiche ses **publications** et leur [réseau](#pink).\n\n- touchez un jour pour le détail\n- glissez pour changer de semaine' },
    { type: 'heading', text: 'Par où commencer', color: 'teal' },
    { type: 'steps', steps: ['Ouvrez **Planning**.', 'Choisissez vos comptes dans [Mes réseaux](/comptes).', 'Ajoutez une publication.'] },
    { type: 'media', ...newsPic, size: 'center', playback: 'loop', alt: 'Planning de la semaine', caption: 'La semaine en cours' },
    { type: 'callout', tone: 'warning', title: 'À savoir', text: 'Les heures sont celles de votre téléphone.' },
    { type: 'button', label: 'Ouvrir le planning', href: '/planning' },
  ] },
  { id: 7, title: 'Miniatures TikTok', body: 'Choisissez l’image de couverture de vos vidéos TikTok.', platform: 'all', date: iso(now - 4 * D), new: false, lead: null, accent: null, cover: null, blocks: null },
]
const feat = (key: string, label: string, description: string, auto: string, def: boolean | null, on = 0, off = 0) => ({ key, label, description, auto, default: def, users_on: on, users_off: off })
const features = [feat('assistant', 'Assistant IA', 'L’onglet Assistant et ses réglages.', 'admins de CM et bêta', null, 3, 1), feat('proposals', 'Propositions', 'Proposer une vidéo à un groupe partagé.', 'tout le monde', true), feat('keyword_rules', 'Règles de mots-clés', 'Message privé automatique sur un mot-clé.', 'comptes Instagram reliés à l’API', null, 2)]
const fs_ = (on: boolean, source = 'auto', override: boolean | null = null) => ({ on, source, override, note: null })
const person = (id: number, name: string, email: string, extra: Record<string, unknown> = {}) => ({ id, email, name, avatar_url: null, created_at: iso(now - id * 9 * D), last_login: iso(now - id * 5 * H),
  is_active: true, is_superadmin: false, is_staff: false, cm_access: 'actif', access: 'ok', waitlist: false, role: 'member', status: 'active',
  features: { assistant: fs_(false), proposals: fs_(true, 'default'), keyword_rules: fs_(false) }, ...extra })
const people = [
  person(1, 'Nathan Provost', me.email, { owner: true, is_superadmin: true, role: 'admin', features: { assistant: fs_(true), proposals: fs_(true, 'default'), keyword_rules: fs_(true) } }),
  person(2, 'Camille Martin', 'camille@exemple.fr', { cm_access: 'beta', features: { assistant: fs_(true, 'user', true), proposals: fs_(true, 'default'), keyword_rules: fs_(false) } }),
  person(3, 'Léa Rousseau', 'lea.r@exemple.fr', { cm_access: null, access: 'waitlist', waitlist: true, status: 'waitlist', last_login: null }),
  person(4, 'Marc Dupuis', 'marc@exemple.fr', { cm_access: null, access: 'waitlist', waitlist: true, status: 'waitlist' }),
  person(5, 'Sophie Moreau', 'sophie@exemple.fr', { is_superadmin: true, role: 'admin' }),
  person(6, 'Tom Bernard', 'tom.b@exemple.fr', { status: 'blocked', cm_access: null }),
]
const levelTypes = [
  ['published', 'Vidéo publiée', 'Une vidéo programmée est partie.', 'publication', 'Publications', 'info', 'info'],
  ['failed', 'Échec de publication', 'Une plateforme a refusé la vidéo.', 'publication', 'Publications', 'critique', 'important'],
  ['manual', 'C’est l’heure de publier', 'Publication à la main (diffusion coupée).', 'publication', 'Publications', 'important', 'important'],
  ['comments', 'Nouveaux commentaires', 'Des commentaires attendent une réponse.', 'inbox', 'Commentaires', 'info', 'info'],
  ['reconnect', 'Compte à reconnecter', 'Une plateforme demande de reconnecter le compte.', 'accounts', 'Comptes', 'critique', 'critique'],
].map(([key, label, description, category, category_label, level, default_level]) => ({ key, label, description, category, category_label, level, default_level,
  overridden: level !== default_level, email_offered: true, always: [], defaults: { phone: true, web: true, email: level === 'critique' } }))
const levels = { types: levelTypes, levels: [{ key: 'critique', label: 'Critique' }, { key: 'important', label: 'Important' }, { key: 'info', label: 'Info' }] }
const legalV = (kind: string, title: string, version: number, d: number, extra: Record<string, unknown> = {}) => ({ id: version * 10 + kind.length, kind, version, title, summary: null, published_at: iso(now - (d + 7) * D),
  effective_at: iso(now - d * D), in_force: d >= 0, requires_acceptance: false, url: `/legal/${kind}?version=${version}`, notify: true, content_en: null, summary_en: null, ...extra })
const legal = [
  { kind: 'terms', title: 'Conditions d’utilisation', url: '/cgu', current: 3, upcoming: 4, draft: null, versions: [
    legalV('terms', 'Conditions d’utilisation', 4, -12, { in_force: false, requires_acceptance: true, audience: 812, accepted: 517, emails: { total: 812, sent: 812, failed: 3, done: true } }),
    legalV('terms', 'Conditions d’utilisation', 3, 40, { audience: 640, emails: { total: 640, sent: 640, failed: 0, done: true } })] },
  { kind: 'privacy', title: 'Politique de confidentialité', url: '/confidentialite', current: 2, upcoming: null,
    draft: { id: 1, content: '# Politique de confidentialité\n\n…', content_en: null, summary: 'Mesure d’audience anonyme (PostHog, serveur UE).', summary_en: null, effective_at: null, requires_acceptance: false, notify: true, updated_at: iso(now - 3 * H) },
    versions: [legalV('privacy', 'Politique de confidentialité', 2, 20, { audience: 790, emails: { total: 790, sent: 790, failed: 0, done: true } })] },
  { kind: 'sales', title: 'Conditions de vente', url: '/cgv', current: null, upcoming: null, draft: null, versions: [] },
]
const diffusion = [['tiktok', 'TikTok', true], ['youtube', 'YouTube', true], ['instagram', 'Instagram', false], ['facebook', 'Facebook', true]]
  .map(([platform, label, scheduled]) => ({ platform, label, scheduled, updated_at: scheduled ? null : iso(now - 2 * D) }))
// Clip Maker (?demo=admin) : api/src/cm/apps/clip/router.py, un projet à valider avec un clip monté par calques.
const clipJobId = '20261204-141530-a1b2c3'
const clipSec = Math.floor((now - 2 * H) / 1000)
const clipStep = (detail?: string) => ({ status: 'done', progress: 1, detail, started_at: clipSec, ended_at: clipSec + 60 })
const clipSource = { kind: 'url', url: 'https://www.youtube.com/watch?v=demo', id: 'demo', extractor: 'youtube', title: 'Les contes du soir en direct',
  channel: 'Contes du soir', duration: 1860, views: 48200, likes: 2100, comments: 140, license: 'Creative Commons', language: 'fr', thumbnail: null,
  heatmap: Array.from({ length: 40 }, (_, i) => [i * 46.5, (i + 1) * 46.5, Math.round(30 + 60 * Math.abs(Math.sin(i / 4))) / 100]), peaks: [{ t: 312, value: 0.9 }, { t: 1104, value: 0.84 }] }
const clipBox = (x: number, y: number, w: number, h: number) => ({ x, y, w, h })
const clipLayer = (id: string, name: string, src: ReturnType<typeof clipBox>, dst: ReturnType<typeof clipBox>) => ({ id, name, src, dst, shape: 'rect', border: false,
  border_color: '#ffffff', track: null, start: null, end: null, enter: 'cut', exit: 'cut' })
const clipClips = [
  { id: 'c1', start: 298, end: 341, title: 'Le loup frappe à la porte', hook: 'Il n’aurait jamais dû ouvrir…', reason: 'Pic d’audience et chute nette.', score: 86,
    caption: 'La suite ce soir en direct.', hashtags: ['conte', 'histoire'], status: 'draft', style: 'karaoke', layout: 'center', sub_bottom: 0.71, hook_top: 0.13,
    scores: { hook: 88, flow: 80, payoff: 84, emotion: 78, share: 70 } },
  { id: 'c2', start: 1090, end: 1138, title: 'Deux voix, une histoire', hook: 'Qui raconte le mieux ?', reason: 'Échange vif entre les deux conteurs.', score: 79,
    caption: 'Votez en commentaire.', hashtags: ['conte', 'duo'], status: 'draft', style: 'pop', layout: 'compose', sub_bottom: 0.71, hook_top: 0.13,
    composition: { template: 'duo', background: { type: 'blur', color: '#000000' }, by: 'claude', reason: 'Deux personnes face caméra.',
      layers: [clipLayer('l1', 'Conteur', clipBox(0.05, 0.1, 0.4, 0.8), clipBox(0, 0, 1, 0.5)), clipLayer('l2', 'Conteuse', clipBox(0.55, 0.1, 0.4, 0.8), clipBox(0, 0.5, 1, 0.5))] } },
]
const clipJob = { id: clipJobId, created_at: clipSec, updated_at: clipSec + 300, status: 'review', step: 'analyze', message: 'À valider', error: null,
  steps: { source: clipStep(), download: clipStep(), transcribe: clipStep('Whisper base'), analyze: clipStep('2 moments'), render: { status: 'todo', progress: 0 } },
  source: clipSource, options: { review: true, clips: 0, min_sec: 20, max_sec: 60, style: 'karaoke', layout: 'auto', montage: 'ai' }, clips: clipClips, progress: 0.8,
  has_thumb: false, analysis: { by: 'claude', summary: 'Deux moments forts : l’arrivée du loup et le duo des conteurs.', model: 'claude-opus-5-5' },
  usage: { model: 'claude-opus-5-5', input_tokens: 18200, output_tokens: 1400, cache_read: 0 }, media: { width: 1920, height: 1080, duration: 1860, has_audio: true },
  language: 'fr', words: 5200, costs: { usd: 0.42, calls: 3, by_model: {}, by_tool: {} }, resumes: 0 }
const clipSummary = { id: clipJobId, created_at: clipSec, status: 'review', step: 'analyze', message: 'À valider', title: clipSource.title, channel: clipSource.channel,
  duration: clipSource.duration, thumbnail: null, has_thumb: false, clips: 2, done: 0, progress: 0.8, url: clipSource.url, video_id: 'demo' }
const clipWords = 'Il était une fois un loup qui frappait à la porte de la petite maison au fond du bois'.split(' ')
  .flatMap((w, i) => [[w, 298 + i * 0.45, 298 + i * 0.45 + 0.4], [w, 1090 + i * 0.45, 1090 + i * 0.45 + 0.4]] as [string, number, number][])
  .sort((a, b) => a[1] - b[1])
const clipSettings = { model: 'claude-opus-5-5', model_suggest: 'claude-haiku-5-5', model_montage: 'claude-sonnet-5-5', montage_auto: true, effort: 'medium',
  whisper_model: 'base', language: 'auto', max_source_min: 120, clips: 0, min_sec: 20, max_sec: 60, style: 'karaoke', layout: 'auto', instructions: '', review: true,
  sub_bottom: 0.71, sub_side: 0.14, hook_top: 0.13, pc_url: '', pc_always: false, has_key: true, key_hint: 'sk-ant-…demo', has_cookies: false, has_proxy: false,
  has_pc_token: false, models: ['claude-opus-5-5', 'claude-sonnet-5-5', 'claude-haiku-5-5'], whisper_models: ['base', 'small', 'medium', 'large-v3-turbo'],
  access: { admin: true, relay: true }, quota: null, guest_projects_day: 3, guest_active: 1, guest_minutes_day: 120, guest_minutes_video: 60,
  guest_claude_day: 20, guest_keep: 10 }
const clipCostDays = Object.fromEntries(Array.from({ length: 14 }, (_, i) => [day(now - (13 - i) * D), Math.round((0.08 + 0.3 * Math.abs(Math.sin(i / 2))) * 100) / 100]))
const clipCostTotal = { usd: 2.94, calls: 21, by_model: { 'claude-opus-5-5': { usd: 2.61, calls: 12, input: 152000, output: 11800 }, 'claude-haiku-5-5': { usd: 0.33, calls: 9, input: 61000, output: 4200 } },
  by_tool: { selection: { usd: 1.84, calls: 7 }, montage: { usd: 0.77, calls: 5 }, textes: { usd: 0.33, calls: 9 } } }
const clipTools = { selection: 'Sélection des moments', idees: 'Idées de consignes', montage: 'Montage par calques',
  reglages: 'Réglages choisis par l\'IA', relecture: 'Relecture des clips', textes: 'Textes par plateforme', miniature: 'Miniature', derush: 'Dérush' }
const clipCosts = { total: clipCostTotal, tools: clipTools, days: clipCostDays,
  jobs: [{ id: clipJobId, title: clipSource.title, usd: 0.42, calls: 3, by_model: { 'claude-opus-5-5': { usd: 0.42, calls: 3, input: 18200, output: 1400 } }, by_tool: { selection: { usd: 0.42, calls: 3 } } }],
  users: [{ user_id: 1, name: me.name, email: me.email, usd: 2.94, calls: 21 }] }
const clipTemplates = [{ id: 'plein', label: 'Plein cadre' }, { id: 'facecam_haut', label: 'Tête en haut, jeu en bas' }, { id: 'duo', label: 'Deux personnes haut / bas' }]
type Route = [RegExp, (m: RegExpMatchArray, method: string, query: URLSearchParams) => unknown]
const adminRoutes: Route[] = state !== 'admin' ? [] : [
  [/\/api\/cm\/admin$/, () => ({ notifications: { types: levelTypes.length, overridden: 2 },
    legal: legal.map(l => ({ kind: l.kind, title: l.title, current: l.current, upcoming: l.upcoming, draft: !!l.draft })),
    changelog: { published: 2, drafts: 1, last: iso(now - 4 * D) }, stories: { idea: 2, planned: 1, in_progress: 1, done: 1, dropped: 1 },
    diffusion: { manual: ['instagram'] }, users: { total: 214, waitlist: 37, overrides: 3 } })],
  [/\/api\/cm\/admin\/proto-cut\/status$/, () => ({ tools: { ffmpeg: true, yt_dlp: true, deno: true, whisper: true, opencv: true, anthropic: true }, ready: true,
    disk: { free_gb: 182.4, total_gb: 250 }, dir: '/data/protocut' })],
  [/\/api\/cm\/admin\/proto-cut\/settings$/, () => clipSettings],
  [/\/api\/cm\/admin\/proto-cut\/templates$/, () => ({ items: clipTemplates })],
  [/\/api\/cm\/admin\/proto-cut\/costs$/, () => clipCosts],
  [/\/api\/cm\/admin\/proto-cut\/jobs$/, () => ({ items: [clipSummary] })],
  [/\/api\/cm\/admin\/proto-cut\/jobs\/[A-Za-z0-9-]+\/words$/, () => ({ words: clipWords })],
  [/\/api\/cm\/admin\/proto-cut\/jobs\/[A-Za-z0-9-]+$/, () => clipJob],
  [/\/api\/cm\/admin\/user-stories\/(\d+)$/, m => storyDetail(Number(m[1]))],
  [/\/api\/cm\/admin\/user-stories$/, () => stories],
  [/\/api\/cm\/admin\/changelog/, () => news],
  [/\/api\/cm\/admin\/users/, () => ({ total: people.length, offset: 0, limit: 50, items: people, features, counts: { total: 214, waitlist: 37, overrides: 3 } })],
  [/\/api\/cm\/admin\/notifications/, () => levels],
  [/\/api\/cm\/admin\/legal/, () => legal],
  [/\/api\/cm\/admin\/diffusion/, () => diffusion],
  [/\/api\/cm\/admin\/rgpd/, () => ({ retention_days: 30,
    accounts: [{ platform: 'instagram', id: 12, name: 'atelier.lumen', slug: 'atelier.lumen', status: 'connected', org_id: 4, owner_user_id: 9, connected_at: iso(now - 90 * D), disconnected_at: null, targets: 46 }],
    archives: [{ id: 3, platform: 'tiktok', account_id: 31, name: 'lumen.studio', org_id: 4, owner_user_id: 9, created_at: iso(now - 6 * D), purge_after: iso(now + 24 * D), posts: 18, targets: 18 }] })],
]

const routes: Route[] = [
  [/\/api\/cm\/changelog\/unseen/, () => ({ unseen: 1, remind: 1, latest: newsRead[0] })],
  [/\/api\/cm\/changelog(\?|$)/, () => newsRead],
  ...adminRoutes,
  [/\/api\/cm\/launch\/status$/, () => launchStatus],
  [/\/api\/cm\/launch\/me$/, () => launchMe()],
  [/\/api\/cm\/invite-links\/[^/]+$/, () => ({ group_name: 'Agence Lumen', group_color: 'blue', role: 'editor', role_label: 'Peut publier', accounts: 4, owner: 'Camille Martin', invited_by: 'Camille Martin', expires_at: iso(now + 6 * D) })],
  [/\/api\/cm\/mobile\/refresh$/, () => ({ session: 'demo', expires_in: 3600, user: me })],
  [/\/api\/cm\/mobile\/identity$/, () => identity],
  [/\/api\/cm\/mobile\/devices$/, () => [{ id: 1, name: 'Pixel 8', platform: 'android', created_at: iso(now - 9 * D), last_used_at: iso(now), current: true }]],
  [/\/api\/cm\/mobile\/web-link$/, () => ({ path: '/', expires_in: 120 })],
  [/\/api\/auth\/me$/, () => me],
  [/\/api\/auth\/2fa\/status$/, () => ({ totp_enabled: false, passkeys: [], recovery_left: 0 })],
  [/\/api\/auth\/2fa\/totp\/setup$/, () => ({ secret: 'JBSWY3DPEHPK3PXP', otpauth_uri: 'otpauth://totp/Chapote:nathan@exemple.fr?secret=JBSWY3DPEHPK3PXP&issuer=Chapote' })],
  [/\/api\/cm\/public-config$/, () => ({ google_client_id: null, app_url: 'https://cm.chapote.fr' })],
  [/\/api\/cm\/config$/, () => ({ tiktok: true, youtube: true, instagram_api: true, max_upload_bytes: 4e9, part_size: 8e6, tiktok_title_max: 2200, youtube_title_max: 100, youtube_max_duration_sec: 180, youtube_daily_posts: 50, instagram_caption_max: 2200, instagram_max_duration_sec: 90, tiktok_stats: true,
    youtube_long_max_duration_sec: 43200, features: { youtube_long: true, youtube_edit: true, youtube_captions: true, youtube_playlists: true },
    ...(state === 'admin' ? { apps: { content: true, community: true, clip: true, chain: false } } : {}) })],
  [/\/api\/cm\/spaces$/, () => [{ org_id: null, name: null, role: 'owner', cm_role: 'admin', owner: true, accounts: own.length, storage: storage ? { ...storage } : { connected: false, state: 'missing', email: null, quota_gb: null, used_bytes: null, drive_free_bytes: null, retention: 'keep', delete_after_days: null } }]],
  [/\/api\/cm\/accounts/, () => own],
  [/\/api\/cm\/groups\/\d+\/shares/, () => []],
  [/\/api\/cm\/groups/, (_m, method) => method === 'POST' ? { id: 2, name: 'Nouveau groupe', color: 'blue', accounts: [] } : groups],
  [/\/api\/cm\/me\/capabilities$/, () => ({ can_publish_any: own.length > 0, accounts: own.map(a => ({ key: `${a.platform}:${a.id}`, platform: a.platform, id: a.id, org_id: null, role: 'admin', owner: 'Nathan', mine: true })) })],
  [/\/api\/cm\/invitations$/, () => state === 'welcome' ? [{ id: 7, group_id: 9, group_name: 'Agence Lumen', group_color: 'blue', role: 'editor', role_label: 'Peut publier', owner: 'Camille Martin', invited_by: 'Camille Martin', accounts: 4, created_at: iso(now - H) }] : []],
  [/\/api\/cm\/profile$/, () => ({ perso_name: null })],
  [/\/api\/cm\/calendar/, () => cal],
  [/\/api\/cm\/posts\/(\d+)$/, m => posts[Number(m[1]) - 1] || posts[0]],
  [/\/api\/cm\/posts/, () => posts],
  [/\/api\/cm\/overview/, () => ({ days: 28, totals: { views: 1554000, followers: 33800, likes: 129000, views_gained: 212000, accounts: own.length, upcoming: 9, published: 21, failed_recent: 1 }, series, accounts: own, top_videos: videos })],
  [/\/api\/cm\/stats/, () => ({ days: 28, totals: { ...row(1554000), accounts: own.length }, platforms: own.map(a => ({ ...row(a.stats.views), platform: a.platform, accounts: 1, metrics: ['followers', 'views', 'likes', 'comments'] })), accounts: own.map(a => ({ ...row(a.stats.views), platform: a.platform, id: a.id, name: a.name, avatar_url: null, stats_available: true })), posts: [], metrics: { tiktok: ['followers', 'views', 'likes'], youtube: ['followers', 'views', 'likes'], instagram: ['followers', 'views', 'likes'] } })],
  [/\/api\/cm\/videos\/(\d+)\/sheet/, () => ({ id: 1, title: titles[3], caption: posts[3]?.caption, post_id: 4, videos: videos.slice(0, 3).map(v => ({ ...v, embed: null, comments_stored: 12 })), totals: { views: 141000, likes: 11800, comments: 330, shares: 240, saves: 630 }, asset: null })],
  [/\/api\/cm\/videos/, () => videos],
  [/\/api\/cm\/inbox\/accounts/, () => own.map(a => ({ platform: a.platform, id: a.id, name: a.name, new: a.platform === 'tiktok' ? 2 : 1, read: true, reply: true, hide: a.platform !== 'tiktok', private_reply: a.platform === 'instagram', messages: false, source: 'api', notice: null }))],
  [/\/api\/cm\/legal\/pending/, () => ({ pending: [] })],
  [/\/api\/cm\/inbox\/comments/, () => comments],
  [/\/api\/cm\/inbox\/keyword-targets/, () => ({ accounts: ['youtube:2', 'instagram:3'], groups: groups.map(g => g.id), platforms: {
    instagram: { triggers: ['comment', 'dm'], replies: { comment: ['dm', 'public'], dm: ['dm'] } },
    youtube: { triggers: ['comment'], replies: { comment: ['public'] } } } })],
  [/\/api\/cm\/inbox\/keyword-rules\/\d+\/sends/, () => [{ id: 1, author: 'lea.lit', comment: 'BETA !', account: 'instagram:3', sent_at: iso(now - H), error: null, first_contact: true }]],
  [/\/api\/cm\/inbox\/keyword-rules/, () => own.length ? [{ id: 1, words: ['BETA'], messages: ['Salut {pseudo} ! Voici le lien pour rejoindre la bêta : https://cm.chapote.fr', 'Hello {pseudo} ! Le lien : https://cm.chapote.fr'],
    public_replies: ['@{pseudo} check tes DM !'], public_replies_new: ['@{pseudo} regarde tes demandes de messages', '@{pseudo} ton lien t’attend dans tes demandes de messages'],
    accounts: ['instagram:3'], groups: [], triggers: ['comment'], auto: true, sent: 12, failed: 1, last_sent_at: iso(now - H), created_at: iso(now - D), can_edit: true },
  { id: 2, words: ['LIEN'], messages: [], public_replies: ['@{pseudo} le lien est dans la description !'], public_replies_new: [],
    accounts: ['youtube:2'], groups: [], triggers: ['comment'], auto: true, sent: 4, failed: 0, last_sent_at: iso(now - 3 * H), created_at: iso(now - 2 * D), can_edit: true }] : []],
  [/\/api\/cm\/inbox\/keyword/, () => comments.filter((x) => x.platform === 'instagram')],
  [/\/api\/cm\/inbox\/conversations/, () => []],
  [/\/api\/cm\/drive\/storages$/, () => ({ ...(storage || { connected: false, state: 'missing' }), storages: storage ? [{ id: 1, name: 'cm.chapote.fr', position: 0, email: storage.email, folder_url: storage.folder_url, assign: null, state: 'ok' }] : [] })],
  [/\/api\/cm\/drive\/storage/, () => storage ? { ...storage, max_quota_gb: 14 } : { connected: false, state: 'missing' }],
  [/\/api\/cm\/drive\/archive/, () => ({ oauth_enabled: true, connected: !!storage, email: storage?.email || null, error: null, folder_url: storage?.folder_url || null, folder_name: 'cm.chapote.fr' })],
  [/\/api\/cm\/library\/robot$/, () => ({ enabled: true, email: 'robot@chapote-cm.iam.gserviceaccount.com' })],
  [/\/api\/cm\/sources\/(\d+)\/folders$/, (m, _method, query) => folderView(Number(m[1]), query.get('path') || '')],
  [/\/api\/cm\/sources/, () => own.length ? [{ id: 1, provider: 'gdrive', folder_id: 'f', name: 'Contes', url: 'https://drive.google.com', role: 'writer', can_organize: true, shared_by: 'nathan@gmail.com', verified: true, group_id: 1, move_published: true, last_scan_at: iso(now - H), last_error: null, videos: 64, new: 3, created_at: iso(now - 30 * D), auto_drafts: true, recipe: null }] : []],
  [/\/api\/cm\/assets\/(\d+)/, m => asset(Number(m[1]))],
  [/\/api\/cm\/assets/, (_m, _method, query) => {
    // Dossier exact, sans les sous-dossiers, comme api/src/cm/apps/content/library/router.py (list_assets) ; « / » = racine du dossier relié.
    const folder = query.get('folder')
    if (folder === null) return assets
    const f = folder.replaceAll(/^\/+|\/+$/g, '')
    return assets.filter(a => a.folder === f)
  }],
  [/\/api\/cm\/proposals\/count/, () => ({ open: own.length ? 3 : 0, by_group: { 1: 3 } })],
  [/\/api\/cm\/proposals/, () => []],
  [/\/api\/cm\/google-identities/, () => ({ account_email: me.email, identities: [] })],
  [/\/api\/cm\/people/, () => ({ org_id: null, my_role: 'admin', can_manage: true, people: [
    { user_id: 1, name: 'Nathan Provost', email: me.email, role: 'admin', owner: true, you: true, pending: false, scope: { all: true, groups: [], accounts: [] } },
    { user_id: 2, name: 'Camille Martin', email: 'camille@exemple.fr', role: 'editor', owner: false, you: false, pending: false, scope: { all: false, groups: [1], accounts: [] } }] })],
  [/\/api\/cm\/transfers$/, () => ({ incoming: [], outgoing: [] })],
  [/\/api\/cm\/account-requests$/, () => ({ incoming: [], outgoing: [] })],
  [/\/api\/tiktok\/accounts\/\d+\/creator-info/, () => ({ can_post: true, creator: { nickname: 'Contes du soir', username: 'contesdusoir', avatar_url: null, privacy_level_options: ['PUBLIC_TO_EVERYONE', 'SELF_ONLY'], comment_disabled: false, duet_disabled: false, stitch_disabled: false, max_video_post_duration_sec: 600 } })],
]

const realFetch = globalThis.fetch?.bind(globalThis)
let verified = false
globalThis.fetch = (async (input: string | Request, init?: RequestInit) => {
  const u = typeof input === 'string' ? input : input.url
  if (!/\/api\//.test(u)) return realFetch(input, init)
  const url = new URL(u, 'https://x'), path = url.pathname
  const method = (init?.method || 'GET').toUpperCase()
  if (state === 'out' && !/public-config/.test(path)) return new Response(JSON.stringify({ detail: 'Connectez-vous.' }), { status: 401 })
  // ?demo=admin&stepup=1 : la première ouverture de l'administration demande le second facteur (fenêtre de re-vérification).
  if (state === 'admin' && qs.get('stepup') && !verified) {
    if (/\/api\/auth\/2fa\/step-up$/.test(path)) return new Response(JSON.stringify({ twofa_required: true, challenge: 'x.eyJzdWIiOiIxIn0.x', methods: { totp: true, passkey: false, recovery: true } }), { status: 200 })
    if (/\/api\/cm\/mobile\/step-up$/.test(path)) { verified = true; return new Response(JSON.stringify({ session: 'demo', expires_in: 3600 }), { status: 200 }) }
    if (/\/api\/cm\/admin/.test(path)) return new Response(JSON.stringify({ detail: 'twofa_session_required' }), { status: 403 })
  }
  for (const [re, fn] of routes) {
    const m = path.match(re)
    if (m) return new Response(JSON.stringify(fn(m, method, url.searchParams)), { status: 200, headers: { 'Content-Type': 'application/json' } })
  }
  return new Response(JSON.stringify(method === 'GET' ? [] : { ok: true }), { status: 200, headers: { 'Content-Type': 'application/json' } })
}) as typeof fetch
export {}
