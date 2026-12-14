// FICHIER COPIÉ depuis shared/cm-core/apps/chain/rules/chain.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Chain Maker : types de l'API des automatisations, chemins, phrase d'une automatisation et état de sa carte, communs
// au site (cm/) et à l'app (mobile/). Contrat du catalogue : docs/CM_CHAIN.md. Les textes rendus sont des clés
// françaises passées au `t` du projet ; CHAIN_TEXTS les liste pour les tests de traduction des projets.
import { isPlatform, platformDef } from '../../../socle/platforms.ts'
import { listNames, type Translate } from '../../../socle/planning-actions.ts'

export type BrickKind = 'trigger' | 'condition' | 'action'
export type BrickEffect = 'none' | 'notify' | 'write' | 'publish' | 'external'
export type VarType =
  | 'text' | 'number' | 'integer' | 'bool' | 'datetime' | 'duration' | 'url' | 'platform' | 'account' | 'group'
  | 'post' | 'target' | 'video' | 'comment' | 'clip_job' | 'clip' | 'file' | 'json'
export const VAR_TYPES: readonly VarType[] = [
  'text', 'number', 'integer', 'bool', 'datetime', 'duration', 'url', 'platform', 'account', 'group',
  'post', 'target', 'video', 'comment', 'clip_job', 'clip', 'file', 'json',
]

/** Valeur de `x-show-if` : chaque paramètre voisin doit valoir la valeur donnée, ou l'une des valeurs d'une liste. */
export type ShowIf = Record<string, unknown>

/** Schéma d'un paramètre : sous-ensemble de JSON Schema de docs/CM_CHAIN.md. `format` : 'date-time' (texte ISO) ou
 *  'duration' (entier, en secondes). `title` : libellé dans la langue de la personne, sinon le nom du paramètre.
 *  `x-labels` : texte de chaque valeur de `enum`, dans le même ordre et la langue de la personne. `x-var` : type de
 *  variable accepté par un champ entier, en plus d'un entier saisi. `x-filter` : nom du voisin dont la valeur préfixe
 *  les choix proposés (`<plateforme>:<id>`). */
export interface ParamSchema {
  type?: string
  enum?: unknown[]
  minimum?: number
  maximum?: number
  maxLength?: number
  items?: ParamSchema
  required?: string[]
  properties?: Record<string, ParamSchema>
  default?: unknown
  format?: string
  title?: string
  'x-source'?: string
  'x-show-if'?: ShowIf
  'x-kinds'?: Record<string, string[]>
  'x-labels'?: string[]
  'x-var'?: string
  'x-filter'?: string
}

export interface Choice { value: string | number; label: string }

/** Texte d'une valeur d'énumération : son `x-labels`, sinon le nom de la plateforme, sinon la valeur. */
export function enumLabel(schema: ParamSchema | undefined, v: unknown): string {
  const i = schema?.enum?.indexOf(v) ?? -1
  const label = i >= 0 ? schema?.['x-labels']?.[i] : undefined
  if (label) return label
  return isPlatform(v) ? platformDef(v).label : String(v)
}

export interface Brick {
  key: string
  kind: BrickKind
  version: number
  provider: string
  label: string
  /** Phrase dans la langue de la personne ; chaque `{param}` est remplacé par la valeur du paramètre. */
  summary: string
  params: ParamSchema
  outputs: Record<string, string>
  effect?: BrickEffect
  needs?: string[]
}

export type MissingReason = 'cut' | 'announced' | 'absent'
export interface Template {
  key: string
  provider: string
  jobs: string[]
  title: string
  description: string
  gain: string
  definition: Definition
  /** Briques qui manquent à la personne ; vide : modèle utilisable. */
  missing: { key: string; reason: MissingReason }[]
}

export interface Catalog {
  bricks: Brick[]
  templates: Template[]
  /** Choix résolus pour la personne, par nom de `x-source`. */
  choices: Record<string, Choice[]>
}

