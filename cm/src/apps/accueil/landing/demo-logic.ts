// Démo de l'accueil, de l'authentification, de /bienvenue et de la liste d'attente : ce qu'elle montre de chaque
// réseau suit son état du jour (plateformes-logic), pour ne jamais promettre une publication qu'un client n'aurait pas.
// Textes : clés françaises à passer à t().
import { platformDef, type Platform, type PostKind } from '../../../core/socle/platforms.ts'
import { isOpen, type NetworkState } from './platforms-logic.ts'

export const DEMO_KEY = 'cm.demo'
export const DEMO_TITLE = 'Hansel et Gretel — partie 2'
/** Début de la grille des types de Nouvelle publication, « Vidéo » choisie. */
export const DEMO_KINDS: readonly PostKind[] = ['video', 'image', 'text', 'carousel']
export const DEMO_KIND: PostKind = 'video'

export const WHEN = {
  soir: { label: 'Ce soir', time: '18:30', before: '18:29' },
  demain: { label: 'Demain', time: '12:00', before: '11:59' },
} as const
export type When = keyof typeof WHEN
const isWhen = (x: unknown): x is When => x === 'soir' || x === 'demain'

/** `inbox` : envoyée en brouillon, à terminer dans l'app de la plateforme. */
export type Status = 'prog' | 'run' | 'ok' | 'inbox'
export interface DemoNet {
  platform: Platform
  name: string
  /** Réseau fermé aux clients : grisé, pas de choix possible. */
  off: boolean
  /** Pastille d'un réseau fermé (clé i18n), sinon null. */
  badge: string | null
  /** Statut une fois l'heure passée. */
  done: Extract<Status, 'ok' | 'inbox'>
}
export interface DemoChoice { nets: Platform[]; when: When }
export interface Text { text: string; vars?: Record<string, string | number> }

export function demoNets(states: readonly NetworkState[]): DemoNet[] {
  return states.map(s => {
    const off = !isOpen(s)
    const inbox = s.access === 'limite' && platformDef(s.platform).inboxDrafts
    return { platform: s.platform, name: s.name, off, badge: off ? s.badge : null, done: inbox ? 'inbox' : 'ok' }
  })
}

/** Réseaux que le visiteur peut choisir, dans l'ordre de la démo. */
export const choosable = (nets: readonly DemoNet[]): Platform[] => nets.filter(n => !n.off).map(n => n.platform)

/** Choix gardé pour l'inscription. Un choix gardé quand la démo proposait d'autres réseaux reste lisible : on n'en
 *  garde que les réseaux choisissables aujourd'hui, et rien s'il n'en reste aucun. */
export function parseDemoChoice(raw: string | null, nets: readonly DemoNet[]): DemoChoice | null {
  let v: unknown
  try { v = JSON.parse(raw || 'null') } catch { return null }
  if (!v || typeof v !== 'object') return null
  const { nets: picked, when } = v as { nets?: unknown; when?: unknown }
  if (!Array.isArray(picked) || !isWhen(when)) return null
  const kept = choosable(nets).filter(p => picked.includes(p))
  return kept.length ? { nets: kept, when } : null
}

/** Noms des réseaux choisis, dans l'ordre de la démo. */
export const choiceNames = (c: DemoChoice, nets: readonly DemoNet[]): string[] =>
  nets.filter(n => c.nets.includes(n.platform)).map(n => n.name)

/** Statuts une fois l'heure passée (état final de la démo). */
export function finalStatuses(chosen: readonly Platform[], nets: readonly DemoNet[]): Partial<Record<Platform, Status>> {
  return Object.fromEntries(nets.filter(n => chosen.includes(n.platform)).map(n => [n.platform, n.done]))
}

export function statusText(s: Status, name: string): Text {
  switch (s) {
    case 'ok': return { text: 'Publiée' }
    case 'inbox': return { text: 'À terminer dans {app}', vars: { app: name } }
    case 'run': return { text: 'En cours' }
    default: return { text: 'Programmée' }
  }
}

/** Message de fin : « publié » seulement si aucun réseau n'a reçu un brouillon. */
export function doneText(statuses: readonly Status[]): Text {
  const n = statuses.length
  if (statuses.includes('inbox')) return { text: n > 1 ? 'Envoyé à l’heure sur {n} comptes.' : 'Envoyé à l’heure sur {n} compte.', vars: { n } }
  return { text: n > 1 ? 'Publié sur {n} comptes, à l’heure.' : 'Publié sur {n} compte, à l’heure.', vars: { n } }
}

export function programText(count: number, ready: boolean): Text {
  if (!ready) return { text: 'Planifier' }
  return { text: count > 1 ? 'Planifier sur {n} comptes' : 'Planifier sur {n} compte', vars: { n: count } }
}

/** Aide sous le bouton quand il manque un choix ; '' sinon. */
export function hintText(count: number, when: When | null): string {
  if (!count) return 'Choisis au moins un compte.'
  return when ? '' : 'Choisis l’heure.'
}
