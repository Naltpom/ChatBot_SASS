// FICHIER COPIÉ depuis shared/cm-core/apps/chain/rules/chain-editor.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Éditeur d'une automatisation, règles communes au site et à l'app : brouillon, blocs ajoutés, déplacés et retirés par
// leur chemin dans la définition, briques proposées, contrôle des champs et place d'une erreur 422 de l'API.
// Champs, validation, chemins des blocs et variables offertes : chain-form.ts.
import { isBlock, missingBricks, type Block, type Brick, type BrickKind, type Catalog, type ConditionNode, type Definition, type Rule } from './chain.ts'
import {
  CONTROL_SLOTS, blockPaths, blockVariables, changeParam, isVariable, newBlock, validateParams, type Field, type FieldError,
  type Path,
} from './chain-form.ts'

export interface Draft { title: string; definition: Definition }

export const pathKey = (path: Path): string => path.join('.')

export const emptyDefinition = (): Definition => ({ trigger: null, conditions: [], steps: [] })

const normalized = (def: Partial<Definition> | null | undefined): Definition => ({
  trigger: def?.trigger ?? null, conditions: def?.conditions ?? [], steps: def?.steps ?? [],
})

export const blankDraft = (): Draft => ({ title: '', definition: emptyDefinition() })
export const ruleDraft = (rule: Rule): Draft => ({ title: rule.title, definition: normalized(rule.definition) })

/** Brouillon pré-rempli par un modèle du catalogue ; ses champs `x-fill` restent à compléter. null : clé inconnue. */
export function templateDraft(catalog: Catalog, key: string | null): Draft | null {
  const tpl = key ? catalog.templates.find(x => x.key === key) : undefined
  return tpl ? { title: tpl.title, definition: normalized(JSON.parse(JSON.stringify(tpl.definition)) as Definition) } : null
}

export const sameDraft = (a: Draft, b: Draft): boolean => JSON.stringify(a) === JSON.stringify(b)

export const brickOf = (catalog: Catalog, key: string): Brick | undefined => catalog.bricks.find(b => b.key === key)

/** Briques d'un type que la personne peut ajouter à cette place, par nom : celles de son catalogue, qui n'a jamais une
 *  brique coupée. */
export const pickable = (catalog: Catalog, kind: BrickKind): Brick[] =>
  catalog.bricks.filter(b => b.kind === kind).sort((a, b) => a.label.localeCompare(b.label))

/** Bloc neuf d'une brique, avec les sous-listes vides d'un bloc de contrôle. */
export function blockFor(brick: Brick): Block {
  const block = newBlock(brick)
  for (const s of CONTROL_SLOTS[brick.key] ?? []) block[s] = []
  return block
}

export function getAt(root: unknown, path: Path): unknown {
  return path.reduce<unknown>((node, k) => (node == null ? undefined : (node as Record<string | number, unknown>)[k]), root)
}

export function setAt<T>(root: T, path: Path, value: unknown): T {
  if (!path.length) return value as T
  const [k, ...rest] = path
  const copy = (Array.isArray(root) ? [...root] : { ...(root as object) }) as Record<string | number, unknown>
  copy[k] = setAt(copy[k], rest, value)
  return copy as T
}

/** Paramètres du bloc à `path` remplacés ; sans effet s'il n'y a pas de bloc. */
export function setParams<T>(root: T, path: Path, params: Record<string, unknown>): T {
  return isBlock(getAt(root, path)) ? setAt(root, [...path, 'params'], params) : root
}

/** Saisie de `value` dans le paramètre `name` du bloc à `path` (`undefined` la retire) : le bloc reçoit tous les
 *  paramètres rendus par `changeParam` (défauts des champs redevenus visibles, choix devenus impossibles retirés). */
export function setParamAt<T>(root: T, catalog: Catalog, path: Path, name: string, value: unknown): T {
  const block = getAt(root, path)
  if (!isBlock(block)) return root
  const brick = brickOf(catalog, block.key)
  const params = block.params ?? {}
  return setAt(root, [...path, 'params'], brick ? changeParam(brick.params, params, name, value) : { ...params, [name]: value })
}

/** Ajoute `value` à la fin de la liste `listPath` (créée si absente : sous-étapes d'un bloc de contrôle). */
export function appendAt<T>(root: T, listPath: Path, value: unknown): T {
  const list = getAt(root, listPath)
  return setAt(root, listPath, [...(Array.isArray(list) ? list : []), value])
}

