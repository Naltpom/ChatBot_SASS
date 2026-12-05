// Éditeur d'une automatisation (/chain/new, /chain/:id/edit) : brouillon, blocs ajoutés, déplacés et retirés à tout
// niveau, modèles, erreurs par champ, variables offertes et définition envoyée. Champs et validation d'un bloc :
// ../../core/chain-form.ts, communs avec l'app.
import {
  isBlock, type Block, type Brick, type BrickKind, type Catalog, type Choice, type ConditionNode, type Definition, type Rule,
} from '../../core/chain.ts'
import {
  fieldErrorText, newBlock, paramsToSend, ruleVariables, validateParams, type Field, type Variable,
} from '../../core/chain-form.ts'
import type { Translate } from '../../core/planning-actions.ts'

/** Adresse d'un nœud dans la définition : ['steps', 0, 'then', 1], ['conditions', 2, 'all', 0], ['trigger']. */
export type Path = (string | number)[]
export type Slot = 'then' | 'else' | 'steps'
const SLOTS: readonly Slot[] = ['then', 'else', 'steps']

/** Sous-étapes des blocs de contrôle de Chain (docs/CM_CHAIN.md) ; un autre bloc ne montre que celles qu'il porte. */
const CONTROL_SLOTS: Record<string, Slot[]> = { 'chain.flow.if': ['then', 'else'], 'chain.flow.for_each': ['steps'] }
export const SLOT_LABEL: Record<Slot, string> = { then: 'Si oui', else: 'Sinon', steps: 'Pour chaque élément' }

export interface Draft { title: string; definition: Definition }

const clone = <T>(x: T): T => JSON.parse(JSON.stringify(x)) as T
const normalize = (def: Partial<Definition> | null | undefined): Definition =>
  clone({ trigger: def?.trigger ?? null, conditions: def?.conditions ?? [], steps: def?.steps ?? [] })

export const blankDraft = (): Draft => ({ title: '', definition: normalize(null) })
export const ruleDraft = (rule: Rule): Draft => ({ title: rule.title, definition: normalize(rule.definition) })

/** Brouillon pré-rempli d'un modèle (`?modele=`) ; ses champs `x-fill` restent à compléter. */
export function templateDraft(catalog: Catalog, key: string | null): Draft | null {
  const tpl = key ? catalog.templates.find(x => x.key === key) : undefined
  return tpl ? { title: tpl.title, definition: normalize(tpl.definition) } : null
}

export const sameDraft = (a: Draft, b: Draft): boolean => JSON.stringify(a) === JSON.stringify(b)

type Container = Record<string | number, unknown>
const at = (root: unknown, path: Path): unknown =>
  path.reduce<unknown>((n, k) => (typeof n === 'object' && n !== null ? (n as Container)[k] : undefined), root)

export const nodeAt = (def: Definition, path: Path): unknown => at(def, path)

function replaceAt(def: Definition, path: Path, value: unknown): Definition {
  const next = clone(def)
  const parent = at(next, path.slice(0, -1)) as Container
  parent[path[path.length - 1]] = value
  return next
}

export const setBlock = (def: Definition, path: Path, block: Block | null): Definition => replaceAt(def, path, block)

export function setParams(def: Definition, path: Path, params: Record<string, unknown>): Definition {
  const block = nodeAt(def, path)
  return isBlock(block) ? replaceAt(def, path, { ...block, params }) : def
}

/** Ajoute `node` à la fin de la liste `listPath` (créée si absente : sous-étapes d'un bloc de contrôle). */
export function addNode(def: Definition, listPath: Path, node: ConditionNode): Definition {
  const next = clone(def)
  const parent = at(next, listPath.slice(0, -1)) as Container
  const key = listPath[listPath.length - 1]
  const list = parent[key]
  parent[key] = Array.isArray(list) ? [...list, node] : [node]
  return next
}

/** Retire le nœud ; le déclencheur repasse à vide ; retirer ce qu'un « non » contient retire le « non ». */
export function removeNode(def: Definition, path: Path): Definition {
  if (path.length === 1 && path[0] === 'trigger') return { ...clone(def), trigger: null }
  if (path[path.length - 1] === 'not') return removeNode(def, path.slice(0, -1))
  const next = clone(def)
  const list = at(next, path.slice(0, -1))
  if (Array.isArray(list)) list.splice(Number(path[path.length - 1]), 1)
  return next
}

