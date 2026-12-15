// Page publique /types-de-publication, sans React (testée : post-types-logic.test.ts) : une section par type de
// core/apps/content/composer/post-kinds.ts, et pour chacune toutes les plateformes du référentiel avec les phrases de `formatRule`, la même
// mise en forme que la fenêtre (i) du site et de l'app. La page ne dit pas ce qui est ouvert aujourd'hui :
// /fonctionnalites le dit.
import { isPlatform, type Platform, type PostKind } from '../../../core/socle/platforms.ts'
import {
  POST_KIND_ORDER, formatRule, kindDescription, kindLabel, kindPlatforms, uploadRules, type KindRule, type RuleFormat,
} from '../../../core/apps/content/composer/post-kinds.ts'

/** Une phrase de règle traduite ; `byAccount` : la limite réelle dépend du compte (mention à part, `BY_ACCOUNT`). */
export interface RuleLine { text: string; byAccount: boolean }

const ruleLine = (rule: KindRule, f: RuleFormat): RuleLine => ({ text: formatRule(rule, f), byAccount: rule.byAccount })

export interface PlatformRules { platform: Platform; label: string; rules: RuleLine[] }
export interface KindSection { kind: PostKind; label: string; description: string; platforms: PlatformRules[] }

/** Sections dans l'ordre du référentiel ; libellés et descriptions restent des clés, traduites par la page. */
export function kindSections(f: RuleFormat): KindSection[] {
  return POST_KIND_ORDER.map(kind => ({
    kind,
    label: kindLabel(kind),
    description: kindDescription(kind),
    platforms: kindPlatforms(kind).flatMap(p => (isPlatform(p.platform)
      ? [{ platform: p.platform, label: p.label, rules: p.rules.map(r => ruleLine(r, f)) }]
      : [])),
  }))
}

/** Phrases de la ligne globale : taille d'un fichier envoyé à Chapote CM, tous types et réseaux confondus. */
export const uploadLines = (f: RuleFormat): RuleLine[] => uploadRules().map(r => ruleLine(r, f))
