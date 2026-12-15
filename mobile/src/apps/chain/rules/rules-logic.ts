// Liste des automatisations : modèles proposés quand elle est vide, et mise à jour d'une automatisation renvoyée par l'API.
import type { Catalog, Rule, Template } from '../../../core/apps/chain/rules/chain.ts'

/** Modèles proposés : ceux dont la personne a toutes les briques. */
export const usableTemplates = (catalog: Catalog | null | undefined): Template[] =>
  (catalog?.templates ?? []).filter(tpl => tpl.missing.length === 0)

export const withRule = (rules: Rule[], rule: Rule): Rule[] => rules.map(r => (r.id === rule.id ? rule : r))
