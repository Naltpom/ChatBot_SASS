// Chain Maker : catalogue, automatisations, essai, versions et exécutions (docs/CM_CHAIN.md), webhooks entrants et
// secrets du tiroir (docs/CM_CHAIN_HOOKS.md). Types, chemins et règles communs au site et à l'app :
// ../../core/apps/chain/rules/chain.ts, ../../core/apps/chain/rules/chain-hooks.ts.
import { ApiError, call } from '../../lib/api'
import {
  chainCatalogPath, chainRuleEnabledPath, chainRulePath, chainRuleReactivatePath, chainRuleRunsPath, chainRulesPath,
  chainRuleTrialPath, chainRuleVersionsPath, chainRunPath,
  type Catalog, type Definition, type Rule, type RuleVersion, type Run, type Trial,
} from '../../core/apps/chain/rules/chain.ts'
import {
  chainRuleHookCallsPath, chainRuleHookPath, chainRuleHookRotatePath, chainSecretPath, chainSecretsPath,
  type ChainSecret, type Hook, type HookCall, type HookMode, type HookSecrets,
} from '../../core/apps/chain/rules/chain-hooks.ts'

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

/** Webhook de l'automatisation, null si elle n'en a pas encore. */
export const getRuleHook = (id: number) => call<Hook>(chainRuleHookPath(id)).catch((e: unknown): null => {
  if (e instanceof ApiError && e.status === 404 && e.data?.code === 'hook_not_found') return null
  throw e
})
/** Création et régénération : seules réponses qui portent le jeton et le secret. */
export const createRuleHook = (id: number, mode: HookMode) => send<Hook & HookSecrets>('POST', chainRuleHookPath(id), { mode })
export const rotateRuleHook = (id: number) => send<Hook & HookSecrets>('POST', chainRuleHookRotatePath(id))
export const updateRuleHook = (id: number, body: { enabled?: boolean; mode?: HookMode }) => send<Hook>('PATCH', chainRuleHookPath(id), body)
export const deleteRuleHook = (id: number) => send<{ ok: boolean }>('DELETE', chainRuleHookPath(id))
export const getRuleHookCalls = (id: number, before?: number) => call<HookCall[]>(chainRuleHookCallsPath(id, before))

export const getChainSecrets = () => call<ChainSecret[]>(chainSecretsPath())
/** Ajoute le secret ou remplace sa valeur ; l'API ne la rend jamais. */
export const putChainSecret = (name: string, value: string) => send<ChainSecret>('PUT', chainSecretPath(name), { value })
export const deleteChainSecret = (name: string) => send<{ ok: boolean }>('DELETE', chainSecretPath(name))
