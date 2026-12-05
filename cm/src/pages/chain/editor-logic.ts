// Éditeur d'une automatisation (/chain/new, /chain/:id/edit) : brouillon, blocs ajoutés, déplacés et retirés à tout
// niveau, modèles, erreurs par champ et place d'une erreur de l'API. Champs, validation, chemins des blocs, variables
// offertes et définition envoyée : ../../core/chain-form.ts, communs avec l'app.
import {
  isBlock, type Block, type Brick, type BrickKind, type Catalog, type Choice, type ConditionNode, type Definition, type Rule,
} from '../../core/chain.ts'
import {
  blockPaths, blockVariables, changeParam, fieldErrorText, newBlock, validateParams, type Field, type Path,
} from '../../core/chain-form.ts'
import type { Translate } from '../../core/planning-actions.ts'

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
  const key = path.at(-1)
  if (key === undefined) return def
  parent[key] = value
  return next
}

export const setBlock = (def: Definition, path: Path, block: Block | null): Definition => replaceAt(def, path, block)

export function setParams(def: Definition, path: Path, params: Record<string, unknown>): Definition {
  const block = nodeAt(def, path)
  return isBlock(block) ? replaceAt(def, path, { ...block, params }) : def
}

/** Saisie de `value` dans le paramètre `name` du bloc `path` (`undefined` la retire), selon le schéma de sa brique : un
 *  pilote changé retire ce qu'il ne permet plus et remet les défauts des champs qu'il fait réapparaître. */
export function setParam(def: Definition, catalog: Catalog, path: Path, name: string, value: unknown): Definition {
  const block = nodeAt(def, path)
  if (!isBlock(block)) return def
  const schema = brickOf(catalog, block.key)?.params ?? {}
  return setParams(def, path, changeParam(schema, block.params ?? {}, name, value))
}

/** Ajoute `node` à la fin de la liste `listPath` (créée si absente : sous-étapes d'un bloc de contrôle). */
export function addNode(def: Definition, listPath: Path, node: ConditionNode): Definition {
  const next = clone(def)
  const parent = at(next, listPath.slice(0, -1)) as Container
  const key = listPath.at(-1)
  if (key === undefined) return def
  const list = parent[key]
  parent[key] = Array.isArray(list) ? [...list, node] : [node]
  return next
}

/** Retire le nœud ; le déclencheur repasse à vide ; retirer ce qu'un « non » contient retire le « non ». */
export function removeNode(def: Definition, path: Path): Definition {
  if (path.length === 1 && path[0] === 'trigger') return { ...clone(def), trigger: null }
  if (path.at(-1) === 'not') return removeNode(def, path.slice(0, -1))
  const next = clone(def)
  const list = at(next, path.slice(0, -1))
  if (Array.isArray(list)) list.splice(Number(path.at(-1)), 1)
  return next
}

/** Déplace le nœud d'un cran dans sa liste ; sans effet au bord. */
export function moveNode(def: Definition, path: Path, delta: -1 | 1): Definition {
  const i = Number(path.at(-1))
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

/** Briques d'un type pour le choix d'un bloc, par nom. */
export const pickerBricks = (catalog: Catalog, kind: BrickKind): Brick[] =>
  catalog.bricks.filter(b => b.kind === kind).sort((a, b) => a.label.localeCompare(b.label))

/** Bloc neuf d'une brique du catalogue ; null pour une brique absente. */
export function blockFor(catalog: Catalog, key: string): Block | null {
  const brick = catalog.bricks.find(b => b.key === key)
  return brick ? newBlock(brick) : null
}

export const brickOf = (catalog: Catalog, key: string): Brick | undefined => catalog.bricks.find(b => b.key === key)

/** Adresse au format des erreurs de l'API : étapes de tête comptées à partir de 1 (`steps.1.then.0`). */
export const apiPath = (path: Path): string =>
  path.map((k, i) => (i === 1 && path[0] === 'steps' ? Number(k) + 1 : k)).join('.')
export const fieldKey = (path: Path, name: string): string => `${apiPath(path)}.params.${name}`

/** Erreurs de saisie par champ (`fieldKey`), contrôlées comme l'API le fera ; `activating` : l'automatisation est
 *  active, un champ à compléter est donc refusé. */
export function fieldErrors(def: Definition, catalog: Catalog, t: Translate, activating: boolean): Record<string, string> {
  const out: Record<string, string> = {}
  for (const { path, block } of blockPaths(def)) {
    const brick = brickOf(catalog, block.key)
    if (!brick) continue
    const errors = validateParams(brick.params, block.params ?? {}, {
      choices: catalog.choices, vars: blockVariables(def, catalog, path), activating, key: block.key,
    })
    for (const e of errors) out[fieldKey(path, e.name)] = fieldErrorText(e, t)
  }
  return out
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
  /** `structural` : bloc retiré, déplacé ou regroupé ; `gen` change et les blocs se redessinent avec leurs saisies. */
  change: (def: Definition, structural?: boolean) => void
  gen: number
  errors: Record<string, string>
  server: ServerError | null
}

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