/** Déplace le nœud d'un cran dans sa liste ; sans effet au bord. */
export function moveNode(def: Definition, path: Path, delta: -1 | 1): Definition {
  const i = Number(path[path.length - 1])
  const list = at(def, path.slice(0, -1))
  if (!Array.isArray(list) || i + delta < 0 || i + delta >= list.length) return def
  const next = clone(def)
  const items = at(next, path.slice(0, -1)) as unknown[]
  ;[items[i], items[i + delta]] = [items[i + delta], items[i]]
  return next
}

/** « non (…) » posé ou ôté autour d'une condition. */
export function toggleNot(def: Definition, path: Path): Definition {
  const node = nodeAt(def, path) as ConditionNode
  return replaceAt(def, path, 'not' in node ? node.not : { not: node })
}

/** Groupe « toutes » ↔ « l'une ». */
export function toggleGroup(def: Definition, path: Path): Definition {
  const node = nodeAt(def, path) as ConditionNode
  if ('all' in node) return replaceAt(def, path, { any: node.all })
  if ('any' in node) return replaceAt(def, path, { all: node.any })
  return def
}

/** Briques d'un type pour le choix d'un bloc : ouvertes, puis coupées (affichées, jamais ajoutables). */
export function pickerBricks(catalog: Catalog, kind: BrickKind): { open: Brick[]; cut: Brick[] } {
  const ofKind = catalog.bricks.filter(b => b.kind === kind).sort((a, b) => a.label.localeCompare(b.label))
  return { open: ofKind.filter(b => !b.cut), cut: ofKind.filter(b => b.cut) }
}

/** Bloc neuf d'une brique ouverte ; null pour une brique coupée ou absente. */
export function blockFor(catalog: Catalog, key: string): Block | null {
  const brick = catalog.bricks.find(b => b.key === key)
  return brick && !brick.cut ? newBlock(brick) : null
}

export const brickOf = (catalog: Catalog, key: string): Brick | undefined => catalog.bricks.find(b => b.key === key)

export function slotsOf(block: Block): Slot[] {
  const declared = CONTROL_SLOTS[block.key] ?? []
  return SLOTS.filter(s => declared.includes(s) || Array.isArray(block[s]))
}

/** Variables offertes au bloc : celles du déclencheur pour les conditions, plus celles des étapes précédentes pour
 *  une étape et ses sous-étapes. */
export function varsFor(def: Definition, catalog: Catalog, path: Path): Variable[] {
  if (path[0] === 'steps') return ruleVariables(def, catalog, Number(path[1]))
  if (path[0] === 'conditions') return ruleVariables(def, catalog, 0)
  return []
}

/** Adresse au format des erreurs de l'API : étapes de tête comptées à partir de 1 (`steps.1.then.0`). */
export const apiPath = (path: Path): string =>
  path.map((k, i) => (i === 1 && path[0] === 'steps' ? Number(k) + 1 : k)).join('.')
export const fieldKey = (path: Path, name: string): string => `${apiPath(path)}.params.${name}`

/** Chaque bloc de la définition avec son adresse. */
export function blockPaths(def: Definition): { path: Path; block: Block }[] {
  const out: { path: Path; block: Block }[] = []
  const visitBlock = (b: Block, p: Path) => {
    out.push({ path: p, block: b })
    for (const s of SLOTS) b[s]?.forEach((c, i) => visitBlock(c, [...p, s, i]))
  }
  const visitCondition = (n: ConditionNode, p: Path) => {
    if (isBlock(n)) visitBlock(n, p)
    else if ('all' in n) n.all.forEach((c, i) => visitCondition(c, [...p, 'all', i]))
    else if ('any' in n) n.any.forEach((c, i) => visitCondition(c, [...p, 'any', i]))
    else visitCondition(n.not, [...p, 'not'])
  }
  if (def.trigger) visitBlock(def.trigger, ['trigger'])
  def.conditions.forEach((c, i) => visitCondition(c, ['conditions', i]))
  def.steps.forEach((s, i) => visitBlock(s, ['steps', i]))
  return out
}

/** Erreurs de saisie par champ (`fieldKey`), contrôlées comme l'API le fera ; `activating` : l'automatisation est
 *  active, un champ à compléter est donc refusé. */
