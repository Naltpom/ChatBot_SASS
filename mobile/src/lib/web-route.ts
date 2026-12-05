// Page du site (cm.chapote.fr) → écran de l'app, paramètres compris : liens de l'assistant, de « Quoi de neuf »
// et des notifications (data.link de la cloche, le même que sur le site). Sans équivalent : null (le lien part
// dans le navigateur). Pur (testé avec Node) : pas de React Native ici.
//   /partage?groupe=&personne=&invitation=&vue=  → /people?group=&person=&invitation=&view=
//   /comptes?compte=<clé>                          → /account-sheet/<clé> ; ?reconnect= gardé ; /accounts d'avant
//   /reglages/notifications?compte=<clé>           → /settings/notifications?account=<clé>
//   /reglages/securite#appareils                   → /settings/security?bloc=appareils
//   /admin/proto-cut?onglet=projets                → /clip?onglet=projets ; /admin/proto-cut/<id> → /clip/<id>
//   /podcasts/<id>?episode=<id>                    → /podcasts/<id>?episode=<id> ; /stats/podcasts → /podcasts/stats
//   /chain/<id>                                    → /chain/<id> (journal de l'automatisation)

import { ACCOUNT_KEY_RE } from '../core/platforms.ts'

const ROUTES: [RegExp, string][] = [
  [/^\/(planning)?\/?$/, '/'], [/^\/stats\/?$/, '/stats'], [/^\/bibliotheque\/?$/, '/library'],
  [/^\/nouvelle\/?$/, '/new'], [/^\/a-valider\/?$/, '/drafts'], [/^\/(comptes|accounts)\/?$/, '/accounts'],
  [/^\/(partage|personnes|equipe|people)\/?$/, '/people'], [/^\/commentaires\/?$/, '/comments'], [/^\/videos\/?$/, '/videos'],
  [/^\/reglages\/assistant-ia\/?$/, '/assistant-settings'], [/^\/reglages\/compte\/?$/, '/account'], [/^\/reglages\/?$/, '/settings'],
  [/^\/reglages\/preferences\/?$/, '/settings/preferences'], [/^\/reglages\/notifications\/?$/, '/settings/notifications'],
  [/^\/reglages\/securite\/?$/, '/settings/security'], [/^\/reglages\/aide\/?$/, '/settings/help'], [/^\/reglages\/stockage\/?$/, '/storage'],
  [/^\/quoi-de-neuf\/?$/, '/whats-new'], [/^\/admin\/proto-cut\/?$/, '/clip'],
  [/^\/podcasts\/?$/, '/podcasts'], [/^\/stats\/podcasts\/?$/, '/podcasts/stats'], [/^\/chain\/?$/, '/chain'],
]

/** Identifiant d'un projet Clip Maker (api/src/protocut/store.py : lettres, chiffres et tirets). */
const CLIP_JOB = /^[A-Za-z0-9-]{1,64}$/
/** Onglets de la page Proto Cut du site repris par l'écran Clip (« nouveau » est celui par défaut). */
const CLIP_TABS = new Set(['projets', 'reglages'])

/** Clé de compte « tiktok:12 » (plateforme du registre partagé). */
const ACCOUNT_KEY = ACCOUNT_KEY_RE

/** Paramètres de la page du site → ceux de l'écran de l'app (noms anglais côté app). */
const PARAMS: Record<string, Record<string, string>> = {
  '/people': { groupe: 'group', personne: 'person', invitation: 'invitation', vue: 'view' },
  '/accounts': { reconnect: 'reconnect' },
  '/settings/notifications': { compte: 'account' },
}

function parseQuery(q: string): Record<string, string> {
  const out: Record<string, string> = {}
  for (const part of q.split('&')) {
    if (!part) continue
    const i = part.indexOf('=')
    const k = decodeURIComponent((i < 0 ? part : part.slice(0, i)).replace(/\+/g, ' '))
    const v = i < 0 ? '' : decodeURIComponent(part.slice(i + 1).replace(/\+/g, ' '))
    if (k && !(k in out)) out[k] = v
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
  const job = /^\/admin\/proto-cut\/([^/]+)\/?$/.exec(p)
  if (job) return CLIP_JOB.test(job[1]) ? `/clip/${job[1]}` : null
  const rule = /^\/chain\/([^/]+)\/?$/.exec(p)
  if (rule) return /^[1-9]\d*$/.test(rule[1]) ? `/chain/${rule[1]}` : null
  const podcast = /^\/podcasts\/([^/]+)\/?$/.exec(p)
  if (podcast) {
    if (!/^\d+$/.test(podcast[1])) return null
    return /^\d+$/.test(query.episode || '') ? `/podcasts/${podcast[1]}?episode=${query.episode}` : `/podcasts/${podcast[1]}`
  }
  const base = ROUTES.find(([re]) => re.test(p))?.[1] ?? null
  if (!base) return null
  if (base === '/accounts' && ACCOUNT_KEY.test(query.compte || '')) return `/account-sheet/${query.compte}`
  if (base === '/settings/security' && hash === 'appareils') return '/settings/security?bloc=appareils'
  if (base === '/clip') return CLIP_TABS.has(query.onglet) ? `/clip?onglet=${query.onglet}` : '/clip'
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
  const linked = typeof data.link === 'string' && /^\/admin\/proto-cut([/?#]|$)/.test(data.link) ? appPathFor(data.link) : null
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
