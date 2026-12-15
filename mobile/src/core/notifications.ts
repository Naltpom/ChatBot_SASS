// FICHIER COPIÉ depuis shared/cm-core/notifications.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Liens et état d'une notification, communs au site (cm/) et à l'app (mobile/).

export type NotifState = 'open' | 'resolved' | 'expired'

export interface NotifLink {
  label: string
  url: string
  /** true : adresse https:// ouverte hors de l'app ; false : chemin interne (/…). */
  external: boolean
}

const MAX_LINKS = 2

// `data` vient du serveur et s'affiche en lien cliquable : seuls https:// et un chemin interne passent. `//…` et `/\…`
// sont refusés, car les navigateurs les lisent comme une adresse vers un autre site.
function linkTarget(url: string): { url: string, external: boolean } | null {
  if (/\s/.test(url)) return null
  if (/^https:\/\/[^/\\]/i.test(url)) return { url, external: true }
  if (url.startsWith('/') && url[1] !== '/' && url[1] !== '\\') return { url, external: false }
  return null
}

/** Liens de `data.links` ({label, url}) : 2 au plus, libellé non vide, https:// (externe) ou /chemin (interne). */
export function notifLinks(data: unknown): NotifLink[] {
  const links = data && typeof data === 'object' ? (data as { links?: unknown }).links : undefined
  if (!Array.isArray(links)) return []
  const out: NotifLink[] = []
  for (const raw of links) {
    if (out.length >= MAX_LINKS) break
    if (!raw || typeof raw !== 'object') continue
    const { label, url } = raw as { label?: unknown, url?: unknown }
    if (typeof label !== 'string' || typeof url !== 'string' || !label.trim()) continue
    const target = linkTarget(url.trim())
    if (target) out.push({ label: label.trim(), ...target })
  }
  return out
}

interface NotifRow { read: boolean, state?: NotifState, muted?: boolean }

/** Point « non lue » d'une ligne : seulement celles que la pastille du serveur compte (ouvertes, type voulu). */
export function notifUnread(n: NotifRow): boolean {
  return !n.read && (n.state ?? 'open') === 'open' && !n.muted
}

/** « Tout marquer comme lu » : utile tant qu'une ligne n'est pas lue, même hors pastille (coupée, fermée). */
export function anyNotRead(items: readonly NotifRow[] | null | undefined): boolean {
  return !!items?.some(n => !n.read)
}
