// Liste des automatisations (/chain) : modèles proposés quand elle est vide et liens. Carte et ordre de la liste :
// ../../../core/apps/chain/rules/chain.ts, communs avec l'app.
import type { Rule, Template, Catalog } from '../../../core/apps/chain/rules/chain.ts'

/** Modèles utilisables proposés seulement quand la liste est vide. */
export function offeredTemplates(rules: readonly Rule[], catalog: Catalog): Template[] {
  return rules.length ? [] : catalog.templates.filter(tpl => tpl.missing.length === 0)
}

export const templateHref = (key: string) => `/chain/new?modele=${encodeURIComponent(key)}`
export const ruleHref = (id: number) => `/chain/${id}`

export const replaceRule = (rules: readonly Rule[], rule: Rule): Rule[] => rules.map(r => (r.id === rule.id ? rule : r))
