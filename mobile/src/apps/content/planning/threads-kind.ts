// Sondage, texte long et fil de posts Threads dans la Nouvelle publication et la fiche : logique pure (mêmes règles
// que cm/src/apps/content/composer/threads-kind-logic.ts). La légende commune est la question, le texte affiché ou le premier post ;
// les choix, le texte long et les suites forment une seule saisie, partagée par tous les comptes Threads choisis.
import {
  THREADS_KIND_PROBLEM_TEXT, THREADS_TEXT_KINDS, isThreadsTextKind, threadsKindDetails, threadsKindLimits, threadsKindOptions, threadsKindProblemParams,
  THREADS_POLL_CHOICE_COUNTER, threadsKindProblems, threadsPollChoiceLength, type ThreadsKindLimits, type ThreadsKindOptions, type ThreadsTextKind,
} from '../../../core/apps/content/composer/threads-kinds.ts'
import type { PostKind } from '../../../lib/api'
import type { Opts, ThreadsOpts } from '../../../lib/platforms.ts'

export { THREADS_POLL_CHOICE_COUNTER, THREADS_TEXT_KINDS, isThreadsTextKind, threadsKindLimits, threadsPollChoiceLength, type ThreadsKindLimits, type ThreadsTextKind }

export interface ThreadsKindState { choices: string[]; longText: string; suites: string[] }

export const emptyThreadsKind = (limits: ThreadsKindLimits = threadsKindLimits(null)): ThreadsKindState =>
  ({ choices: Array.from({ length: limits.pollChoicesMin }, () => ''), longText: '', suites: [''] })

// ——— Modifications bornées par les limites ———

const replace = (list: readonly string[], i: number, v: string) => list.map((x, j) => (j === i ? v : x))

export const setChoice = (s: ThreadsKindState, i: number, v: string): ThreadsKindState => ({ ...s, choices: replace(s.choices, i, v) })
export const canAddChoice = (s: ThreadsKindState, l: ThreadsKindLimits) => s.choices.length < l.pollChoicesMax
export const canRemoveChoice = (s: ThreadsKindState, l: ThreadsKindLimits) => s.choices.length > l.pollChoicesMin
export const addChoice = (s: ThreadsKindState, l: ThreadsKindLimits): ThreadsKindState =>
  (canAddChoice(s, l) ? { ...s, choices: [...s.choices, ''] } : s)
export const removeChoice = (s: ThreadsKindState, i: number, l: ThreadsKindLimits): ThreadsKindState =>
  (canRemoveChoice(s, l) ? { ...s, choices: s.choices.filter((_, j) => j !== i) } : s)

export const setLongText = (s: ThreadsKindState, v: string): ThreadsKindState => ({ ...s, longText: v })

export const setSuite = (s: ThreadsKindState, i: number, v: string): ThreadsKindState => ({ ...s, suites: replace(s.suites, i, v) })
export const canAddSuite = (s: ThreadsKindState, l: ThreadsKindLimits) => s.suites.length < l.thread
export const canRemoveSuite = (s: ThreadsKindState) => s.suites.length > 1
export const addSuite = (s: ThreadsKindState, l: ThreadsKindLimits): ThreadsKindState =>
  (canAddSuite(s, l) ? { ...s, suites: [...s.suites, ''] } : s)
export const removeSuite = (s: ThreadsKindState, i: number): ThreadsKindState =>
  (canRemoveSuite(s) ? { ...s, suites: s.suites.filter((_, j) => j !== i) } : s)
/** Échange la suite `i` avec sa voisine (`delta` -1 : au-dessus, 1 : au-dessous) ; rien hors de la liste. */
export function moveSuite(s: ThreadsKindState, i: number, delta: -1 | 1): ThreadsKindState {
  const j = i + delta
  if (i < 0 || i >= s.suites.length || j < 0 || j >= s.suites.length) return s
  const suites = [...s.suites]
  ;[suites[i], suites[j]] = [suites[j], suites[i]]
  return { ...s, suites }
}

// ——— Problèmes, options, récapitulatif ———

/** Problèmes bloquants, en français avec leurs valeurs écrites par `num`. t() reconnaît le modèle traduit et y remet
 *  les valeurs déjà écrites : num les écrit donc dans la langue de l'app. */
export function threadsKindProblemTexts(kind: PostKind, text: string, s: ThreadsKindState, limits: ThreadsKindLimits,
  num: (n: number) => string = String): string[] {
  return threadsKindProblems(kind, { text, choices: s.choices, longText: s.longText, suites: s.suites }, limits).map(p => {
    const params = threadsKindProblemParams(p, limits)
    return THREADS_KIND_PROBLEM_TEXT[p.code].replaceAll(/\{(\w+)\}/g, (m, k: string) => (k in params ? num(params[k]) : m))
  })
}

/** Options de la nature pour une cible : seulement sur Threads et pour un sondage, un texte long ou un fil. */
export function threadsKindTargetOptions(
  platform: string, kind: PostKind, s: ThreadsKindState | undefined, caption = '',
): ThreadsKindOptions | { poll_question: string; poll_choices: string[] } {
  // LinkedIn : même sondage (question = légende commune, mêmes choix).
  if (platform === 'linkedin' && kind === 'poll' && s) return { poll_question: caption.trim(), poll_choices: s.choices.map(c => c.trim()) }
  if (platform !== 'threads' || !isThreadsTextKind(kind) || !s) return {}
  return threadsKindOptions(kind, { text: '', choices: s.choices, longText: s.longText, suites: s.suites })
}

