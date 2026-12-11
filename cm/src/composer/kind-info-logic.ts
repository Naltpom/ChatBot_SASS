// Grille et fenêtre (i) des types de publication (Nouvelle publication) : icône de chaque type ; réseaux ouverts par le
// serveur et leurs règles, tirés du référentiel, puis mes comptes, ceux qui ne peuvent pas recevoir ce type à part avec
// leur motif. Les textes sont des clés françaises traduites par `tr` (le dictionnaire du site n'est pas chargeable hors
// de Vite).
import {
  kindDescription, kindLabel, kindPlatforms, MAX_UPLOAD_BYTES, readableDuration, uploadRules,
  type KindPlatform, type KindRule, type RuleValue,
} from '../core/post-kinds.ts'
import { canPost, type PostRight } from '../core/networks.ts'
import type { PostKind } from '../core/platforms.ts'
import { accountAccepts } from '../compose-kinds.ts'
import type { IconName } from '../components/ui'

/** Icône de chaque type dans la grille du choix. */
export const KIND_ICON: Readonly<Record<PostKind, IconName>> = {
  video: 'play', image: 'image', text: 'type', carousel: 'layers', story: 'story', audio: 'music', poll: 'list',
  long_text: 'pilcrow', thread: 'thread', document: 'file',
}

export type Tr = (fr: string, vars?: Record<string, string | number>) => string
type PostKinds = Partial<Record<string, readonly string[]>> | null | undefined

/** Taille lisible : Go, Mo ou Ko, au dixième près. */
export const SIZE_TEXTS = { go: '{n} Go', mo: '{n} Mo', ko: '{n} Ko' } as const
const SIZE_UNITS = [[1024 ** 3, SIZE_TEXTS.go], [1024 ** 2, SIZE_TEXTS.mo], [1024, SIZE_TEXTS.ko]] as const

export function readableSize(bytes: number): { text: string; n: number } {
  const [unit, text] = SIZE_UNITS.find(([u]) => bytes >= u) ?? SIZE_UNITS[2]
  return { text, n: Math.round((bytes / unit) * 10) / 10 }
}

function valueText(v: RuleValue, tr: Tr, num: (n: number) => string): string {
  if (v.unit === 'list') return v.value.join(', ')
  if (v.unit === 'sec') { const d = readableDuration(v.value); return tr(d.text, { n: num(d.n) }) }
  if (v.unit === 'bytes') { const s = readableSize(v.value); return tr(s.text, { n: num(s.n) }) }
  return num(v.value)
}

/** Phrase d'une règle, ses valeurs mises en forme (durée, taille, nombre, liste). */
export function ruleText(rule: KindRule, tr: Tr, num: (n: number) => string): string {
  return tr(rule.text, Object.fromEntries(Object.entries(rule.values).map(([k, v]) => [k, valueText(v, tr, num)])))
}

// Un fichier envoyé à cm ne dépasse jamais `cap`, quel que soit le réseau.
function capped(rule: KindRule, cap: number): KindRule {
  const values = Object.fromEntries(Object.entries(rule.values).map(([k, v]) =>
    [k, v.unit === 'bytes' && v.value > cap ? { ...v, value: cap } : v]))
  return { ...rule, values }
}

function withBytes(rule: KindRule, bytes: number): KindRule {
  return { ...rule, values: Object.fromEntries(Object.entries(rule.values).map(([k, v]) => [k, v.unit === 'bytes' ? { ...v, value: bytes } : v])) }
}

export interface KindInfo { label: string; description: string; platforms: KindPlatform[]; upload: KindRule[] }

/** Contenu de la fenêtre : réseaux de `postKinds` (GET /config ; absent : ceux du référentiel) dans l'ordre du
 *  registre, et la taille d'un fichier envoyé à cm (`maxUploadBytes` du serveur, sinon celle du référentiel) pour un
 *  type qui prend un fichier. */
export function kindInfo(kind: PostKind, postKinds: PostKinds, maxUploadBytes?: number | null): KindInfo {
  const cap = maxUploadBytes || MAX_UPLOAD_BYTES
  const platforms = kindPlatforms(kind, postKinds).map(p => ({ ...p, rules: p.rules.map(r => capped(r, cap)) }))
  const takesFile = kindPlatforms(kind).some(p => p.rules.some(r => r.key === 'formats'))
  const upload = takesFile ? uploadRules().map(r => withBytes(r, cap)) : []
  return { label: kindLabel(kind), description: kindDescription(kind), platforms, upload }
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

/** Mes comptes qui publient : ceux qui reçoivent ce type d'abord, puis les autres avec leur motif, ordre gardé. */
export function kindAccounts<A extends AccountLike>(postKinds: PostKinds, kind: PostKind, accounts: readonly A[]): KindAccount<A>[] {
  const rows = accounts
    .filter(a => a.can_publish && a.role !== 'viewer' && canPost(a))
    .map(account => ({ account, off: accountOff(postKinds, kind, account) }))
  return [...rows.filter(r => !r.off), ...rows.filter(r => r.off)]
}
