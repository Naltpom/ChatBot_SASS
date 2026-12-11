// Fenêtre (i) d'un type de publication : description, plateformes ouvertes par le serveur avec leurs règles, et comptes
// de la personne, grisés s'ils ne peuvent pas recevoir ce type. Les phrases viennent du référentiel partagé.
import type { Account, Config, PostKind } from '../../lib/api'
import type { IconName } from '../../ui/icons'
import { isPlatform, platformDef } from '../../core/platforms.ts'
import {
  BY_ACCOUNT, MAX_UPLOAD_BYTES, kindDescription, kindLabel, kindPlatforms, readableDuration, uploadRules,
  type KindRule, type RuleValue,
} from '../../core/post-kinds.ts'
import { kindAllows, unavailable } from './compose.ts'

/** Icône de chaque type dans la grille du formulaire. */
export const KIND_ICON: Record<PostKind, IconName> = {
  video: 'play', image: 'image', text: 'type', carousel: 'copy', story: 'story', audio: 'music',
  poll: 'list', long_text: 'pilcrow', thread: 'thread', document: 'file',
}

export interface InfoFormat {
  t: (fr: string, vars?: Record<string, string | number>) => string
  /** Nombre dans la langue de l'app (séparateur de milliers, virgule décimale). */
  number: (n: number) => string
}

export interface RuleLine { text: string; byAccount: string | null }
export interface PlatformInfo { platform: string; label: string; rules: RuleLine[] }
export interface AccountInfo<A> { account: A; reason: string | null }
export interface KindInfo<A> {
  label: string
  description: string
  /** Taille d'un fichier envoyé à cm ; null pour un type sans fichier. */
  upload: RuleLine | null
  platforms: PlatformInfo[]
  accounts: AccountInfo<A>[]
}

type InfoAccount = Pick<Account, 'platform' | 'can_publish' | 'needs_reconnect' | 'role' | 'can_post' | 'blocked_reason'>

const KB = 1024
const MB = KB ** 2
const GB = KB ** 3

export function ruleSize(bytes: number, f: InfoFormat): string {
  const [unit, text] = bytes >= GB ? [GB, '{n} Go'] : bytes >= MB ? [MB, '{n} Mo'] : [KB, '{n} Ko']
  return f.t(text, { n: f.number(Math.round((bytes / unit) * 10) / 10) })
}

export function ruleValue(v: RuleValue, f: InfoFormat): string {
  if (v.unit === 'list') return v.value.join(', ')
  if (v.unit === 'sec') {
    const d = readableDuration(v.value)
    return f.t(d.text, { n: f.number(d.n) })
  }
  if (v.unit === 'bytes') return ruleSize(v.value, f)
  return f.number(v.value)
}

export function ruleLine(rule: KindRule, f: InfoFormat): RuleLine {
  const vars = Object.fromEntries(Object.entries(rule.values).map(([k, v]) => [k, ruleValue(v, f)]))
  return { text: f.t(rule.text, vars), byAccount: rule.byAccount ? f.t(BY_ACCOUNT) : null }
}

const networkLabel = (p: string) => (isPlatform(p) ? platformDef(p).label : p)

/** Plafond d'un fichier envoyé à cm : celui du serveur (GET /config), sinon celui du référentiel. */
function uploadLine(config: Pick<Config, 'max_upload_bytes'> | null, f: InfoFormat): RuleLine | null {
  const rule = uploadRules().find(r => r.key === 'max_bytes')
  return rule ? ruleLine({ ...rule, values: { max: { value: config?.max_upload_bytes || MAX_UPLOAD_BYTES, unit: 'bytes' } } }, f) : null
}

/** Ce type a-t-il un fichier (au moins une plateforme du référentiel en fixe les formats) ? */
const hasFile = (kind: PostKind) => kindPlatforms(kind).some(p => p.rules.some(r => r.key === 'formats'))

/** Contenu de la fenêtre. `accounts` : tous ceux de la personne ; seuls ceux où elle peut publier sont gardés,
 *  compatibles d'abord. */
export function kindInfo<A extends InfoAccount>(kind: PostKind, config: Pick<Config, 'post_kinds' | 'max_upload_bytes'> | null,
  accounts: readonly A[], f: InfoFormat): KindInfo<A> {
  const label = f.t(kindLabel(kind))
  const upload = hasFile(kind) ? uploadLine(config, f) : null
  const platforms = kindPlatforms(kind, config?.post_kinds ?? null)
    .map(p => ({ platform: p.platform, label: p.label, rules: p.rules.map(r => ruleLine(r, f)) }))
  const rows = accounts.filter(a => unavailable(a) === null).map(account => ({
    account,
    reason: kindAllows(config, kind, account.platform) ? null : f.t('Pas de « {type} » sur {network}', { type: label, network: networkLabel(account.platform) }),
  }))
  return {
    label,
    description: f.t(kindDescription(kind)),
    upload,
    platforms,
    accounts: [...rows.filter(r => !r.reason), ...rows.filter(r => r.reason)],
  }
}
