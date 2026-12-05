// Éditeur d'une automatisation : brouillon (titre et définition), blocs adressés par leur chemin dans la définition,
// briques proposées, contrôle avant l'envoi et place d'une erreur 422 de l'API (docs/CM_CHAIN.md).
import { isBlock, missingBricks, type Block, type Brick, type BrickKind, type Catalog, type ConditionNode, type Definition, type Rule } from '../../../core/chain.ts'
import { newBlock, paramsToSend, ruleVariables, validateParams, type Field, type FieldError, type Variable } from '../../../core/chain-form.ts'

export type Path = (string | number)[]
export type Slot = 'then' | 'else' | 'steps'
export interface Draft { title: string; definition: Definition }

export const SLOTS: readonly Slot[] = ['then', 'else', 'steps']
// Le catalogue ne dit pas quelles sous-listes porte un bloc de contrôle : celles des blocs de contrôle de Chain, plus
// celles déjà présentes dans le bloc (modèle, automatisation enregistrée).
const CONTROL_SLOTS: Record<string, Slot[]> = { 'chain.flow.if': ['then', 'else'], 'chain.flow.for_each': ['steps'] }

export const SLOT_LABEL: Record<Slot, string> = { then: 'Si oui', else: 'Sinon', steps: 'Pour chaque élément' }
export const PICKER_TITLE: Record<BrickKind, string> = {
  trigger: 'Choisir un déclencheur', condition: 'Choisir une condition', action: 'Choisir une action',
}
/** Textes de l'éditeur passés à `t` par variable (introuvables par `npm run i18n:check`). */
export const EDITOR_TEXTS: readonly string[] = [...Object.values(SLOT_LABEL), ...Object.values(PICKER_TITLE)]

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

/** Briques que la personne peut ajouter à cette place : jamais une brique coupée. */
export const pickable = (catalog: Catalog, kind: BrickKind): Brick[] =>
  catalog.bricks.filter(b => b.kind === kind && !b.cut)

export const slotsOf = (block: Block): Slot[] =>
  SLOTS.filter(s => CONTROL_SLOTS[block.key]?.includes(s) || Array.isArray(block[s]))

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

export function appendAt<T>(root: T, listPath: Path, value: unknown): T {
  const list = getAt(root, listPath)
  return setAt(root, listPath, [...(Array.isArray(list) ? list : []), value])
}

/** Retire le bloc ou le nœud à `path` ; sous un « non », retire le « non » entier ; le déclencheur repasse à null. */
export function removeAt<T>(root: T, path: Path): T {
  const k = path[path.length - 1]
  const parentPath = path.slice(0, -1)
  if (k === 'not') return removeAt(root, parentPath)
  const parent = getAt(root, parentPath)
  if (Array.isArray(parent) && typeof k === 'number') return setAt(root, parentPath, parent.filter((_, i) => i !== k))
  return setAt(root, path, null)
}

export function moveAt<T>(root: T, path: Path, delta: number): T {
  const i = path[path.length - 1]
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

/** Chaque bloc de la définition avec son chemin : déclencheur, conditions, étapes et sous-étapes. */
export function blockEntries(def: Definition): { path: Path; block: Block }[] {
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

/** Variables offertes au bloc à `path` : rien au déclencheur, ses sorties aux conditions, et à une étape (sous-étapes
 *  comprises) celles du déclencheur et des étapes qui la précèdent. */
export function varsAt(def: Definition, catalog: Catalog, path: Path): Variable[] {
  if (path[0] === 'conditions') return ruleVariables(def, catalog, 0)
  if (path[0] === 'steps' && typeof path[1] === 'number') return ruleVariables(def, catalog, path[1])
  return []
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
  for (const { path, block } of blockEntries(def)) {
    const brick = catalog.bricks.find(b => b.key === block.key)
    if (!brick) continue
    const errors = validateParams(brick.params, block.params ?? {},
      { choices: catalog.choices, vars: varsAt(def, catalog, path), activating })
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

/** Définition envoyée : pour chaque bloc, seulement les paramètres de son schéma qui sont visibles. */
export function definitionToSend(def: Definition, catalog: Catalog): Definition {
  const block = (b: Block): Block => {
    const brick = catalog.bricks.find(x => x.key === b.key)
    const out: Block = { key: b.key, version: b.version, params: brick ? paramsToSend(brick.params, b.params ?? {}) : b.params ?? {} }
    for (const s of SLOTS) if (Array.isArray(b[s])) out[s] = b[s]!.map(block)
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

const WHOLE_VAR = /^\{\{\s*[\w.]+\s*\}\}$/
export const isVariable = (v: unknown): v is string => typeof v === 'string' && WHOLE_VAR.test(v)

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