/** Bloc d'une automatisation ; les sous-étapes d'un bloc de contrôle sont dans `then`, `else` et `steps`. */
export interface Block {
  key: string
  version: number
  params: Record<string, unknown>
  then?: Block[]
  else?: Block[]
  steps?: Block[]
}
export type ConditionNode = Block | { all: ConditionNode[] } | { any: ConditionNode[] } | { not: ConditionNode }
export interface Definition {
  schema_version?: number
  trigger: Block | null
  conditions: ConditionNode[]
  steps: Block[]
}

export type RuleStatus = 'active' | 'paused' | 'blocked' | 'stopped'
export type CreatedVia = 'site' | 'app' | 'routine'
export interface Trial { version: number; count: number; examples: unknown[]; at: string }
export interface Rule {
  id: number
  title: string
  enabled: boolean
  status: RuleStatus
  /** Code de raison, avec son détail après « : » (brick_missing:content.video.age). */
  blocked_reason: string | null
  definition: Definition
  version: number
  failures_in_row: number
  muted_count: number
  muted_at: string | null
  last_trial: Trial | null
  created_via: CreatedVia
  created_at: string
  updated_at: string
}
export interface RuleVersion { version: number; definition: Definition; by_user_id: number | null; at: string }

export type RunStatus = 'running' | 'waiting' | 'succeeded' | 'failed' | 'skipped' | 'cancelled'
export type StepStatus = 'ok' | 'skipped' | 'failed' | 'waiting'
export interface Step {
  idx: number
  brick_key: string
  brick_version: number
  status: StepStatus
  reason_code: string | null
  input: unknown
  output: unknown
  attempts: number
  started_at: string | null
  finished_at: string | null
}
export interface Run {
  id: number
  rule_id: number
  rule_version: number
  trigger_key: string
  parent_run_id: number | null
  depth: number
  status: RunStatus
  reason_code: string | null
  resume_at: string | null
  error: string | null
  started_at: string
  finished_at: string | null
  steps?: Step[]
}

const BASE = '/api/cm/chain'
export const chainCatalogPath = () => `${BASE}/catalog`
export const chainRulesPath = () => `${BASE}/rules`
export const chainRulePath = (id: number) => `${BASE}/rules/${id}`
export const chainRuleEnabledPath = (id: number) => `${BASE}/rules/${id}/enabled`
export const chainRuleReactivatePath = (id: number) => `${BASE}/rules/${id}/reactivate`
export const chainRuleTrialPath = (id: number) => `${BASE}/rules/${id}/trial`
export const chainRuleVersionsPath = (id: number) => `${BASE}/rules/${id}/versions`
/** Exécutions d'une automatisation, des plus récentes aux plus anciennes ; `before` : id de la dernière reçue. */
export const chainRuleRunsPath = (id: number, before?: number) =>
  `${BASE}/rules/${id}/runs${before === undefined ? '' : `?before=${before}`}`
export const chainRunPath = (id: number) => `${BASE}/runs/${id}`
/** Exécutions par page de l'API : une page moins pleine est la dernière. */
export const RUNS_PAGE = 50

export type ReasonCode =
  | 'already_present' | 'removed' | 'access_removed' | 'brick_cut' | 'brick_missing' | 'brick_outdated' | 'quota'
  | 'timeout' | 'depth_max' | 'hourly_cap' | 'plan_limit' | 'condition_false' | 'internal' | 'url_refused' | 'http_failed'
  | 'download_failed' | 'secret_missing' | 'storage_required' | 'options_refused' | 'options_missing' | 'cannot_publish'
  | 'target_refused'
  | 'no_free_slot' | 'not_found' | 'no_post' | 'no_target' | 'not_draft' | 'nothing_to_schedule' | 'schedule_passed'
  | 'not_failed' | 'already_retried' | 'invalid' | 'unknown_reference'
  | 'own_comment' | 'already_replied' | 'reply_blocked_by_flag' | 'keyword_rule' | 'not_supported' | 'flag_locked'
  | 'flags_off' | 'dm_window_closed' | 'private_reply_expired' | 'platform_refused' | 'send_uncertain'
  | 'clip_blocked'
