// FICHIER COPIÉ depuis shared/cm-core/apps/chain/rules/chain-form.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Formulaire d'une brique de Chain Maker généré par son schéma (docs/CM_CHAIN.md), commun au site (cm/) et à l'app
// (mobile/) : champs, visibilité (x-show-if), champs à compléter (x-fill), validation et variables `{{…}}` compatibles,
// blocs adressés par leur chemin et définition envoyée. Un type que ce module ne connaît pas devient un champ JSON. Les
// textes rendus sont des clés françaises passées au `t` du projet ; CHAIN_FORM_TEXTS les liste.
import {
  VAR_TYPES, enumLabel, isBlock, isToFill, type Block, type Brick, type Catalog, type Choice, type ConditionNode, type Definition,
  type ParamSchema, type VarType,
} from './chain.ts'
import { HOOK_TRIGGER, URL_CALL } from './chain-hooks.ts'
import { isPlatform } from '../../../socle/platforms.ts'
import type { Translate } from '../../../socle/planning-actions.ts'

export type FieldKind = 'text' | 'number' | 'integer' | 'boolean' | 'enum' | 'choice' | 'list' | 'date' | 'duration' | 'json'
type ItemKind = 'text' | 'number' | 'integer'

export interface Field {
  name: string
  label: string
  kind: FieldKind
  /** Plusieurs valeurs : enum, choice ou list. */
  multiple: boolean
  itemKind?: ItemKind
  required: boolean
  /** Valeur encore à compléter (modèle) : obligatoire avant d'activer. */
  toFill: boolean
  options: Choice[]
  /** La source d'un choix a des valeurs : une liste vide après le filtre `x-filter` ne laisse alors rien passer. */
  choicesLoaded: boolean
  source?: string
  min?: number
  max?: number
  maxLength?: number
  /** Types des variables acceptées. */
  varTypes: VarType[]
}

export interface Variable { name: string; type: string }

/** Paramètre dont les choix (enum) sont restreints par le `x-kinds` d'un voisin : les natures de la plateforme choisie. */
const KINDS_PARAM = 'kind'
const TEXT_VARS: VarType[] = ['text', 'number', 'integer', 'bool', 'datetime', 'duration', 'url', 'platform']
const SOURCE_VARS: Record<string, VarType[]> = {
  accounts: ['account'], groups: ['group'], platforms: ['platform'], 'chain.secrets': [], library_sources: [],
}
const SCALARS = ['string', 'number', 'integer']

function kindOf(s: ParamSchema): { kind: FieldKind; multiple: boolean; itemKind?: ItemKind } {
  const multiple = s.type === 'array'
  const one = multiple ? s.items : s
  const json = { kind: 'json' as const, multiple: false }
  if (!one || !SCALARS.concat('boolean').includes(one.type ?? '')) return json
  if (s['x-source'] || one['x-source']) return one.type === 'boolean' ? json : { kind: 'choice', multiple }
  if (one.enum) return { kind: 'enum', multiple }
  if (multiple) return one.format || one.type === 'boolean' ? json : { kind: 'list', multiple, itemKind: one.type === 'string' ? 'text' : one.type as ItemKind }
  if (one.type === 'string' && one.format === 'date-time') return { kind: 'date', multiple }
  if (one.type === 'integer' && one.format === 'duration') return { kind: 'duration', multiple }
  if (one.format) return json
  return { kind: one.type === 'string' ? 'text' : one.type as FieldKind, multiple }
}

/** Pilotes d'une brique, comme l'API : `kind`, un champ porteur d'`x-kinds`, un champ nommé dans le `x-show-if` d'un
 *  autre, ou une énumération à une seule valeur. Leur valeur décide des champs montrés ou des valeurs permises : ils
 *  n'acceptent aucune variable. */
function pilotNames(props: Record<string, ParamSchema>): Set<string> {
  const named = new Set(Object.values(props).flatMap(s => Object.keys(s['x-show-if'] ?? {})))
  return new Set(Object.entries(props).filter(([name, s]) =>
    name === KINDS_PARAM || Object.keys(s['x-kinds'] ?? {}).length > 0 || named.has(name) || s.enum?.length === 1).map(([name]) => name))
}

