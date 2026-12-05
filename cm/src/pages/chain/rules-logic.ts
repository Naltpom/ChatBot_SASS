// Liste des automatisations (/chain) : carte de chaque automatisation, ordre de la liste et modèles proposés quand elle
// est vide. Phrase et état viennent de ../../core/chain.ts, communs avec l'app.
import { cardState, ruleSentences, ruleSummary, type CardState, type Catalog, type Rule, type Template } from '../../core/chain.ts'
import { hasToFill } from '../../core/chain-form.ts'
import type { Translate } from '../../core/planning-actions.ts'

const TO_FILL = 'À compléter avant d’activer.'

export interface RuleCardView extends CardState {
  summary: string
  /** Conditions et étapes absentes de la phrase de la carte, affichées « +N ». */
  more: string[]
  checked: boolean
  /** Raison pour laquelle l'interrupteur est grisé, sinon null. */
  toggleHint: string | null
  toggleDisabled: boolean
}

export function ruleCard(rule: Rule, catalog: Catalog, t: Translate): RuleCardView {
  const state = cardState(rule, catalog, t)
  const s = ruleSentences(rule.definition, catalog, t)
  const blockedByFill = state.state !== 'on' && hasToFill(rule.definition)
  return {
    ...state,
    summary: ruleSummary(rule.definition, catalog, t),
    more: [...s.conditions.slice(1), ...s.steps.slice(1)],
    checked: state.state === 'on',
    toggleHint: state.canToggle && blockedByFill ? t(TO_FILL) : null,
    toggleDisabled: !state.canToggle || blockedByFill,
  }
}

const STATE_ORDER: Record<CardState['state'], number> = { blocked: 0, stopped: 1, on: 2, off: 3 }
const same: Translate = k => k

/** Celles qui demandent une action d'abord (bloquées, arrêtées), puis actives, puis inactives ; les plus récemment
 *  modifiées en tête dans chaque groupe. */
export function sortRules(rules: readonly Rule[], catalog: Catalog): Rule[] {
  const rank = (r: Rule) => STATE_ORDER[cardState(r, catalog, same).state]
  return [...rules].sort((a, b) => rank(a) - rank(b) || b.updated_at.localeCompare(a.updated_at) || b.id - a.id)
}

/** Modèles utilisables proposés seulement quand la liste est vide. */
export function offeredTemplates(rules: readonly Rule[], catalog: Catalog): Template[] {
  return rules.length ? [] : catalog.templates.filter(tpl => tpl.missing.length === 0)
}

export const templateHref = (key: string) => `/chain/new?modele=${encodeURIComponent(key)}`
export const ruleHref = (id: number) => `/chain/${id}`

export const replaceRule = (rules: readonly Rule[], rule: Rule): Rule[] => rules.map(r => (r.id === rule.id ? rule : r))

export const RULES_LOGIC_TEXTS: readonly string[] = [TO_FILL]
