// Page du site (cm.chapote.fr) → écran de l'app, paramètres compris : liens de l'assistant, de « Quoi de neuf »
// et des notifications (data.link de la cloche, le même que sur le site). Sans équivalent : null (le lien part
// dans le navigateur). Pur (testé avec Node) : pas de React Native ici.
//   /partage?groupe=&personne=&invitation=&vue=  → /people?group=&person=&invitation=&view=
//   /comptes?compte=<clé>                          → /account-sheet/<clé> ; ?reconnect= gardé ; /accounts d'avant
//   /reglages/notifications?compte=<clé>           → /settings/notifications?account=<clé>
//   /reglages/securite#appareils                   → /settings/security?bloc=appareils

import { ACCOUNT_KEY_RE } from '../core/platforms.ts'

const ROUTES: [RegExp, string][] = [
  [/^\/(planning)?\/?$/, '/'], [/^\/stats\/?$/, '/stats'], [/^\/bibliotheque\/?$/, '/library'],
  [/^\/nouvelle\/?$/, '/new'], [/^\/a-valider\/?$/, '/drafts'], [/^\/(comptes|accounts)\/?$/, '/accounts'],
  [/^\/(partage|personnes|equipe|people)\/?$/, '/people'], [/^\/commentaires\/?$/, '/comments'], [/^\/videos\/?$/, '/videos'],
  [/^\/reglages\/assistant-ia\/?$/, '/assistant-settings'], [/^\/reglages\/compte\/?$/, '/account'], [/^\/reglages\/?$/, '/settings'],
  [/^\/reglages\/preferences\/?$/, '/settings/preferences'], [/^\/reglages\/notifications\/?$/, '/settings/notifications'],
  [/^\/reglages\/securite\/?$/, '/settings/security'], [/^\/reglages\/aide\/?$/, '/settings/help'], [/^\/reglages\/stockage\/?$/, '/storage'],
  [/^\/quoi-de-neuf\/?$/, '/whats-new'],
]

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
  const base = ROUTES.find(([re]) => re.test(p))?.[1] ?? null
  if (!base) return null
  if (base === '/accounts' && ACCOUNT_KEY.test(query.compte || '')) return `/account-sheet/${query.compte}`
  if (base === '/settings/security' && hash === 'appareils') return '/settings/security?bloc=appareils'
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
