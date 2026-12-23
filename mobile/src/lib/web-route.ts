// Page du site (cm.chapote.fr) → écran de l'app, paramètres compris : liens de l'assistant, de « Quoi de neuf »
// et des notifications (data.link de la cloche, le même que sur le site). Sans équivalent : null (le lien part
// dans le navigateur). Pur (testé avec Node) : pas de React Native ici.
//   /partage?groupe=&personne=&invitation=&vue=  → /people?group=&person=&invitation=&view=
//   /comptes?compte=<clé>                          → /account-sheet/<clé> ; ?reconnect= gardé ; /accounts d'avant
//   /reglages/notifications?compte=<clé>           → /settings/notifications?account=<clé>
//   /commentaires?vue=keyword                      → /keyword ; autre vue ou sans vue → /comments
//   /reglages/securite#appareils                   → /settings/security?bloc=appareils
//   /reglages/ia?onglet=chatbot                    → /settings/ai?onglet=chatbot ; /reglages/assistant-ia et
//   /reglages/connexions-ia (liens déjà envoyés, redirigés aussi par le site) → onglet Chatbot ou MCP
//   /clip-maker?onglet=projets                     → /clip?onglet=projets ; /clip-maker/<id> → /clip/<id>
//   de même pour /admin/proto-cut[/<id>] (lien des notifications de Proto Cut, favoris)
//   /podcasts → /accounts ; /podcasts/<id> → /account-sheet/podcast:<id> (fiche de l'émission) ; /stats/podcasts → /stats
//   /quoi-de-neuf/<id>                             → /news/<id>
//   /chain/<id>                                    → /chain/<id> (journal de l'automatisation)

import { ACCOUNT_KEY_RE } from '../core/socle/platforms.ts'
import { AI_SETTINGS_TABS } from '../core/apps/espace/settings/ai-settings.ts'

const ROUTES: [RegExp, string][] = [
  [/^\/(planning)?\/?$/, '/'], [/^\/stats\/?$/, '/stats'], [/^\/bibliotheque\/?$/, '/library'],
  [/^\/nouvelle\/?$/, '/new'], [/^\/a-valider\/?$/, '/drafts'], [/^\/(comptes|accounts)\/?$/, '/accounts'],
  [/^\/(partage|personnes|equipe|people)\/?$/, '/people'], [/^\/commentaires\/?$/, '/comments'], [/^\/videos\/?$/, '/videos'],
  [/^\/reglages\/assistant-ia\/?$/, '/settings/ai?onglet=chatbot'], [/^\/reglages\/compte\/?$/, '/account'], [/^\/reglages\/?$/, '/settings'],
  [/^\/reglages\/preferences\/?$/, '/settings/preferences'], [/^\/reglages\/notifications\/?$/, '/settings/notifications'],
  [/^\/reglages\/securite\/?$/, '/settings/security'], [/^\/reglages\/aide\/?$/, '/settings/help'], [/^\/reglages\/stockage\/?$/, '/storage'],
  [/^\/reglages\/connexions-ia\/?$/, '/settings/ai?onglet=mcp'], [/^\/reglages\/ia\/?$/, '/settings/ai'],
  [/^\/quoi-de-neuf\/?$/, '/whats-new'], [/^\/(clip-maker|admin\/proto-cut)\/?$/, '/clip'],
  [/^\/podcasts\/?$/, '/accounts'], [/^\/stats\/podcasts\/?$/, '/stats'], [/^\/chain\/?$/, '/chain'],
]

/** Identifiant d'un projet Clip Maker (api/src/cm/apps/clip/store.py : lettres, chiffres et tirets). */
const CLIP_JOB = /^[A-Za-z0-9-]{1,64}$/
/** Onglets de la page Clip Maker du site repris par l'écran Clip (« nouveau » est celui par défaut). */
const CLIP_TABS = new Set(['projets', 'reglages'])

/** Clé de compte « tiktok:12 » (plateforme du registre partagé). */
const ACCOUNT_KEY = ACCOUNT_KEY_RE

/** Paramètres de la page du site → ceux de l'écran de l'app (noms anglais côté app). */
const PARAMS: Record<string, Record<string, string>> = {
  '/people': { groupe: 'group', personne: 'person', invitation: 'invitation', vue: 'view' },
  '/accounts': { reconnect: 'reconnect' },
  '/settings/notifications': { compte: 'account' },
}

/** Un `%` mal formé (« %E0 », « % ») vaut null : la paire est ignorée au lieu de lever une URIError. */
function decode(s: string): string | null {
  try {
    return decodeURIComponent(s.replaceAll('+', ' '))
  } catch {
    return null
  }
}

function parseQuery(q: string): Record<string, string> {
  const out: Record<string, string> = {}
  for (const part of q.split('&')) {
    if (!part) continue
    const i = part.indexOf('=')
    const k = decode(i < 0 ? part : part.slice(0, i))
    const v = i < 0 ? '' : decode(part.slice(i + 1))
    if (k && v !== null && !(k in out)) out[k] = v
  }
  return out
}