/** Réglages Threads sans texte propre ni lien pour ces natures : la légende commune fait foi et l'API refuse un lien. */
export function withoutOwnText(platform: string, o: Opts, kind: PostKind): Opts {
  return platform === 'threads' && isThreadsTextKind(kind) ? { ...(o as ThreadsOpts), text: '', link: '' } : o
}

/** Libellé et exemple du champ de légende, selon la nature (clés françaises). */
export const THREADS_CAPTION: Record<ThreadsTextKind, { label: string; placeholder: string }> = {
  poll: { label: 'Question du sondage', placeholder: 'La question posée' },
  long_text: { label: 'Texte affiché', placeholder: 'Le texte affiché au-dessus du texte long' },
  thread: { label: 'Premier post', placeholder: 'Le premier post du fil' },
}
const RECAP_TEXT_LABEL: Record<ThreadsTextKind, string> = { poll: 'Question', long_text: 'Texte affiché', thread: 'Premier post' }
const KIND_NAME: Record<ThreadsTextKind, string> = { poll: 'Sondage', long_text: 'Texte long', thread: 'Fil de posts' }

const frNumber = new Intl.NumberFormat('fr-FR')

/** Lignes du récapitulatif d'un compte Threads : la nature en tête, la ligne « Texte » renommée, puis choix numérotés,
 *  extrait et longueur du texte long (écrite par `num`), ou suites numérotées. */
export function threadsKindRecap(kind: ThreadsTextKind, rows: [string, string][], s: ThreadsKindState,
  limits: ThreadsKindLimits = threadsKindLimits(null), num: (n: number) => string = frNumber.format): [string, string][] {
  const d = threadsKindDetails(threadsKindTargetOptions('threads', kind, s), limits)
  const out: [string, string][] = [['Nature', KIND_NAME[kind]], ...rows.map(([k, v]): [string, string] => [k === 'Texte' ? RECAP_TEXT_LABEL[kind] : k, v])]
  const numbered = (list: string[], sep: string) => list.map((x, i) => `${i + 1}. ${x || '—'}`).join(sep)
  if (d.choices) out.push(['Choix du sondage', numbered(d.choices, ' · ')])
  if (d.longText) {
    out.push(['Texte long', d.longText.excerpt || '—'])
    out.push(['Longueur du texte long', `${num(d.longText.length)} / ${num(d.longText.max)}`])
  }
  if (kind === 'thread') out.push(['Suites du fil', numbered(s.suites.map(x => x.trim()), '\n')])
  return out
}

// ——— Brouillon gardé sur le téléphone ———

const strings = (v: unknown): string[] | null => (Array.isArray(v) && v.every(x => typeof x === 'string') ? v : null)

/** Saisie relue du brouillon local ; valeur absente ou mal formée : saisie vide. */
export function readThreadsKindDraft(v: unknown, limits: ThreadsKindLimits = threadsKindLimits(null)): ThreadsKindState {
  const empty = emptyThreadsKind(limits)
  if (!v || typeof v !== 'object') return empty
  const o = v as Record<string, unknown>
  const choices = strings(o.choices), suites = strings(o.suites)
  return {
    choices: choices && choices.length ? choices.slice(0, Math.max(limits.pollChoicesMax, limits.pollChoicesMin)) : empty.choices,
    longText: typeof o.longText === 'string' ? o.longText : '',
    suites: suites && suites.length ? suites.slice(0, limits.thread) : empty.suites,
  }
}

/** La saisie propre à ces natures contient-elle quelque chose (brouillon à garder même sans légende) ? */
export const threadsKindHasContent = (s: ThreadsKindState | null | undefined): boolean =>
  !!s && (s.choices.some(x => x.trim()) || !!s.longText.trim() || s.suites.some(x => x.trim()))

// ——— Modification d'une cible du planning ———

/** Saisie relue des options d'une cible (choix, texte long, suites) ; absentes : saisie vide de la nature. */
export function threadsKindFromOptions(options: Record<string, unknown> | null | undefined,
  limits: ThreadsKindLimits = threadsKindLimits(null)): ThreadsKindState {
  const o = options ?? {}
  const empty = emptyThreadsKind(limits)
  const choices = strings(o.poll_choices), suites = strings(o.thread)
  return {
    choices: choices && choices.length ? [...choices] : empty.choices,
    longText: typeof o.long_text === 'string' ? o.long_text : '',
    suites: suites && suites.length ? [...suites] : empty.suites,
  }
}

/** Corps de PATCH /targets/{id} : heure (aucune pour un brouillon), texte affiché et option de la nature (revérifiés
 *  par l'API). */
export function threadsKindPatch(kind: ThreadsTextKind, when: Date | null, text: string, s: ThreadsKindState):
  { scheduled_at?: string; options: Record<string, unknown> } {
  return { ...(when ? { scheduled_at: when.toISOString() } : {}), options: { text, ...threadsKindTargetOptions('threads', kind, s) } }
}
