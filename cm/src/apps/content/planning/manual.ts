// Publier soi-même : lien attendu par réseau et textes à copier (même logique que l'app mobile). Motifs, exemples et
// textes propres : registres des plateformes (platforms.ts, core/socle/platforms.ts).
import type { Target } from '../../../lib/api'
import { cmPlatform, isPlatform, platformDef, PLATFORM_IDS, publishedLinkOf } from '../../../platforms'

export const LINK_EXAMPLE: Record<string, string> = Object.fromEntries(PLATFORM_IDS.flatMap((p): [string, string][] => {
  const link = publishedLinkOf(p)
  return link ? [[p, link.example]] : []
}))
/** Le lien collé est-il plausible pour ce réseau ? (vide = accepté : facultatif) */
export const linkOk = (platform: string, s: string) => !s.trim() || (publishedLinkOf(platform)?.pattern ?? /^https:\/\//i).test(s.trim())

/** Textes à copier : légende (ou titre + description pour YouTube). */
export function manualTexts(t: Pick<Target, 'platform' | 'options'>, common: string): [string, string][] {
  const o = (t.options || {}) as Record<string, unknown>
  const own = cmPlatform(t.platform)?.sheet.manualTexts
  if (own) return own(o, common)
  const tags = Array.isArray(o.hashtags) && o.hashtags.length ? o.hashtags.map((h: string) => `#${String(h).replace(/^#/, '')}`).join(' ') : ''
  const withTags = (s: string) => (tags && !s.includes(tags) ? `${s}\n\n${tags}` : s).trim()
  // Texte propre de la plateforme (registre commun : légende, texte, description, titre), sinon la légende.
  const key = isPlatform(t.platform) ? platformDef(t.platform).textKey : 'title'
  const text = String((o[key] || o.caption) || common || '').trim()
  return text ? [['Légende', withTags(text)]] : []
}