const isVarType = (v: unknown): v is VarType => (VAR_TYPES as readonly unknown[]).includes(v)

function varTypesOf(kind: FieldKind, itemKind: ItemKind | undefined, source: string | undefined, options: Choice[],
  xVar: unknown): VarType[] {
  if (isVarType(xVar)) return [xVar]
  const k = kind === 'list' ? itemKind : kind
  switch (k) {
    case 'text': return TEXT_VARS
    case 'number': return ['number', 'integer']
    case 'integer': return ['integer']
    case 'boolean': return ['bool']
    case 'date': return ['datetime']
    case 'duration': return ['duration']
    case 'choice': return SOURCE_VARS[source ?? ''] ?? ['text']
    case 'enum': return options.length && options.every(o => isPlatform(o.value)) ? ['platform', 'text'] : ['text']
    default: return [...VAR_TYPES]
  }
}

function shown(name: string, props: Record<string, ParamSchema>, params: Record<string, unknown>, seen: Set<string>): boolean {
  const cond = props[name]?.['x-show-if']
  if (!cond) return true
  if (seen.has(name)) return false
  const next = new Set(seen).add(name)
  return Object.entries(cond).every(([k, want]) =>
    shown(k, props, params, next) && (Array.isArray(want) ? want.includes(params[k]) : params[k] === want))
}

function enumOptions(name: string, one: ParamSchema, props: Record<string, ParamSchema>, params: Record<string, unknown>): Choice[] {
  let values = (one.enum ?? []).filter((v): v is string | number => typeof v === 'string' || typeof v === 'number')
  if (name === KINDS_PARAM) {
    for (const [other, s] of Object.entries(props)) {
      const chosen = params[other], kinds = s['x-kinds']
      if (kinds && typeof chosen === 'string' && kinds[chosen]) values = values.filter(v => kinds[chosen].includes(String(v)))
    }
  }
  return values.map(v => ({ value: v, label: enumLabel(one, v) }))
}

// Les choix d'un compte valent « <plateforme>:<id> » : `x-filter` nomme le voisin qui donne la plateforme, ou une liste
// de plateformes. Sans valeur, son énumération borne déjà les plateformes possibles. `null` : aucune restriction, car
// une variable peut valoir n'importe quelle plateforme.
function filterPlatforms(props: Record<string, ParamSchema>, by: string | undefined,
  params: Record<string, unknown>): string[] | null {
  if (!by) return null
  const chosen = params[by]
  if (typeof chosen === 'string' && chosen && !isVariable(chosen)) return [chosen]
  if (Array.isArray(chosen) && chosen.length) {
    return chosen.every(v => typeof v === 'string' && !isVariable(v)) ? chosen as string[] : null
  }
  if (!isEmpty(chosen)) return null
  const values = props[by]?.enum ?? props[by]?.items?.enum
  return values ? values.map(String) : null
}

const ofPlatforms = (value: string, platforms: readonly string[]) => platforms.some(p => value.startsWith(`${p}:`))

function choiceOptions(s: ParamSchema, one: ParamSchema, all: Choice[], props: Record<string, ParamSchema>,
  params: Record<string, unknown>): Choice[] {
  const platforms = filterPlatforms(props, s['x-filter'] ?? one['x-filter'], params)
  return platforms ? all.filter(o => ofPlatforms(String(o.value), platforms)) : all
}

/** Champs visibles d'un schéma de paramètres, dans l'ordre de `properties`. */
export function fieldsOf(schema: ParamSchema, params: Record<string, unknown>, choices: Catalog['choices']): Field[] {
  const props = schema.properties ?? {}
  const pilots = pilotNames(props)
  return Object.entries(props).filter(([name]) => shown(name, props, params, new Set())).map(([name, s]) => {
    const { kind, multiple, itemKind } = kindOf(s)
    const one = (s.type === 'array' ? s.items : s) ?? {}
    const source = s['x-source'] ?? one['x-source']
    const all = kind === 'choice' ? choices[source ?? ''] ?? [] : []
    const options = kind === 'choice' ? choiceOptions(s, one, all, props, params)
      : kind === 'enum' ? enumOptions(name, one, props, params) : []
    return {
      name, label: s.title || name, kind, multiple, itemKind, source, options, choicesLoaded: all.length > 0,
      required: (schema.required ?? []).includes(name),
      toFill: isToFill(params[name]),
      min: one.minimum, max: one.maximum, maxLength: one.maxLength,
      varTypes: pilots.has(name) ? [] : varTypesOf(kind, itemKind, source, options, s['x-var']),
    }
  })
}

