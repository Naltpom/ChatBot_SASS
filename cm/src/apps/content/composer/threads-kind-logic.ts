// Saisie du sondage, du texte long et du fil Threads (Nouvelle publication, modification au planning) : état, bornes,
// messages bloquants, options envoyées et récapitulatif. Les textes sont des clés françaises traduites par `tr`
// (le dictionnaire du site n'est pas chargeable hors de Vite).
import {
  isThreadsTextKind, threadsKindDetails, threadsKindOptions, threadsKindProblemParams, threadsKindProblems,
  THREADS_KIND_PROBLEM_TEXT, type ThreadsKindInput, type ThreadsKindLimits, type ThreadsKindOptions,
} from '../../../core/apps/content/composer/threads-kinds.ts'
import type { PostKind } from '../../../core/socle/platforms.ts'

/** Ce qui s'ajoute à la légende : choix du sondage, texte long, suites du fil. */
export interface ThreadsKindValue { choices: string[]; longText: string; suites: string[] }
export type Tr = (fr: string, vars?: Record<string, string | number>) => string

export function emptyThreadsKind(limits: ThreadsKindLimits): ThreadsKindValue {
  return { choices: Array.from({ length: limits.pollChoicesMin }, () => ''), longText: '', suites: [''] }
}

export const canAddChoice = (v: ThreadsKindValue, limits: ThreadsKindLimits) => v.choices.length < limits.pollChoicesMax
export const canRemoveChoice = (v: ThreadsKindValue, limits: ThreadsKindLimits) => v.choices.length > limits.pollChoicesMin
export const canAddSuite = (v: ThreadsKindValue, limits: ThreadsKindLimits) => v.suites.length < limits.thread
export const canRemoveSuite = (v: ThreadsKindValue) => v.suites.length > 1

export function addChoice(v: ThreadsKindValue, limits: ThreadsKindLimits): ThreadsKindValue {
  return canAddChoice(v, limits) ? { ...v, choices: [...v.choices, ''] } : v
}
export function removeChoice(v: ThreadsKindValue, index: number, limits: ThreadsKindLimits): ThreadsKindValue {
  return canRemoveChoice(v, limits) ? { ...v, choices: v.choices.filter((_, i) => i !== index) } : v
}
export function setChoice(v: ThreadsKindValue, index: number, text: string): ThreadsKindValue {
  return { ...v, choices: v.choices.map((c, i) => (i === index ? text : c)) }
}
export function addSuite(v: ThreadsKindValue, limits: ThreadsKindLimits): ThreadsKindValue {
  return canAddSuite(v, limits) ? { ...v, suites: [...v.suites, ''] } : v
}
export function removeSuite(v: ThreadsKindValue, index: number): ThreadsKindValue {
  return canRemoveSuite(v) ? { ...v, suites: v.suites.filter((_, i) => i !== index) } : v
}
export function setSuite(v: ThreadsKindValue, index: number, text: string): ThreadsKindValue {
  return { ...v, suites: v.suites.map((s, i) => (i === index ? text : s)) }
}
/** Échange la suite `index` avec sa voisine (`delta` -1 : au-dessus, 1 : en dessous) ; sans effet au bord. */
export function moveSuite(v: ThreadsKindValue, index: number, delta: -1 | 1): ThreadsKindValue {
  const to = index + delta
  if (index < 0 || index >= v.suites.length || to < 0 || to >= v.suites.length) return v
  const suites = [...v.suites]
  ;[suites[index], suites[to]] = [suites[to], suites[index]]
  return { ...v, suites }
}

export function threadsKindInput(text: string, v: ThreadsKindValue): ThreadsKindInput {
  return { text, choices: v.choices, longText: v.longText, suites: v.suites }
}

/** Messages bloquants, traduits, nombres écrits par `num` ; aucun pour une autre nature. */
export function threadsKindMessages(
  kind: PostKind, text: string, v: ThreadsKindValue, limits: ThreadsKindLimits, tr: Tr, num: (n: number) => string = String,
): string[] {
  return threadsKindProblems(kind, threadsKindInput(text, v), limits).map(p => {
    const params = threadsKindProblemParams(p, limits)
    return tr(THREADS_KIND_PROBLEM_TEXT[p.code], Object.fromEntries(Object.entries(params).map(([k, n]) => [k, num(n)])))
  })
}

/** Options de nature d'une cible : sur Threads pour le sondage, le texte long ou le fil ; sur LinkedIn pour le sondage
 *  (la question est le texte commun, les choix les mêmes que sur Threads). */
export function threadsKindTargetOptions(
  platform: string, kind: PostKind, text: string, v: ThreadsKindValue,
): ThreadsKindOptions | { poll_question: string; poll_choices: string[] } {
  if (platform === 'linkedin' && kind === 'poll') return { poll_question: text.trim(), poll_choices: v.choices.map(c => c.trim()) }
  return platform === 'threads' ? threadsKindOptions(kind, threadsKindInput(text, v)) : {}
}

/** Lignes ajoutées au récapitulatif d'une cible Threads : choix et suites numérotés, extrait et longueur du texte long. */
export function threadsKindRecap(
  kind: PostKind, v: ThreadsKindValue, limits: ThreadsKindLimits, tr: Tr, num: (n: number) => string,
): [string, string][] {
  if (!isThreadsTextKind(kind)) return []
  const options: Record<string, unknown> = { ...threadsKindOptions(kind, threadsKindInput('', v)) }
  const d = threadsKindDetails(options, limits)
  if (d.choices) return d.choices.map((c, i) => [tr('Choix {n}', { n: i + 1 }), c || '—'])
  if (d.longText) {
    return [[tr('Texte long'), d.longText.excerpt ?? '—'],
      [tr('Longueur du texte long'), `${num(d.longText.length)} / ${num(d.longText.max)}`]]
  }
  return v.suites.map((s, i) => [tr('Suite {n}', { n: i + 1 }), s.trim() || '—'])
}

const strings = (x: unknown): string[] | null =>
  (Array.isArray(x) ? x.filter((s): s is string => typeof s === 'string') : null)

/** Saisie d'une cible déjà créée, relue depuis ses options ; option absente : saisie vide de la nature. */
export function threadsKindFromOptions(options: Record<string, unknown> | null | undefined, limits: ThreadsKindLimits): ThreadsKindValue {
  const o = options ?? {}
  const empty = emptyThreadsKind(limits)
  const choices = strings(o.poll_choices)
  const suites = strings(o.thread)
  return {
    choices: choices?.length ? choices : empty.choices,
    longText: typeof o.long_text === 'string' ? o.long_text : '',
    suites: suites?.length ? suites : empty.suites,
  }
}

/** Corps de PATCH /targets/{id} : heure, texte et option de la nature, celles des autres natures jamais envoyées. */
export function threadsKindPatch(
  kind: PostKind, scheduledAt: string, text: string, v: ThreadsKindValue,
): { scheduled_at: string; options: Record<string, unknown> } {
  return { scheduled_at: scheduledAt, options: { text, ...threadsKindOptions(kind, threadsKindInput(text, v)) } }
}