const TEXT = {
  unknownReason: 'raison inconnue ({code})',
  reasonDetail: '{reason} ({detail})',
  skipped: 'ignorée : {reason}',
  days: '{n} j',
  hours: '{n} h',
  minutes: '{n} min',
  seconds: '{n} s',
  yes: 'oui',
  no: 'non',
  missingBrick: 'brique indisponible ({key})',
  or: '{list} ou {last}',
  not: 'non ({x})',
  when: 'Quand {x}',
  if: 'si {x}',
  then: 'alors {x}',
  muted: '{n} déclenchements ignorés : brique coupée',
  trial: 'Essai : {n} fois en 7 jours (version {v})',
  toFill: 'À compléter avant d’activer.',
}
const CARD_LABEL = { on: 'Active', off: 'Inactive', blocked: 'Bloquée', stopped: 'Arrêtée' } as const

export const REASON_TEXT: Readonly<Record<ReasonCode, string>> = {
  already_present: 'déjà présente',
  removed: 'retirée',
  access_removed: 'accès retiré',
  brick_cut: 'brique coupée',
  brick_missing: 'brique indisponible',
  brick_outdated: 'brique à mettre à jour',
  quota: 'quota atteint',
  timeout: 'délai',
  depth_max: 'profondeur max',
  hourly_cap: 'plafond atteint',
  plan_limit: 'plafond du plan',
  condition_false: 'conditions non remplies',
  internal: 'erreur interne',
  url_refused: 'adresse refusée',
  http_failed: 'appel en échec',
  download_failed: 'téléchargement en échec',
  secret_missing: 'secret introuvable',
  storage_required: 'aucun Drive relié (ancienne règle)',
  options_refused: 'options de publication refusées',
  options_missing: 'options de publication à compléter',
  cannot_publish: 'publication impossible sur ce compte',
  target_refused: 'publication refusée par la plateforme',
  no_free_slot: 'aucun créneau libre',
  not_found: 'introuvable',
  no_post: 'aucune publication',
  no_target: 'aucune cible de publication',
  not_draft: 'publication pas en brouillon',
  nothing_to_schedule: 'rien à programmer',
  schedule_passed: 'heure de publication passée',
  not_failed: 'publication pas en échec',
  already_retried: 'déjà relancée',
  invalid: 'paramètres invalides',
  unknown_reference: 'référence inconnue',
  own_comment: 'commentaire écrit par l’un de vos comptes',
  already_replied: 'commentaire déjà répondu',
  reply_blocked_by_flag: 'réponse bloquée par une étiquette',
  keyword_rule: 'réponse laissée à une règle de mot-clé',
  not_supported: 'action indisponible sur cette plateforme',
  flag_locked: 'étiquette posée à la main ou par l’IA',
  flags_off: 'étiquettes non activées sur ce compte',
  dm_window_closed: 'fenêtre de 24 h du message privé fermée',
  private_reply_expired: 'commentaire trop ancien pour une réponse privée',
  platform_refused: 'action refusée par la plateforme',
  send_uncertain: 'envoi non confirmé, il a pu partir',
  clip_blocked: 'projet Clip Maker bloqué',
}
/** Détail d'une raison d'échec de l'action « Appeler une URL » ou du téléchargement d'un fichier par son adresse
 *  (`url_refused:<détail>`, `http_failed:<détail>`, `download_failed:<détail>`, `secret_missing:<détail>`) ; un statut
 *  HTTP (HTTP_STATUS_DETAIL) donne STATUS_DETAIL. */