export function fieldErrors(def: Definition, catalog: Catalog, t: Translate, activating: boolean): Record<string, string> {
  const out: Record<string, string> = {}
  for (const { path, block } of blockPaths(def)) {
    const brick = brickOf(catalog, block.key)
    if (!brick) continue
    const errors = validateParams(brick.params, block.params ?? {}, {
      choices: catalog.choices, vars: varsFor(def, catalog, path), activating,
    })
    for (const e of errors) out[fieldKey(path, e.name)] = fieldErrorText(e, t)
  }
  return out
}

function sendBlock(block: Block, catalog: Catalog): Block {
  const brick = brickOf(catalog, block.key)
  const out: Block = { key: block.key, version: block.version, params: brick ? paramsToSend(brick.params, block.params ?? {}) : block.params }
  for (const s of SLOTS) if (block[s]) out[s] = block[s]!.map(c => sendBlock(c, catalog))
  return out
}

function sendCondition(n: ConditionNode, catalog: Catalog): ConditionNode {
  if (isBlock(n)) return sendBlock(n, catalog)
  if ('all' in n) return { all: n.all.map(c => sendCondition(c, catalog)) }
  if ('any' in n) return { any: n.any.map(c => sendCondition(c, catalog)) }
  return { not: sendCondition(n.not, catalog) }
}

/** Définition enregistrée : par bloc, seulement les paramètres de son schéma qui sont affichés. */
export function definitionToSend(def: Definition, catalog: Catalog): Definition {
  return {
    trigger: def.trigger ? sendBlock(def.trigger, catalog) : null,
    conditions: def.conditions.map(c => sendCondition(c, catalog)),
    steps: def.steps.map(s => sendBlock(s, catalog)),
  }
}

/** Erreur 422 de l'API : `path` désigne le titre, une section, un bloc ou un champ. */
export interface ServerError { path: string | null; message: string }
export function serverError(data: Record<string, unknown> | undefined, message: string): ServerError {
  return { path: typeof data?.path === 'string' ? data.path : null, message }
}

export const serverAt = (server: ServerError | null, key: string): string | null =>
  (server && server.path === key ? server.message : null)

/** L'erreur trouve sa place dans l'éditeur ; sinon elle s'affiche en tête. */
export function shownInline(path: string | null, def: Definition): boolean {
  if (!path) return false
  if (['title', 'trigger', 'steps'].includes(path)) return true
  return blockPaths(def).some(({ path: p }) => path === apiPath(p) || path.startsWith(`${apiPath(p)}.params.`))
}

/** Ce que partagent les sections de l'éditeur. */
export interface EditorState {
  catalog: Catalog
  def: Definition
  change: (def: Definition) => void
  errors: Record<string, string>
  server: ServerError | null
}

export const isVariable = (v: unknown): v is string => typeof v === 'string' && /^\{\{\s*[\w.]+\s*\}\}$/.test(v)

/** Valeur d'une option choisie dans une liste (le navigateur rend toujours un texte). */
export const optionValue = (options: readonly Choice[], raw: string): string | number | undefined =>
  options.find(o => String(o.value) === raw)?.value

/** Valeur d'un champ texte ou nombre saisie : vide → absente ; nombre lu pour un champ numérique, sauf variable. */
export function parseScalar(kind: Field['kind'] | Field['itemKind'], text: string): unknown {
  if (!text.trim()) return undefined
  if ((kind === 'number' || kind === 'integer') && !Number.isNaN(Number(text))) return Number(text)
  return text
}

/** Ajoute la variable : à la suite d'un texte, en plus d'une liste, à la place de la valeur ailleurs. */
export function withVariable(field: Field, current: unknown, name: string): unknown {
  const tag = `{{${name}}}`
  if (field.kind === 'text' && typeof current === 'string' && current) return `${current}${tag}`
  if (field.kind === 'list' && Array.isArray(current)) return [...current, tag]
  return tag
}

/** Date ISO → valeur d'un champ `datetime-local`, à l'heure de l'appareil. */
export function localInput(iso: unknown): string {
  if (typeof iso !== 'string' || Number.isNaN(Date.parse(iso))) return ''
  const d = new Date(iso)
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16)
}
export const fromLocalInput = (s: string): string | undefined => (s ? new Date(s).toISOString() : undefined)

const EXAMPLE_MAX = 10
/** Exemples de l'essai : 10 au plus, chacun en une ligne. */
export const trialExamples = (examples: readonly unknown[]): string[] =>
  examples.slice(0, EXAMPLE_MAX).map(x => (typeof x === 'string' ? x : JSON.stringify(x)))

export const EDITOR_LOGIC_TEXTS: readonly string[] = Object.values(SLOT_LABEL)
