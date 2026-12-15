// Grille des types de publication (Nouvelle publication) : cartes grisées quand aucun de mes comptes ne reçoit le
// type. Fenêtre (i) d'un type : réseaux ouverts par le serveur et leurs règles, tirés du référentiel, puis mes
// comptes, ceux qui ne peuvent pas recevoir ce type à part avec leur motif. Les phrases sont mises en forme par
// `formatRule` du référentiel, comme sur la page publique et dans l'app.
import {
  POST_KIND_ORDER, kindAvailability, kindDescription, kindLabel, kindPlatforms, kindTakesFile, uploadRules, type KindPlatform, type KindReason,
  type KindRule, type RuleFormat,
} from '../../../core/apps/content/composer/post-kinds.ts'
import { canPost, type PostRight } from '../../../core/socle/networks.ts'
import type { PostKind } from '../../../core/socle/platforms.ts'
import { accountAccepts } from './compose-kinds.ts'

type PostKinds = Partial<Record<string, readonly string[]>> | null | undefined

export interface KindInfo { label: string; description: string; platforms: KindPlatform[]; upload: KindRule[] }

/** Contenu de la fenêtre : réseaux de `postKinds` (GET /config ; absent : ceux du référentiel) dans l'ordre du
 *  registre avec les tailles du référentiel, et pour un type qui prend un fichier la taille d'un fichier envoyé à cm
 *  (`maxUploadBytes` du serveur, sinon celle du référentiel). */
export function kindInfo(kind: PostKind, postKinds: PostKinds, maxUploadBytes?: number | null): KindInfo {
  return {
    label: kindLabel(kind),
    description: kindDescription(kind),
    platforms: kindPlatforms(kind, postKinds),
    upload: kindTakesFile(kind) ? uploadRules(maxUploadBytes) : [],
  }
}

/** Types de la grille dans l'ordre du référentiel, comme dans l'app ; un type inconnu du référentiel vient après. */
export function gridKinds(kinds: readonly PostKind[]): PostKind[] {
  const rank = (k: PostKind) => { const i = POST_KIND_ORDER.indexOf(k); return i < 0 ? POST_KIND_ORDER.length : i }
  return [...kinds].sort((a, b) => rank(a) - rank(b))
}

export interface KindCard { kind: PostKind; off: boolean; reason: KindReason | null }

/** Cartes de la grille dans l'ordre du référentiel : grisées, avec leur motif, quand aucun compte où je publie ne
 *  reçoit le type. `hide` retire les grisées, sauf le type choisi : il reste visible tant qu'il est choisi. Comptes pas
 *  encore chargés (`accounts` null) : aucune carte grisée ni retirée, sinon toutes le seraient le temps du chargement. */
export function kindCards(kinds: readonly PostKind[], postKinds: PostKinds, accounts: readonly AccountLike[] | null, hide: boolean,
  value: PostKind): KindCard[] {
  return gridKinds(kinds)
    .map(kind => {
      if (!accounts) return { kind, off: false, reason: null }
      const { available, reason } = kindAvailability(kind, accounts, postKinds)
      return { kind, off: !available, reason }
    })
    .filter(c => !hide || !c.off || c.kind === value)
}

/** Motif d'un compte qui ne peut pas recevoir ce type : Instagram géré par la routine (Reel seulement), ou type
 *  absent de son réseau. */
export type AccountOff = 'routine' | 'kind'
export interface KindAccount<A> { account: A; off: AccountOff | null }

interface AccountLike extends PostRight { platform: string; mode?: string | null; can_publish: boolean; role?: string | null }

export function accountOff(postKinds: PostKinds, kind: PostKind, a: AccountLike): AccountOff | null {
  if (accountAccepts(postKinds, kind, a)) return null
  return a.platform === 'instagram' && a.mode === 'routine' && kind !== 'video' ? 'routine' : 'kind'
}

/** Motif affiché sous un compte grisé ; `kind` et `platform` : libellés déjà traduits. */
export function offText(off: AccountOff, kind: string, platform: string, t: RuleFormat['t']): string {
  return off === 'routine'
    ? t('Reel seulement : compte géré par la routine')
    : t('Pas de « {kind} » sur {platform}', { kind, platform })
}

/** Mes comptes qui publient : ceux qui reçoivent ce type d'abord, puis les autres avec leur motif, ordre gardé. */
export function kindAccounts<A extends AccountLike>(postKinds: PostKinds, kind: PostKind, accounts: readonly A[]): KindAccount<A>[] {
  const rows = accounts
    .filter(a => a.can_publish && a.role !== 'viewer' && canPost(a))
    .map(account => ({ account, off: accountOff(postKinds, kind, account) }))
  return [...rows.filter(r => !r.off), ...rows.filter(r => r.off)]
}