export const REASON_DETAIL_TEXT: Readonly<Record<string, string>> = {
  'url_refused:not_https': 'adresse non https',
  'url_refused:port': 'port autre que 443',
  'url_refused:private_ip': 'adresse privée',
  'url_refused:hooks_path': 'adresse d’un webhook cm',
  'url_refused:redirect': 'redirection refusée',
  'url_refused:unresolvable': 'nom de domaine introuvable',
  'url_refused:invalid': 'adresse invalide',
  'url_refused:scheme': 'adresse non https',
  'url_refused:credentials': 'identifiants dans l’adresse',
  'url_refused:url': 'adresse invalide',
  'url_refused:not_public': 'adresse privée',
  'url_refused:content_type': 'type de fichier refusé',
  'url_refused:content_encoding': 'réponse compressée refusée',
  'http_failed:timeout': 'délai dépassé',
  'http_failed:unreachable': 'serveur injoignable',
  'http_failed:too_large': 'données envoyées trop grosses',
  'http_failed:invalid_body': 'corps invalide',
  'download_failed:too_large': 'fichier trop gros',
  'download_failed:timeout': 'délai dépassé',
  'download_failed:unreachable': 'serveur injoignable',
  'download_failed:disk': 'écriture du fichier impossible',
  'secret_missing:sign_secret': 'secret de signature',
  'secret_missing:auth_secret': 'secret d’autorisation',
}
const STATUS_DETAIL = 'statut {n}'
/** Forme du détail qui porte un statut HTTP, par code ; le groupe capturé est le statut. */
const HTTP_STATUS_DETAIL: Partial<Record<ReasonCode, RegExp>> = {
  http_failed: /^(\d{3})$/,
  download_failed: /^http_(\d{3})$/,
}

const REASON_CODE = /^[a-z][a-z0-9_]*$/
/** Valeur d'une table de ce module pour une clé venue de l'API ; « constructor » ou « toString » ne remontent pas au
 *  prototype. */
const own = <T>(table: Readonly<Record<string, T>>, key: string): T | undefined => (Object.hasOwn(table, key) ? table[key] : undefined)
/** Raison faite d'un seul mot : un code, ou le nom d'une exception levée par une brique (`KeyError`). */
const REASON_WORD = /^[A-Za-z][A-Za-z0-9_]*$/
/** « brick_missing:content.video.age » → { code: 'brick_missing', detail: 'content.video.age' } ; une raison qui ne
 *  commence pas par un code (message d'un adaptateur : « Threads : texte trop long… ») reste entière dans `code`. */
export function parseReason(reason: string | null | undefined): { code: string; detail: string | null } {
  const s = reason || ''
  const i = s.indexOf(':')
  return i < 0 || !REASON_CODE.test(s.slice(0, i)) ? { code: s, detail: null }
    : { code: s.slice(0, i), detail: s.slice(i + 1) || null }
}
/** Libellé d'un code connu ; un mot inconnu (code, nom d'exception) est annoncé comme tel, un message est rendu tel
 *  quel. */
export function reasonLabel(reason: string | null | undefined, t: Translate): string {
  const { code } = parseReason(reason)
  const text = own<string>(REASON_TEXT, code)
  if (text) return t(text)
  return REASON_WORD.test(code) ? t(TEXT.unknownReason, { code }) : code
}
/** Raison lisible ; son détail est traduit s'il est connu (REASON_DETAIL_TEXT, statut HTTP), sinon le détail d'une
 *  raison de brique (brick_missing:<clé>) donne le nom de la brique, et un détail inconnu reste tel quel. */
export function reasonText(reason: string, catalog: Catalog, t: Translate): string {
  const { code, detail } = parseReason(reason)
  const label = reasonLabel(reason, t)
  if (!detail) return label
  const known = own(REASON_DETAIL_TEXT, `${code}:${detail}`)
  const status = own<RegExp | undefined>(HTTP_STATUS_DETAIL, code)?.exec(detail)?.[1]
  const text = known ? t(known)
    : status ? t(STATUS_DETAIL, { n: status })
      : catalog.bricks.find(b => b.key === detail)?.label ?? detail
  return t(TEXT.reasonDetail, { reason: label, detail: text })
}
/** Raison lisible d'un échec ou d'une attente ; celle d'une exécution ou d'une étape ignorée est déjà dans son statut. */
export const failureReason = (status: string, reason: string | null | undefined, catalog: Catalog, t: Translate): string | null =>
  reason && (status === 'failed' || status === 'waiting') ? reasonText(reason, catalog, t) : null

