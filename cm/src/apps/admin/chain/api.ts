// Administration de Chain Maker (superadmin) : fiche de chaque brique, plans, attribution et consommation.
// Contrat : docs/CM_CHAIN_PLANS.md §4 (api/src/cm/apps/admin/chain/router.py). Le réglage global d'une brique et
// l'exception d'une personne passent par les routes des fonctionnalités (`setFeatureDefault`, `setUserFeature` de
// ../api.ts), avec la clé `brick.<clé>`.
import { call } from '../../../lib/api'
import { chainCatalogPath, type BrickEffect, type BrickKind, type Catalog } from '../../../core/apps/chain/rules/chain.ts'

const send = <T>(method: string, path: string, body?: unknown) =>
  call<T>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) })

/** Catalogue des modèles, tel que la personne qui regarde le voit. */
export const getChainCatalog = () => call<Catalog>(chainCatalogPath())

const BASE = '/api/cm/admin/chain'

/** Entrée d'une brique, tirée de son schéma de paramètres ; `source` : liste où l'on choisit la valeur. */
export interface BrickInput { name: string; type: string; required: boolean; title: string | null; source: string | null }
export interface BrickOutput { name: string; type: string }
/** Exception d'une personne pour une brique : ouverte (`enabled`) ou fermée pour elle seule. */
export interface BrickException {
  user_id: number; name: string; email: string; enabled: boolean; note: string | null; updated_at: string | null
}
export interface PlanRef { id: number; code: string; label: string }

/** Une brique du catalogue. `feature` : clé `brick.<clé>` ; `default` : réglage global (null = règle `auto`) ;
 *  `rules` : nombre de règles, tous tiroirs, qui la citent ; `cost` : unités par exécution et par ressource. */
export interface AdminBrick {
  key: string; feature: string; kind: BrickKind; provider: string; version: number
  label: string; label_en: string | null; summary: string; summary_en: string | null; usable: boolean
  inputs: BrickInput[]; outputs: BrickOutput[]; cost: Record<string, number>; effect: BrickEffect
  default: boolean | null; auto: string; exceptions: BrickException[]; rules: number; plans: PlanRef[]
}

/** Limites d'un plan, toutes les clés connues de l'API ; null = sans limite. */
export type PlanLimits = Record<string, number | null>
/** Consommation d'une personne face aux limites de son plan, comptée comme pour la décision (mois civil de Paris). */
export type PlanUsage = Record<string, { used: number; max: number | null }>
export interface PlanHolder { user_id: number; name: string; email: string; since: string | null; usage: PlanUsage }
export interface AdminPlan {
  id: number; code: string; label: string; price_cents: number | null; features: string[]; limits: PlanLimits
  created_at: string | null; updated_at: string | null
  /** Titulaires ; présent dans la liste des plans seulement. */
  holders?: PlanHolder[]
}
export interface PlanFields {
  code?: string; label?: string; price_cents?: number | null; features?: string[]; limits?: PlanLimits
}
export interface UserPlan { user_id: number; plan: AdminPlan | null; usage: PlanUsage | null }

export const getChainBricks = () => call<{ bricks: AdminBrick[] }>(`${BASE}/bricks`)
/** Plans triés par code avec leurs titulaires ; `limits` : clés de limites connues, dans l'ordre de l'API. */
export const getChainPlans = () => call<{ plans: AdminPlan[]; limits: string[] }>(`${BASE}/plans`)
/** Refus : 422 `plan_*_invalid`, `plan_feature_unknown`, `plan_limit_unknown` (`data.key` : la clé fautive) ;
 *  409 `plan_code_taken`. */
export const createChainPlan = (fields: PlanFields) => send<AdminPlan>('POST', `${BASE}/plans`, fields)
/** Seuls les champs envoyés changent ; `limits` envoyé remplace toutes les limites. */
export const updateChainPlan = (id: number, fields: PlanFields) => send<AdminPlan>('PATCH', `${BASE}/plans/${id}`, fields)
/** 409 `plan_in_use` tant que le plan est attribué. */
export const deleteChainPlan = (id: number) => send<{ ok: boolean }>('DELETE', `${BASE}/plans/${id}`)
/** Attribue `planId` (remplace le plan précédent) ; null retire le plan. */
export const assignChainPlan = (userId: number, planId: number | null) =>
  send<UserPlan>('PUT', `${BASE}/users/${userId}/plan`, { plan_id: planId })
