// État de chaque réseau pour les pages publiques (accueil, démo, connexion, premiers pas) : un seul module, pour que
// ces pages ne se contredisent jamais ni ne contredisent /fonctionnalites. Les pages publiques montrent la vue d'une
// personne de la bêta (`betaNetworkStates`). Libellés : clés françaises à passer à t().
import { PLATFORM_IDS, platformDef, type Platform } from '../../../core/socle/platforms.ts'
import {
  ACCES_LABEL, ACCES_META, AUDIT_TIKTOK, INFO_PLATEFORMES, META, PLATEFORMES, validationsDe, vueBeta,
  type Acces, type Reseau, type Vue, type VueClient,
} from '../../../core/apps/accueil/landing/features.ts'

/** Validations de plateforme dont dépend ce qu'un client peut faire. */
export interface Approvals { meta: typeof ACCES_META; tiktok: typeof AUDIT_TIKTOK }
export const CURRENT_APPROVALS: Approvals = { meta: ACCES_META, tiktok: AUDIT_TIKTOK }

export interface NetworkState {
  platform: Platform
  /** Nom du registre, jamais traduit. */
  name: string
  access: Acces
  /** Libellé court de la pastille (clé i18n). */
  badge: string
  /** Précision sous la pastille (clé i18n), ou null. */
  detail: string | null
}

type SiteOnly = Exclude<Platform, Reseau>
/** Réseaux absents du tableau des fonctionnalités. `badge` : libellé de la pastille quand il dit mieux que l'accès seul ;
 *  `beta` : précision de la vue bêta. LinkedIn publie, mais ses statistiques attendent la validation de l'entreprise
 *  par LinkedIn. */
const SITE_TABLE: Record<SiteOnly, { access: Acces; badge?: string; detail: string; beta?: string }> = {
  podcast: { access: 'oui', detail: 'Par flux RSS' },
  linkedin: { access: 'limite', badge: 'Sans statistiques', detail: 'Statistiques : validation LinkedIn en attente', beta: 'Sans statistiques pour l’instant' },
}

const inTable = (p: Platform): p is Reseau => (PLATEFORMES as readonly Platform[]).includes(p)

/** Vue « finalisation » dès que la validation qui bloque le réseau est passée. */
function view(p: Reseau, a: Approvals): Vue {
  if (META.includes(p)) return a.meta === 'avance' ? 'finalisation' : 'aujourdhui'
  if (p === 'tiktok') return a.tiktok === 'accepte' ? 'finalisation' : 'aujourdhui'
  return 'aujourdhui'
}

function fromTable(p: Reseau, a: Approvals): Omit<NetworkState, 'platform' | 'name'> {
  const v: VueClient & { etiquette?: string } = INFO_PLATEFORMES[p][view(p, a)]
  // La liste des validations attendues reste remplie une fois le réseau ouvert : elle ne vaut que s'il ne l'est pas.
  const waiting = v.acces === 'oui' ? [] : validationsDe(v)
  const badge = v.acces === 'limite' && v.etiquette ? v.etiquette : ACCES_LABEL[v.acces]
  return { access: v.acces, badge, detail: waiting[0] ?? null }
}

export function networkState(p: Platform, a: Approvals = CURRENT_APPROVALS): NetworkState {
  const name = platformDef(p).label
  if (inTable(p)) return { platform: p, name, ...fromTable(p, a) }
  const row = SITE_TABLE[p]
  return { platform: p, name, access: row.access, badge: row.badge ?? ACCES_LABEL[row.access], detail: row.detail }
}

/** Les réseaux du registre, dans son ordre. */
export function networkStates(a: Approvals = CURRENT_APPROVALS): NetworkState[] {
  return PLATFORM_IDS.map(p => networkState(p, a))
}

/** Vue bêta d'un réseau (`vueBeta`) tant qu'une validation le bloque. Un réseau qu'un client a déjà en partie garde
 *  l'accès `limite` : la démo l'envoie en brouillon. */
function betaState(s: NetworkState, a: Approvals): NetworkState {
  const p = s.platform
  if (!inTable(p)) return s.access === 'limite' ? { ...s, badge: ACCES_LABEL.oui, detail: SITE_TABLE[p].beta ?? null } : s
  if (view(p, a) === 'finalisation') return s
  const b = vueBeta(INFO_PLATEFORMES[p], p)
  return { ...s, access: isOpen(s) ? s.access : b.acces, badge: ACCES_LABEL[b.acces], detail: b.note ?? null }
}

/** Ce que fait une personne de la bêta, réseau par réseau. */
export function betaNetworkStates(a: Approvals = CURRENT_APPROVALS): NetworkState[] {
  return networkStates(a).map(s => betaState(s, a))
}

/** Le réseau reçoit les publications d'un client (même avec une limite). */
export const isOpen = (s: NetworkState): boolean => s.access === 'oui' || s.access === 'limite'

/** Bandeau des réseaux : noms des réseaux ouverts, puis des autres ; `soon` vide si tous sont ouverts. */
export function networkLine(states: readonly NetworkState[] = betaNetworkStates()): { open: string; soon: string } {
  return {
    open: states.filter(isOpen).map(s => s.name).join(' · '),
    soon: states.filter(s => !isOpen(s)).map(s => s.name).join(', '),
  }
}