/** Retire le bloc ou le nœud à `path` ; sous un « non », retire le « non » entier ; le déclencheur repasse à null. */
export function removeAt<T>(root: T, path: Path): T {
  const k = path.at(-1)
  const parentPath = path.slice(0, -1)
  if (k === 'not') return removeAt(root, parentPath)
  const parent = getAt(root, parentPath)
  if (Array.isArray(parent) && typeof k === 'number') return setAt(root, parentPath, parent.filter((_, i) => i !== k))
  return setAt(root, path, null)
}

/** Déplace le nœud d'un cran dans sa liste ; sans effet au bord. */
export function moveAt<T>(root: T, path: Path, delta: number): T {
  const i = path.at(-1)
  const parentPath = path.slice(0, -1)
  const list = getAt(root, parentPath)
  if (!Array.isArray(list) || typeof i !== 'number' || i + delta < 0 || i + delta >= list.length) return root
  const next = [...list]
  ;[next[i], next[i + delta]] = [next[i + delta], next[i]]
  return setAt(root, parentPath, next)
}

/** « toutes » ↔ « au moins une » pour le groupe à `path`. */
export function switchGroup<T>(root: T, path: Path): T {
  const node = getAt(root, path) as ConditionNode
  if ('all' in node) return setAt(root, path, { any: node.all })
  if ('any' in node) return setAt(root, path, { all: node.any })
  return root
}

/** Ajoute ou retire le « non » autour du nœud à `path`. */
export function toggleNot<T>(root: T, path: Path): T {
  const node = getAt(root, path) as ConditionNode
  return setAt(root, path, !isBlock(node) && 'not' in node ? node.not : { not: node })
}

export interface DraftCheck {
  title: boolean
  /** Déclencheur ou action manquants pour une automatisation active. */
  trigger: boolean
  steps: boolean
  missing: string[]
  /** Erreurs des champs de chaque bloc, par `pathKey`. */
  fields: Record<string, FieldError[]>
}

/** Contrôle avant l'envoi, comme l'API le fera ; `activating` : l'automatisation est active, tout doit être complété. */
export function checkDraft(draft: Draft, catalog: Catalog, activating: boolean): DraftCheck {
  const def = draft.definition
  const fields: Record<string, FieldError[]> = {}
  for (const { path, block } of blockPaths(def)) {
    const brick = brickOf(catalog, block.key)
    if (!brick) continue
    const errors = validateParams(brick.params, block.params ?? {},
      { choices: catalog.choices, vars: blockVariables(def, catalog, path), activating, key: block.key })
    if (errors.length) fields[pathKey(path)] = errors
  }
  return {
    title: !draft.title.trim(),
    trigger: activating && !def.trigger,
    steps: activating && !def.steps.length,
    missing: missingBricks(def, catalog),
    fields,
  }
}

export const draftOk = (c: DraftCheck): boolean =>
  !c.title && !c.trigger && !c.steps && !c.missing.length && !Object.keys(c.fields).length

/** Adresse au format des erreurs de l'API : étapes de tête comptées à partir de 1 (`steps.1.then.0`). */
export const apiPath = (path: Path): string =>
  path.map((k, i) => (i === 1 && path[0] === 'steps' ? Number(k) + 1 : k)).join('.')

/** Chemin d'une erreur 422 (`steps.1.then.0.params.text`) → clé du bloc dans l'éditeur (`pathKey`) et nom du
 *  paramètre. */
export function locateApiError(path: unknown): { block: string; field: string | null } | null {
  if (typeof path !== 'string' || !path) return null
  const parts = path.split('.')
  const i = parts.indexOf('params')
  const block = i < 0 ? parts : parts.slice(0, i)
  if (block[0] === 'steps' && /^\d+$/.test(block[1] ?? '')) block[1] = String(Number(block[1]) - 1)
  return { block: block.join('.'), field: i < 0 ? null : parts[i + 1] ?? null }
}

/** Valeur d'un champ après le choix d'une variable : ajoutée au texte ou à la liste de textes, sinon valeur entière. */
export function withVariable(field: Field, current: unknown, name: string): unknown {
  const v = `{{${name}}}`
  if (field.kind === 'text' && typeof current === 'string') return current + v
  if (field.kind === 'list' && field.itemKind === 'text' && Array.isArray(current)) return [...current, v]
  return v
}

/** Saisie d'un nombre : vide → rien, variable ou texte non numérique gardés tels quels (la validation les signale). */
export function numberInput(text: string): unknown {
  const s = text.trim()
  if (!s) return undefined
  const n = Number(s.replace(',', '.'))
  return isVariable(s) || !Number.isFinite(n) ? s : n
}
