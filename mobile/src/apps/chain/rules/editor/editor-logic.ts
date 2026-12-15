// Éditeur d'une automatisation dans l'app, saisies propres au téléphone : titres du choix d'une brique, paramètre `?id=`,
// choix, listes et dates tapés. Brouillon, blocs, contrôle et place d'une erreur 422 de l'API :
// ../../../core/chain-editor.ts, communs avec le site.
import type { BrickKind } from '../../../../core/apps/chain/rules/chain.ts'
import { isVariable, type Field } from '../../../../core/apps/chain/rules/chain-form.ts'
import { numberInput } from '../../../../core/apps/chain/rules/chain-editor.ts'

export const PICKER_TITLE: Record<BrickKind, string> = {
  trigger: 'Choisir un déclencheur', condition: 'Choisir une condition', action: 'Choisir une action',
}
/** Textes de l'éditeur passés à `t` par variable (introuvables par `npm run i18n:check`). */
export const EDITOR_TEXTS: readonly string[] = Object.values(PICKER_TITLE)

/** `?id=` : entier positif, sinon null. */
export function ruleIdParam(value: string | string[] | undefined): number | null {
  const s = Array.isArray(value) ? value[0] : value
  return s && /^\d+$/.test(s) && Number(s) > 0 ? Number(s) : null
}

export function toggleChoice(current: unknown, value: string | number, multiple: boolean): unknown {
  if (!multiple) return current === value ? undefined : value
  const list = Array.isArray(current) ? current : []
  return list.includes(value) ? list.filter(x => x !== value) : [...list, value]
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
