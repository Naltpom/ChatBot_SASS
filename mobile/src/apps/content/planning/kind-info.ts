// Fenêtre (i) d'un type de publication : description, plateformes ouvertes par le serveur avec leurs règles, et comptes
// de la personne, grisés s'ils ne peuvent pas recevoir ce type. Les phrases viennent du référentiel partagé.
import type { Account, Config, PostKind } from '../../../lib/api'
import { isPlatform, platformDef } from '../../../core/socle/platforms.ts'
import {
  BY_ACCOUNT, formatRule, kindDescription, kindLabel, kindPlatforms, kindTakesFile, uploadRules,
  type KindRule, type RuleFormat,
} from '../../../core/apps/content/composer/post-kinds.ts'
import { kindAllows, unavailable } from './compose.ts'

export interface RuleLine { text: string; byAccount: string | null }
export interface PlatformInfo { platform: string; label: string; rules: RuleLine[] }
export interface AccountInfo<A> { account: A; reason: string | null }
export interface KindInfo<A> {
  label: string
  description: string
  /** Ligne « Tous les réseaux » : taille d'un fichier envoyé à cm ; null pour un type sans fichier. */
  upload: RuleLine | null
  platforms: PlatformInfo[]
  accounts: AccountInfo<A>[]
}

type InfoAccount = Pick<Account, 'platform' | 'can_publish' | 'needs_reconnect' | 'role' | 'can_post' | 'blocked_reason'>

export function ruleLine(rule: KindRule, f: RuleFormat): RuleLine {
  return { text: formatRule(rule, f), byAccount: rule.byAccount ? f.t(BY_ACCOUNT) : null }
}

const networkLabel = (p: string) => (isPlatform(p) ? platformDef(p).label : p)

/** Ligne « Tous les réseaux » : plafond d'un fichier envoyé à cm, celui du serveur (GET /config), sinon celui du
 *  référentiel. */
function uploadLine(config: Pick<Config, 'max_upload_bytes'> | null, f: RuleFormat): RuleLine | null {
  const rule = uploadRules(config?.max_upload_bytes).find(r => r.key === 'max_bytes')
  return rule ? { text: f.t('Tous les réseaux : {rule}', { rule: formatRule(rule, f) }), byAccount: null } : null
}

/** Contenu de la fenêtre. `accounts` : tous ceux de la personne ; seuls ceux où elle peut publier sont gardés,
 *  compatibles d'abord. */
export function kindInfo<A extends InfoAccount>(kind: PostKind, config: Pick<Config, 'post_kinds' | 'max_upload_bytes'> | null,
  accounts: readonly A[], f: RuleFormat): KindInfo<A> {
  const label = f.t(kindLabel(kind))
  const upload = kindTakesFile(kind) ? uploadLine(config, f) : null
  const platforms = kindPlatforms(kind, config?.post_kinds ?? null)
    .map(p => ({ platform: p.platform, label: p.label, rules: p.rules.map(r => ruleLine(r, f)) }))
  const rows = accounts.filter(a => unavailable(a) === null).map(account => ({
    account,
    reason: kindAllows(config, kind, account.platform) ? null : f.t('Pas de « {kind} » sur {platform}', { kind: label, platform: networkLabel(account.platform) }),
  }))
  return {
    label,
    description: f.t(kindDescription(kind)),
    upload,
    platforms,
    accounts: [...rows.filter(r => !r.reason), ...rows.filter(r => r.reason)],
  }
}