const RUN_STATUS_TEXT: Record<RunStatus, string> = {
  running: 'en cours', waiting: 'en attente', succeeded: 'réussie', failed: 'en échec', skipped: 'ignorée',
  cancelled: 'annulée',
}
/** Statut d'une exécution ou d'une étape (une étape réussie vaut « ok »), avec sa raison : « ignorée : déjà présente ». */
export function runStatusLabel(status: string, reason: string | null | undefined, t: Translate): string {
  const text = own<string>(RUN_STATUS_TEXT, status === 'ok' ? 'succeeded' : status)
  const label = text ? t(text) : status
  return reason && status === 'skipped' ? t(TEXT.skipped, { reason: reasonLabel(reason, t) }) : label
}

export function formatDuration(seconds: number, t: Translate): string {
  if (seconds > 0 && seconds % 86400 === 0) return t(TEXT.days, { n: seconds / 86400 })
  if (seconds > 0 && seconds % 3600 === 0) return t(TEXT.hours, { n: seconds / 3600 })
  if (seconds % 60 === 0) return t(TEXT.minutes, { n: seconds / 60 })
  return t(TEXT.seconds, { n: seconds })
}

export const isToFill = (v: unknown): boolean =>
  typeof v === 'object' && v !== null && !Array.isArray(v) && (v as Record<string, unknown>)['x-fill'] === true
export const isBlock = (n: unknown): n is Block =>
  typeof n === 'object' && n !== null && typeof (n as Block).key === 'string' && 'version' in n

/** Tous les blocs d'une définition : déclencheur, conditions, étapes et sous-étapes. */
export function blocksOf(def: Definition): Block[] {
  const out: Block[] = []
  const visit = (n: unknown): void => {
    if (Array.isArray(n)) { n.forEach(visit); return }
    if (typeof n !== 'object' || n === null) return
    if (isBlock(n)) out.push(n)
    for (const [k, v] of Object.entries(n)) if (k !== 'params') visit(v)
  }
  visit([def.trigger, def.conditions, def.steps])
  return out
}

const PLACEHOLDER = /\{(\w+)\}/g
function valueText(schema: ParamSchema | undefined, v: unknown, choices: Catalog['choices'], t: Translate): string {
  if (v === undefined || v === null || isToFill(v)) return '…'
  const source = schema?.['x-source'] ?? schema?.items?.['x-source']
  if (Array.isArray(v)) return listNames(v.map(x => valueText({ ...schema?.items, 'x-source': source }, x, choices, t)), t)
  const choice = source ? choices[source]?.find(c => c.value === v) : undefined
  if (choice) return choice.label
  if (schema?.enum) return enumLabel(schema, v)
  if (isPlatform(v)) return platformDef(v).label
  if (typeof v === 'boolean') return t(v ? TEXT.yes : TEXT.no)
  if (schema?.format === 'duration' && typeof v === 'number') return formatDuration(v, t)
  return typeof v === 'object' ? JSON.stringify(v) : String(v)
}

export function blockSentence(block: Block, catalog: Catalog, t: Translate): string {
  const brick = catalog.bricks.find(b => b.key === block.key)
  if (!brick) return t(TEXT.missingBrick, { key: block.key })
  const props = brick.params.properties ?? {}
  return brick.summary.replaceAll(PLACEHOLDER, (m, name: string) =>
    name in props ? valueText(props[name], block.params[name], catalog.choices, t) : m)
}

function conditionSentence(n: ConditionNode, catalog: Catalog, t: Translate): string {
  if ('all' in n) return listNames(n.all.map(c => conditionSentence(c, catalog, t)), t)
  if ('any' in n) {
    const parts = n.any.map(c => conditionSentence(c, catalog, t))
    return parts.length <= 1 ? parts[0] || '' : t(TEXT.or, { list: parts.slice(0, -1).join(', '), last: parts.at(-1) ?? '' })
  }
  if ('not' in n) return t(TEXT.not, { x: conditionSentence(n.not, catalog, t) })
  return blockSentence(n, catalog, t)
}