/** `path` : chemin du site, avec ou sans ?… et #… (« /partage?invitation=4 »). */
export function appPathFor(path: string): string | null {
  const m = /^([^?#]*)(?:\?([^#]*))?(?:#(.*))?$/.exec(path || '/')
  if (!m) return null
  const p = m[1] || '/'
  const query = parseQuery(m[2] || '')
  const hash = m[3] || ''
  const v = /^\/videos\/(\d+)\/?$/.exec(p)
  if (v) return `/video/${v[1]}`
  const job = /^\/(?:clip-maker|admin\/proto-cut)\/([^/]+)\/?$/.exec(p)
  if (job) return CLIP_JOB.test(job[1]) ? `/clip/${job[1]}` : null
  const news = /^\/quoi-de-neuf\/([1-9]\d*)\/?$/.exec(p)
  if (news) return `/news/${news[1]}`
  const rule = /^\/chain\/([^/]+)\/?$/.exec(p)
  if (rule) return /^[1-9]\d*$/.test(rule[1]) ? `/chain/${rule[1]}` : null
  const podcast = /^\/podcasts\/([^/]+)\/?$/.exec(p)
  if (podcast) return ACCOUNT_KEY.test(`podcast:${podcast[1]}`) ? `/account-sheet/podcast:${podcast[1]}` : null
  const base = ROUTES.find(([re]) => re.test(p))?.[1] ?? null
  if (!base) return null
  if (base === '/accounts' && ACCOUNT_KEY.test(query.compte || '')) return `/account-sheet/${query.compte}`
  if (base === '/comments' && query.vue === 'keyword') return '/keyword'
  if (base === '/settings/security' && hash === 'appareils') return '/settings/security?bloc=appareils'
  if (base === '/clip') return CLIP_TABS.has(query.onglet) ? `/clip?onglet=${query.onglet}` : '/clip'
  if (base === '/settings/ai') return (AI_SETTINGS_TABS as readonly string[]).includes(query.onglet) ? `/settings/ai?onglet=${query.onglet}` : base
  const names = PARAMS[base]
  if (!names) return base
  const kept = Object.entries(names)
    .filter(([web]) => query[web])
    .map(([web, app]) => `${app}=${encodeURIComponent(query[web])}`)
  return kept.length ? `${base}?${kept.join('&')}` : base
}

/** Adresse complète de cm.chapote.fr → écran de l'app ; null pour tout autre site. */
export function appRoute(url: string): string | null {
  // Pas de new URL(...).pathname : l'URL de React Native ne le fournit pas partout.
  const m = /^https:\/\/cm\.chapote\.fr([/?#].*)?$/.exec(url)
  if (!m) return null
  const rest = m[1] || '/'
  return appPathFor(rest.startsWith('/') ? rest : `/${rest}`)
}

/** Écran ouvert par une notification Clip Maker : son projet (`job_id`), sinon la page de son lien, sinon la liste. */
export function clipNotifPath(data: { job_id?: unknown; link?: unknown }): string {
  const id = data.job_id
  if (typeof id === 'number' && Number.isInteger(id) && id > 0) return `/clip/${id}`
  if (typeof id === 'string' && CLIP_JOB.test(id)) return `/clip/${id}`
  const linked = typeof data.link === 'string' && /^\/(clip-maker|admin\/proto-cut)([/?#]|$)/.test(data.link) ? appPathFor(data.link) : null
  return linked || '/clip'
}

/** Écran ouvert par une notification Chain Maker : le journal de sa règle (`rule_id`), sinon la page de son lien,
 *  sinon la liste. */
export function chainNotifPath(data: { rule_id?: unknown; link?: unknown }): string {
  const id = data.rule_id
  if (typeof id === 'number' && Number.isInteger(id) && id > 0) return `/chain/${id}`
  if (typeof id === 'string' && /^[1-9]\d*$/.test(id)) return `/chain/${id}`
  const linked = typeof data.link === 'string' && /^\/chain([/?#]|$)/.test(data.link) ? appPathFor(data.link) : null
  return linked || '/chain'
}

/**
 * Écran ouvert par une notification : la page de son `link` (chemin interne du site), sinon null. `//…` et `/\…` sont
 * refusés : un navigateur les lit comme une adresse vers un autre site.
 */
export function notifLinkPath(data: unknown): string | null {
  const raw = data && typeof data === 'object' ? (data as { link?: unknown }).link : undefined
  if (typeof raw !== 'string') return null
  const link = raw.trim()
  if (/\s/.test(link) || !link.startsWith('/') || link[1] === '/' || link[1] === '\\') return null
  return appPathFor(link)
}

/** Types d'une publication : leur publication ou leur vidéo est plus précise que leur lien (« /planning »). */
const POST_KINDS: ReadonlySet<string> = new Set(['published', 'failed', 'draft', 'manual'])

/**
 * Écran d'une notification touchée hors des types qui ont leur propre écran : la page de son lien, sinon l'écran
 * Mot-clé pour `keyword_blocked`, sinon null (l'appelant ouvre sa vidéo ou sa publication). Null pour un type de
 * publication.
 * `kind` : `kind` d'une ligne de la cloche ou `type` des données d'un push.
 */
export function notifTarget(kind: unknown, data: unknown): string | null {
  if (typeof kind === 'string' && POST_KINDS.has(kind)) return null
  return notifLinkPath(data) ?? (kind === 'keyword_blocked' ? '/keyword' : null)
}