const VAR_RE = /\{\{\s*([\w.]+)\s*\}\}/g
const WHOLE_VAR_RE = /^\{\{\s*([\w.]+)\s*\}\}$/
const typeOfVar = (v: Variable): VarType => (VAR_TYPES as readonly string[]).includes(v.type) ? v.type as VarType : 'json'

/** La valeur entière est une variable `{{…}}`. */
export const isVariable = (v: unknown): v is string => typeof v === 'string' && WHOLE_VAR_RE.test(v)

const VAR_TYPE_LABEL: Record<VarType, string> = {
  text: 'texte', number: 'nombre', integer: 'nombre entier', bool: 'oui ou non', datetime: 'date et heure',
  duration: 'durée', url: 'adresse web', platform: 'plateforme', account: 'compte', group: 'groupe',
  post: 'publication', target: 'cible de publication', video: 'vidéo', comment: 'commentaire', clip_job: 'découpe',
  clip: 'extrait', file: 'fichier', json: 'données',
}
export const varTypeLabel = (v: Variable, t: Translate): string => t(VAR_TYPE_LABEL[typeOfVar(v)])

const ORIGIN_RE = /^https:\/\/([^/?#]*)/i
const HAS_VAR_RE = /\{\{\s*[\w.]+\s*\}\}/

/** Adresse dont le schéma, l'hôte ou le port viendrait d'une variable, refusée par l'API : seuls chemin et requête
 *  d'une adresse en `https://<hôte>` en acceptent. */
export function templatedOrigin(url: unknown): boolean {
  if (typeof url !== 'string' || !HAS_VAR_RE.test(url)) return false
  const origin = ORIGIN_RE.exec(url.trim())
  return origin === null || HAS_VAR_RE.test(origin[1])
}

/** Variables à proposer au champ ; `at` : brique et valeur du champ. À l'adresse de « appeler une URL », aucune tant
 *  qu'une variable ajoutée au bout de la valeur ferait l'hôte. */
export function compatibleVars(field: Field, vars: readonly Variable[], at?: { key?: string; value?: unknown }): Variable[] {
  if (at?.key === URL_CALL && field.name === 'url') {
    const before = typeof at.value === 'string' ? at.value : ''
    if (templatedOrigin(`${before}{{x}}`)) return []
  }
  return vars.filter(v => (field.varTypes as string[]).includes(typeOfVar(v)))
}

const HOOK_VAR_LISTS: Record<string, VarType> = { text_vars: 'text', number_vars: 'number', url_vars: 'url' }

/** Variables `hook.<nom>` déclarées par un déclencheur « webhook reçu », comme l'API : un nom déclaré deux fois garde
 *  le type de sa première liste. */
export function hookVariables(trigger: Block | null): Variable[] {
  if (trigger?.key !== HOOK_TRIGGER) return []
  const types = new Map<string, VarType>()
  for (const [list, type] of Object.entries(HOOK_VAR_LISTS)) {
    const names = trigger.params?.[list]
    for (const name of Array.isArray(names) ? names : []) {
      if (typeof name === 'string' && !types.has(name)) types.set(name, type)
    }
  }
  return [...types].map(([name, type]) => ({ name: `hook.${name}`, type }))
}

/** Variables offertes à l'étape `before` (indice dans `steps`) : sorties du déclencheur (`trigger.<sortie>`), variables
 *  du webhook (`hook.<nom>`) et sorties des étapes précédentes (`steps.<n>.<sortie>`, n compté à partir de 1). */
export function ruleVariables(def: Definition, catalog: Catalog, before = def.steps.length): Variable[] {
  const outputs = (b: Block | null) => Object.entries(catalog.bricks.find(x => x.key === b?.key)?.outputs ?? {})
  return [
    ...outputs(def.trigger).map(([name, type]) => ({ name: `trigger.${name}`, type })),
    ...hookVariables(def.trigger),
    ...def.steps.slice(0, before).flatMap((s, i) => outputs(s).map(([name, type]) => ({ name: `steps.${i + 1}.${name}`, type }))),
  ]
}

/** Adresse d'un nœud dans la définition : ['steps', 0, 'then', 1], ['conditions', 2, 'all', 0], ['trigger']. */
export type Path = (string | number)[]
export type Slot = 'then' | 'else' | 'steps'
export const SLOTS: readonly Slot[] = ['then', 'else', 'steps']
// Le catalogue ne dit pas quelles sous-listes porte un bloc de contrôle : celles des blocs de contrôle de Chain, plus
// celles déjà présentes dans le bloc (modèle, automatisation enregistrée).
export const CONTROL_SLOTS: Record<string, Slot[]> = { 'chain.flow.if': ['then', 'else'], 'chain.flow.for_each': ['steps'] }
export const SLOT_LABEL: Record<Slot, string> = { then: 'Si oui', else: 'Sinon', steps: 'Pour chaque élément' }

export const slotsOf = (block: Block): Slot[] =>
  SLOTS.filter(s => CONTROL_SLOTS[block.key]?.includes(s) || Array.isArray(block[s]))

/** Variables offertes au bloc à `path` : rien au déclencheur, ses sorties aux conditions ; à une étape, celles du
 *  déclencheur et des étapes qui la précèdent ; à une sous-étape, en plus celles de l'étape qui la contient (`item`
 *  et `index` d'une boucle, `result` d'un « si »), comme l'API. */
export function blockVariables(def: Definition, catalog: Catalog, path: Path): Variable[] {
  if (path[0] === 'conditions') return ruleVariables(def, catalog, 0)
  if (path[0] !== 'steps' || path.length < 2) return []
  const i = Number(path[1])
  return ruleVariables(def, catalog, path.length > 2 ? i + 1 : i)
}

/** Chaque bloc de la définition avec son chemin : déclencheur, conditions, étapes et sous-étapes. */
export function blockPaths(def: Definition): { path: Path; block: Block }[] {
  const out: { path: Path; block: Block }[] = []
  const visitBlock = (block: Block, path: Path) => {
    out.push({ path, block })
    for (const s of SLOTS) (block[s] ?? []).forEach((child, i) => visitBlock(child, [...path, s, i]))
  }
  const visitNode = (node: ConditionNode, path: Path) => {
    if (isBlock(node)) visitBlock(node, path)
    else if ('all' in node) node.all.forEach((c, i) => visitNode(c, [...path, 'all', i]))
    else if ('any' in node) node.any.forEach((c, i) => visitNode(c, [...path, 'any', i]))
    else if ('not' in node) visitNode(node.not, [...path, 'not'])
  }
  if (def.trigger) visitBlock(def.trigger, ['trigger'])
  def.conditions.forEach((c, i) => visitNode(c, ['conditions', i]))
  def.steps.forEach((s, i) => visitBlock(s, ['steps', i]))
  return out
}

export type FieldErrorCode =
  | 'required' | 'to_fill' | 'type' | 'enum' | 'minimum' | 'maximum' | 'max_length' | 'json' | 'unknown_variable'
  | 'variable_type' | 'hook_var_name' | 'hook_var_duplicate' | 'hook_vars_max'
export interface FieldError { name: string; code: FieldErrorCode; params?: Record<string, string | number> }

type Check = { code: FieldErrorCode; params?: Record<string, string | number> } | null

function checkVars(field: Field, v: string, vars: readonly Variable[]): Check | undefined {
  const whole = WHOLE_VAR_RE.exec(v)
  const names = whole ? [whole[1]] : [...v.matchAll(VAR_RE)].map(m => m[1])
  if (!names.length) return undefined
  const textual = field.kind === 'text' || field.itemKind === 'text'
  if (!whole && !textual) return { code: 'type' }
  for (const name of names) {
    const found = vars.find(x => x.name === name)
    if (!found) return { code: 'unknown_variable', params: { name } }
    if (!(field.varTypes as string[]).includes(typeOfVar(found))) return { code: 'variable_type', params: { name } }
  }
  return null
}

function checkRange(field: Field, n: number): Check {
  if (field.min !== undefined && n < field.min) return { code: 'minimum', params: { min: field.min } }
  if (field.max !== undefined && n > field.max) return { code: 'maximum', params: { max: field.max } }
  return null
}

function checkOne(field: Field, v: unknown, vars: readonly Variable[]): Check {
  if (typeof v === 'string') {
    const byVar = checkVars(field, v, vars)
    if (byVar !== undefined) return byVar
  }
  const kind = field.kind === 'list' ? field.itemKind : field.kind
  switch (kind) {
    case 'text':
      if (typeof v !== 'string') return { code: 'type' }
      return field.maxLength !== undefined && v.length > field.maxLength ? { code: 'max_length', params: { max: field.maxLength } } : null
    case 'number': return typeof v === 'number' && Number.isFinite(v) ? checkRange(field, v) : { code: 'type' }
    case 'integer': return Number.isInteger(v) ? checkRange(field, v as number) : { code: 'type' }
    case 'duration': return Number.isInteger(v) && (v as number) >= 0 ? checkRange(field, v as number) : { code: 'type' }
    case 'boolean': return typeof v === 'boolean' ? null : { code: 'type' }
    case 'date': return typeof v === 'string' && !Number.isNaN(Date.parse(v)) ? null : { code: 'type' }
    case 'enum': return field.options.some(o => o.value === v) ? null : { code: 'enum' }
    case 'choice':
      if (typeof v !== 'string' && typeof v !== 'number') return { code: 'type' }
      return !field.choicesLoaded || field.options.some(o => o.value === v) ? null : { code: 'enum' }
    default: return null
  }
}

const HOOK_VAR_NAME = /^[a-z][a-z0-9_]{0,39}$/
export const HOOK_VARS_MAX = 20

/** Erreur des listes de variables d'un déclencheur « webhook reçu », comme l'API : nom mal formé, nom déjà déclaré
 *  (dans la même liste ou une précédente), plus de HOOK_VARS_MAX en tout ; portée par la liste fautive. */
export function hookVarsError(params: Record<string, unknown>): FieldError | null {
  const seen = new Set<string>()
  for (const list of Object.keys(HOOK_VAR_LISTS)) {
    const names = params[list]
    if (!Array.isArray(names)) continue
    if (seen.size + names.length > HOOK_VARS_MAX) return { name: list, code: 'hook_vars_max', params: { max: HOOK_VARS_MAX } }
    for (const n of names) {
      if (typeof n !== 'string' || !HOOK_VAR_NAME.test(n)) return { name: list, code: 'hook_var_name' }
      if (seen.has(n)) return { name: list, code: 'hook_var_duplicate', params: { name: n } }
      seen.add(n)
    }
  }
  return null
}

// Comme l'API : un objet JSON dont les textes, à toute profondeur, ne citent que des variables connues, de tout type.
function objectVars(value: unknown, vars: readonly Variable[]): Check {
  if (typeof value === 'string') {
    const name = [...value.matchAll(VAR_RE)].map(m => m[1]).find(n => !vars.some(x => x.name === n))
    return name === undefined ? null : { code: 'unknown_variable', params: { name } }
  }
  const children = Array.isArray(value) ? value : value !== null && typeof value === 'object' ? Object.values(value) : []
  for (const child of children) {
    const err = objectVars(child, vars)
    if (err) return err
  }
  return null
}

const isPlainObject = (v: unknown): v is Record<string, unknown> => v !== null && typeof v === 'object' && !Array.isArray(v)
const isEmpty = (v: unknown) => v === undefined || v === null || v === '' || (Array.isArray(v) && v.length === 0)

/** Erreurs des champs visibles, une au plus par champ. Sans `activating`, un champ à compléter (x-fill) est permis.
 *  `key` : clé de la brique, pour ses contrôles propres (variables du déclencheur « webhook reçu », hôte de l'adresse de
 *  « appeler une URL »). */
export function validateParams(schema: ParamSchema, params: Record<string, unknown>,
  opts: { choices: Catalog['choices']; vars: readonly Variable[]; activating?: boolean; key?: string }): FieldError[] {
  const errors: FieldError[] = []
  const props = schema.properties ?? {}
  for (const field of fieldsOf(schema, params, opts.choices)) {
    const v = params[field.name]
    let err: Check
    if (field.toFill) err = opts.activating ? { code: 'to_fill' } : null
    else if (isEmpty(v)) err = field.required ? { code: 'required' } : null
    else if (props[field.name]?.type === 'object' && !(typeof v === 'string' && HAS_VAR_RE.test(v))) {
      err = isPlainObject(v) ? objectVars(v, opts.vars) : { code: 'type' }
    }
    else if (field.multiple && !Array.isArray(v)) {
      const byVar = typeof v === 'string' ? checkVars(field, v, opts.vars) : undefined
      err = byVar === undefined ? { code: 'type' } : byVar
    }
    else if (field.multiple) err = (v as unknown[]).map(x => checkOne(field, x, opts.vars)).find(e => e) ?? null
    else err = checkOne(field, v, opts.vars)
    if (err) errors.push({ name: field.name, ...err })
  }
  const hook = opts.key === HOOK_TRIGGER ? hookVarsError(params) : null
  if (hook && !errors.some(e => e.name === hook.name)) errors.push(hook)
  if (opts.key === URL_CALL && templatedOrigin(params.url) && !errors.some(e => e.name === 'url')) {
    errors.push({ name: 'url', code: 'type' })
  }
  return errors
}

/** Paramètres à enregistrer : seulement ceux du schéma et visibles. */
export function paramsToSend(schema: ParamSchema, params: Record<string, unknown>): Record<string, unknown> {
  const props = schema.properties ?? {}
  return Object.fromEntries(Object.entries(params).filter(([k]) => k in props && shown(k, props, params, new Set())))
}

// Une valeur saisie dans un pilote retire ce qu'elle ne permet plus : les comptes hors de ses plateformes (`platforms`,
// `null` : aucun retrait) dans les champs dont `x-filter` la nomme, et une nature absente de son `x-kinds`. Une variable
// ou une valeur à compléter reste. Rend les clés à retirer ; les listes sont filtrées dans `next`.
function dropStale(props: Record<string, ParamSchema>, next: Record<string, unknown>, name: string,
  platforms: string[] | null): Set<string> {
  const gone = new Set<string>()
  const keep = (v: unknown) => typeof v !== 'string' || WHOLE_VAR_RE.test(v) || !platforms || ofPlatforms(v, platforms)
  for (const [k, s] of Object.entries(props)) {
    if ((s['x-filter'] ?? s.items?.['x-filter']) !== name) continue
    const v = next[k]
    if (Array.isArray(v)) next[k] = v.filter(keep)
    else if (!keep(v)) gone.add(k)
  }
  const value = next[name]
  const kinds = typeof value === 'string' ? props[name]?.['x-kinds']?.[value] : undefined
  const kind = next[KINDS_PARAM]
  if (Array.isArray(kinds) && typeof kind === 'string' && !isVariable(kind) && !kinds.includes(kind)) gone.add(KINDS_PARAM)
  return gone
}

/** Paramètres après la saisie de `value` dans `name` (`undefined` retire la valeur), chaque clé gardée à sa place : ce
 *  que la nouvelle valeur d'un pilote ne permet plus est retiré (`dropStale`), puis chaque champ qui redevient visible
 *  sans valeur reprend son défaut, jusqu'aux champs que ce défaut fait apparaître à leur tour. */
export function changeParam(schema: ParamSchema, params: Record<string, unknown>, name: string,
  value: unknown): Record<string, unknown> {
  const props = schema.properties ?? {}
  let next: Record<string, unknown> = { ...params, [name]: value }
  const gone = typeof value === 'string' && !isVariable(value) ? dropStale(props, next, name, [value])
    : Array.isArray(value) ? dropStale(props, next, name, filterPlatforms(props, name, next)) : new Set<string>()
  if (value === undefined) gone.add(name)
  next = Object.fromEntries(Object.entries(next).filter(([k]) => !gone.has(k)))
  const hidden = new Set(Object.keys(props).filter(k => !shown(k, props, params, new Set())))
  for (let changed = true; changed;) {
    changed = false
    for (const [k, s] of Object.entries(props)) {
      if (!hidden.has(k) || !shown(k, props, next, new Set())) continue
      hidden.delete(k)
      if (s.default !== undefined && isEmpty(next[k])) {
        next[k] = s.default
        changed = true
      }
    }
  }
  return next
}

/** Bloc neuf d'une brique, avec les valeurs par défaut de son schéma. */
export function newBlock(brick: Brick): Block {
  const params = Object.fromEntries(Object.entries(brick.params.properties ?? {})
    .filter(([, s]) => s.default !== undefined).map(([k, s]) => [k, s.default]))
  return { key: brick.key, version: brick.version, params }
}

/** Définition envoyée : pour chaque bloc, seulement les paramètres de son schéma qui sont visibles. */
export function definitionToSend(def: Definition, catalog: Catalog): Definition {
  const block = (b: Block): Block => {
    const brick = catalog.bricks.find(x => x.key === b.key)
    const out: Block = { key: b.key, version: b.version, params: brick ? paramsToSend(brick.params, b.params ?? {}) : b.params ?? {} }
    for (const s of SLOTS) {
      const children = b[s]
      if (Array.isArray(children)) out[s] = children.map(block)
    }
    return out
  }
  const node = (n: ConditionNode): ConditionNode => {
    if (isBlock(n)) return block(n)
    if ('all' in n) return { all: n.all.map(node) }
    if ('any' in n) return { any: n.any.map(node) }
    return { not: node(n.not) }
  }
  return { trigger: def.trigger ? block(def.trigger) : null, conditions: def.conditions.map(node), steps: def.steps.map(block) }
}

export const jsonText = (v: unknown): string => (v === undefined ? '' : JSON.stringify(v, null, 2))
export function parseJson(text: string): { value: unknown } | { error: 'json' } {
  if (!text.trim()) return { value: undefined }
  try { return { value: JSON.parse(text) } } catch { return { error: 'json' } }
}

export const DURATION_UNITS: readonly { seconds: number; label: string }[] = [
  { seconds: 60, label: 'minutes' }, { seconds: 3600, label: 'heures' }, { seconds: 86400, label: 'jours' },
]
/** Durée en secondes → nombre et unité la plus grande qui la divise. */
export function splitDuration(seconds: number): { n: number; unit: number } {
  const unit = [...DURATION_UNITS].reverse().find(u => seconds > 0 && seconds % u.seconds === 0)?.seconds ?? 60
  return { n: seconds / unit, unit }
}

const ERROR_TEXT: Record<FieldErrorCode, string> = {
  required: 'Champ obligatoire.',
  to_fill: 'À compléter avant d’activer.',
  type: 'Valeur invalide.',
  enum: 'Choix non proposé.',
  minimum: 'Au moins {min}.',
  maximum: 'Au plus {max}.',
  max_length: '{max} caractères au plus.',
  json: 'JSON invalide.',
  unknown_variable: 'Variable inconnue : {name}.',
  variable_type: 'La variable {name} ne convient pas à ce champ.',
  hook_var_name: 'Chaque nom : une lettre minuscule d’abord, puis lettres minuscules, chiffres ou _, 40 caractères au plus.',
  hook_var_duplicate: 'Variable déjà déclarée : {name}.',
  hook_vars_max: '{max} variables au plus en tout.',
}
export const fieldErrorText = (e: FieldError, t: Translate): string => t(ERROR_TEXT[e.code], e.params)

export const CHAIN_FORM_TEXTS: readonly string[] = [
  ...Object.values(ERROR_TEXT), ...DURATION_UNITS.map(u => u.label), ...Object.values(SLOT_LABEL), ...Object.values(VAR_TYPE_LABEL),
]
