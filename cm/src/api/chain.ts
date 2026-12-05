// Chain Maker : catalogue, automatisations, essai, versions et exécutions (docs/CM_CHAIN.md). Types, chemins et règles
// communs au site et à l'app : ../core/chain.ts.
import { call } from '../api'
import {
  chainCatalogPath, chainRuleEnabledPath, chainRulePath, chainRuleReactivatePath, chainRuleRunsPath, chainRulesPath,
  chainRuleTrialPath, chainRuleVersionsPath, chainRunPath,
  type Catalog, type Definition, type Rule, type RuleVersion, type Run, type Trial,
} from '../core/chain.ts'

const send = <T>(method: string, path: string, body?: unknown) =>
  call<T>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) })

export const getChainCatalog = () => call<Catalog>(chainCatalogPath())
export const getRules = () => call<Rule[]>(chainRulesPath())
export const getRule = (id: number) => call<Rule>(chainRulePath(id))

export interface RuleIn { title: string; definition: Definition; enabled?: boolean }
export const createRule = (body: RuleIn) => send<Rule>('POST', chainRulesPath(), body)
export const updateRule = (id: number, body: Partial<Omit<RuleIn, 'enabled'>>) => send<Rule>('PATCH', chainRulePath(id), body)
export const deleteRule = (id: number) => send<{ ok: boolean }>('DELETE', chainRulePath(id))

export const setRuleEnabled = (id: number, enabled: boolean) => send<Rule>('POST', chainRuleEnabledPath(id), { enabled })
/** Automatisation bloquée dont les briques sont revenues. */
export const reactivateRule = (id: number) => send<Rule>('POST', chainRuleReactivatePath(id))
/** Essai sur les 7 derniers jours, sans effet : seul `last_trial` est enregistré. */
export const runTrial = (id: number) => send<Trial>('POST', chainRuleTrialPath(id))

export const getRuleVersions = (id: number) => call<RuleVersion[]>(chainRuleVersionsPath(id))
export const getRuns = (id: number, before?: number) => call<Run[]>(chainRuleRunsPath(id, before))
export const getRun = (id: number) => call<Run>(chainRunPath(id))
