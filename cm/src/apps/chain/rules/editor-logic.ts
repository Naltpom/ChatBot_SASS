// Éditeur d'une automatisation (/chain/new, /chain/:id/edit), propre au site : erreurs par champ, place d'une erreur de
// l'API et saisies du navigateur. Brouillon, blocs et contrôle : ../../../core/apps/chain/rules/chain-editor.ts, communs avec l'app.
import type { Catalog, Choice, Definition } from '../../../core/apps/chain/rules/chain.ts'
import { blockPaths, fieldErrorText, type Field, type Path } from '../../../core/apps/chain/rules/chain-form.ts'
import { apiPath, checkDraft, numberInput, pathKey } from '../../../core/apps/chain/rules/chain-editor.ts'
import type { Translate } from '../../../core/socle/planning-actions.ts'

export const fieldKey = (path: Path, name: string): string => `${apiPath(path)}.params.${name}`

/** Erreurs de saisie par champ (`fieldKey`), contrôlées comme l'API le fera ; `activating` : l'automatisation est
 *  active, un champ à compléter est donc refusé. */
export function fieldErrors(def: Definition, catalog: Catalog, t: Translate, activating: boolean): Record<string, string> {
  const { fields } = checkDraft({ title: '', definition: def }, catalog, activating)
  const out: Record<string, string> = {}
  for (const { path } of blockPaths(def)) for (const e of fields[pathKey(path)] ?? []) out[fieldKey(path, e.name)] = fieldErrorText(e, t)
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
  if (kind === 'number' || kind === 'integer') return numberInput(text)
  return text.trim() ? text : undefined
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
