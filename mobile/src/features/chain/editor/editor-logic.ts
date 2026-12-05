// Éditeur d'une automatisation : brouillon (titre et définition), blocs modifiés par leur chemin dans la définition,
// briques proposées, contrôle avant l'envoi et place d'une erreur 422 de l'API (docs/CM_CHAIN.md). Chemins des blocs,
// variables offertes et définition envoyée : ../../../core/chain-form.ts, communs avec le site.
import { isBlock, missingBricks, type Block, type Brick, type BrickKind, type Catalog, type ConditionNode, type Definition, type Rule } from '../../../core/chain.ts'
import {
  CONTROL_SLOTS, blockPaths, blockVariables, changeParam, isVariable, newBlock, validateParams, type Field, type FieldError,
  type Path,
} from '../../../core/chain-form.ts'

export interface Draft { title: string; definition: Definition }

export const PICKER_TITLE: Record<BrickKind, string> = {
  trigger: 'Choisir un déclencheur', condition: 'Choisir une condition', action: 'Choisir une action',
}
/** Textes de l'éditeur passés à `t` par variable (introuvables par `npm run i18n:check`). */
export const EDITOR_TEXTS: readonly string[] = Object.values(PICKER_TITLE)

export const pathKey = (path: Path): string => path.join('.')

export const emptyDefinition = (): Definition => ({ trigger: null, conditions: [], steps: [] })

const normalized = (def: Partial<Definition> | null | undefined): Definition => ({
  trigger: def?.trigger ?? null, conditions: def?.conditions ?? [], steps: def?.steps ?? [],
})

export const ruleDraft = (rule: Rule): Draft => ({ title: rule.title, definition: normalized(rule.definition) })

/** Brouillon pré-rempli par un modèle du catalogue ; null pour une clé inconnue. */
export function templateDraft(catalog: Catalog, key: string): Draft | null {
  const tpl = catalog.templates.find(x => x.key === key)
  return tpl ? { title: tpl.title, definition: normalized(JSON.parse(JSON.stringify(tpl.definition)) as Definition) } : null
}

/** `?id=` : entier positif, sinon null. */
export function ruleIdParam(value: string | string[] | undefined): number | null {
  const s = Array.isArray(value) ? value[0] : value
  return s && /^\d+$/.test(s) && Number(s) > 0 ? Number(s) : null
}

/** Briques que la personne peut ajouter à cette place : celles de son catalogue, qui n'a jamais une brique coupée. */
export const pickable = (catalog: Catalog, kind: BrickKind): Brick[] =>
  catalog.bricks.filter(b => b.kind === kind)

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

/** Saisie de `value` dans le paramètre `name` du bloc à `path` : le bloc reçoit tous les paramètres rendus par
 *  `changeParam` (défauts des champs redevenus visibles, comptes et nature devenus impossibles retirés). */
export function setParamAt<T>(root: T, catalog: Catalog, path: Path, name: string, value: unknown): T {
  const block = getAt(root, path) as Block | null | undefined
  if (!block) return root
  const brick = catalog.bricks.find(b => b.key === block.key)
  const params = block.params ?? {}
  return setAt(root, [...path, 'params'], brick ? changeParam(brick.params, params, name, value) : { ...params, [name]: value })
}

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
  fields: Record<string, FieldError[]>
}

/** Contrôle avant l'envoi ; `activating` : l'automatisation est active, tout doit être complété. */
export function checkDraft(draft: Draft, catalog: Catalog, activating: boolean): DraftCheck {
  const def = draft.definition
  const fields: Record<string, FieldError[]> = {}
  for (const { path, block } of blockPaths(def)) {
    const brick = catalog.bricks.find(b => b.key === block.key)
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

/** Chemin d'une erreur 422 (`steps.1.then.0.params.text`, étapes du premier niveau comptées à partir de 1) → clé du
 *  bloc dans l'éditeur et nom du paramètre. */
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

export function toggleChoice(current: unknown, value: string | number, multiple: boolean): unknown {
  if (!multiple) return current === value ? undefined : value
  const list = Array.isArray(current) ? current : []
  return list.includes(value) ? list.filter(x => x !== value) : [...list, value]
}

/** Saisie d'un nombre : vide → rien, variable ou texte non numérique gardés tels quels (la validation les signale). */
export function numberInput(text: string): unknown {
  const s = text.trim()
  if (!s) return undefined
  const n = Number(s.replace(',', '.'))
  return isVariable(s) || !Number.isFinite(n) ? s : n
}

/** Liste saisie une valeur par ligne ; nombres convertis pour une liste de nombres. */
export function listInput(text: string, itemKind: Field['itemKind']): unknown {
  const items = text.split('\n').map(s => s.trim()).filter(Boolean)
  if (!items.length) return undefined
  return itemKind === 'text' ? items : items.map(numberInput)
}

export const listText = (v: unknown): string => (Array.isArray(v) ? v.map(String).join('\n') : typeof v === 'string' ? v : '')

const pad = (n: number) => String(n).padStart(2, '0')
/** Date ISO → « AAAA-MM-JJTHH:MM » à l'heure du téléphone. */
export function dateText(v: unknown): string {
  if (typeof v !== 'string') return ''
  const d = new Date(v)
  if (isVariable(v) || Number.isNaN(d.getTime())) return v
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
}

/** « AAAA-MM-JJ » ou « AAAA-MM-JJ HH:MM » à l'heure du téléphone → date ISO ; autre saisie gardée telle quelle. */
export function dateInput(text: string): unknown {
  const s = text.trim()
  if (!s) return undefined
  const m = /^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2}))?$/.exec(s)
  if (!m) return s
  const d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]), Number(m[4] ?? 0), Number(m[5] ?? 0))
  return Number.isNaN(d.getTime()) ? s : d.toISOString()
}
