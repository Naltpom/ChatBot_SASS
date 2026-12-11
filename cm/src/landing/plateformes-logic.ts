// État de chaque réseau pour les pages publiques (accueil, essais d'accueil, démo, connexion, premiers pas) : un seul
// module, pour que ces pages ne se contredisent jamais ni ne contredisent /fonctionnalites. Les pages publiques montrent
// la vue d'une personne de la bêta (`betaNetworkStates`). Libellés : clés françaises à passer à t().
import { PLATFORM_IDS, platformDef, type Platform } from '../core/platforms.ts'
import {
  ACCES_LABEL, ACCES_META, AUDIT_TIKTOK, INFO_PLATEFORMES, META, PLATEFORMES, validationsDe,
  type Acces, type Reseau, type Vue, type VueClient,
} from '../core/fonctionnalites.ts'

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
/** Réseaux absents du tableau des fonctionnalités. `badge` : libellé de la pastille quand il dit mieux que l'accès seul.
 *  LinkedIn publie, mais ses statistiques attendent la validation de l'entreprise par LinkedIn. */
const SITE_TABLE: Record<SiteOnly, { access: Acces; badge?: string; detail: string }> = {
  podcast: { access: 'oui', detail: 'Par flux RSS' },
  linkedin: { access: 'limite', badge: 'Sans statistiques', detail: 'Statistiques : validation LinkedIn en attente' },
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

/** Précision d'un réseau ouvert avec une limite, dite par ce que la personne fait. */
const BETA_DETAIL: Partial<Record<Platform, string>> = {
  tiktok: 'Tu valides la publication dans l’app TikTok',
  linkedin: 'Sans statistiques pour l’instant',
}

/** Ce que fait une personne de la bêta. Ajoutée à la main comme testeuse de l'app Meta, elle publie sur Instagram,
 *  Threads et Facebook comme si l'app était validée ; ailleurs, les validations du jour. Un réseau ouvert est
 *  « Disponible », sa limite dite en précision : aucune validation attendue n'est nommée. */
export function betaNetworkStates(a: Approvals = CURRENT_APPROVALS): NetworkState[] {
  return networkStates({ ...a, meta: 'avance' }).map(s => (s.access === 'limite'
    ? { ...s, badge: ACCES_LABEL.oui, detail: BETA_DETAIL[s.platform] ?? null }
    : s))
}

/** Le réseau reçoit les publications d'un client (même avec une limite). */
export const isOpen = (s: NetworkState): boolean => s.access === 'oui' || s.access === 'limite'