/** Phrases du déclencheur, de chaque condition et de chaque étape, tirées des `summary` du catalogue. */
export function ruleSentences(def: Definition, catalog: Catalog, t: Translate) {
  return {
    trigger: def.trigger ? blockSentence(def.trigger, catalog, t) : '…',
    conditions: def.conditions.map(c => conditionSentence(c, catalog, t)),
    steps: def.steps.map(s => blockSentence(s, catalog, t)),
  }
}

/** Retire de `text` le mot qui ouvre déjà le modèle (« quand … » sous « Quand {x} »). */
function lead(model: string, text: string, t: Translate): string {
  const word = t(model, { x: '' }).trim().toLowerCase()
  const s = text.toLowerCase().startsWith(`${word} `) ? text.slice(word.length + 1) : text
  return t(model, { x: s })
}

/** Phrase de la carte : « Quand … · si … · alors … », avec la première condition et la première étape. */
export function ruleSummary(def: Definition, catalog: Catalog, t: Translate): string {
  const s = ruleSentences(def, catalog, t)
  const parts = [lead(TEXT.when, s.trigger, t)]
  if (s.conditions.length) parts.push(lead(TEXT.if, s.conditions[0], t))
  parts.push(lead(TEXT.then, s.steps[0] ?? '…', t))
  return parts.join(' · ')
}

/** Clés des briques de la définition absentes du catalogue de la personne, qui n'y montre pas les briques coupées. */
export function missingBricks(def: Definition, catalog: Catalog): string[] {
  const open = new Set(catalog.bricks.map(b => b.key))
  return [...new Set(blocksOf(def).map(b => b.key))].filter(k => !open.has(k))
}

/** Un paramètre de la définition est encore à compléter : l'automatisation ne peut pas être activée. */
export const hasToFill = (def: Definition): boolean => blocksOf(def).some(b => Object.values(b.params ?? {}).some(isToFill))

export type CardTone = 'ok' | 'muted' | 'danger'
export interface CardState {
  state: 'on' | 'off' | 'blocked' | 'stopped'
  label: string
  tone: CardTone
  reason: string | null
  /** Déclenchements ignorés parce que le déclencheur est coupé. */
  muted: string | null
  trial: string | null
  /** L'essai porte sur une autre version que la version enregistrée. */
  trialStale: boolean
  reactivable: boolean
  canToggle: boolean
}

export function cardState(rule: Rule, catalog: Catalog, t: Translate): CardState {
  const state = rule.status === 'blocked' || rule.status === 'stopped' ? rule.status
    : rule.enabled && rule.status === 'active' ? 'on' : 'off'
  const trial = rule.last_trial
  return {
    state,
    label: t(CARD_LABEL[state]),
    tone: state === 'on' ? 'ok' : state === 'off' ? 'muted' : 'danger',
    reason: (state === 'blocked' || state === 'stopped') && rule.blocked_reason ? reasonLabel(rule.blocked_reason, t) : null,
    muted: rule.muted_count > 0 ? t(TEXT.muted, { n: rule.muted_count }) : null,
    trial: trial ? t(TEXT.trial, { n: trial.count, v: trial.version }) : null,
    trialStale: !!trial && trial.version !== rule.version,
    reactivable: (state === 'blocked' && missingBricks(rule.definition, catalog).length === 0) || state === 'stopped',
    canToggle: state === 'on' || state === 'off',
  }
}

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
    toggleHint: state.canToggle && blockedByFill ? t(TEXT.toFill) : null,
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

/** Tous les textes rendus par ce module (clés françaises), `{list} et {last}` de planning-actions compris, chacun une
 *  fois : un même texte sert à plusieurs détails. */
export const CHAIN_TEXTS: readonly string[] = [...new Set([
  ...Object.values(TEXT), ...Object.values(REASON_TEXT), ...Object.values(REASON_DETAIL_TEXT), STATUS_DETAIL,
  ...Object.values(RUN_STATUS_TEXT), ...Object.values(CARD_LABEL), '{list} et {last}',
])]
