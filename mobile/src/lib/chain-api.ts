// Appels de Chain Maker (mêmes routes que le site) : catalogue, automatisations, exécutions. Contrat : docs/CM_CHAIN.md.
import { call } from './http'
import {
  chainCatalogPath, chainRuleEnabledPath, chainRulePath, chainRuleReactivatePath, chainRuleRunsPath, chainRulesPath,
  chainRuleTrialPath, chainRuleVersionsPath, chainRunPath,
  type Catalog, type Definition, type Rule, type RuleVersion, type Run, type Trial,
} from '../core/chain.ts'

const send = <T>(method: string, path: string, body?: unknown) =>
  call<T>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) })

export interface RuleInput { title: string; definition: Definition }

export const getChainCatalog = () => call<Catalog>(chainCatalogPath())
export const getChainRules = () => call<Rule[]>(chainRulesPath())
export const getChainRule = (id: number) => call<Rule>(chainRulePath(id))
export const createChainRule = (body: RuleInput) => send<Rule>('POST', chainRulesPath(), body)
export const updateChainRule = (id: number, body: Partial<RuleInput>) => send<Rule>('PATCH', chainRulePath(id), body)
export const deleteChainRule = (id: number) => send<{ ok: boolean }>('DELETE', chainRulePath(id))
export const setChainRuleEnabled = (id: number, enabled: boolean) => send<Rule>('POST', chainRuleEnabledPath(id), { enabled })
export const reactivateChainRule = (id: number) => send<Rule>('POST', chainRuleReactivatePath(id))
export const trialChainRule = (id: number) => send<Trial>('POST', chainRuleTrialPath(id))
export const getChainRuleVersions = (id: number) => call<RuleVersion[]>(chainRuleVersionsPath(id))
export const getChainRuleRuns = (id: number, before?: number) => call<Run[]>(chainRuleRunsPath(id, before))
export const getChainRun = (id: number) => call<Run>(chainRunPath(id))
