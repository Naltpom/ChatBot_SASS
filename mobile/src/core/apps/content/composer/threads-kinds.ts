// FICHIER COPIÉ depuis shared/cm-core/apps/content/composer/threads-kinds.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Natures texte de Threads (sondage, texte long, fil) : limites, problèmes de saisie et options envoyées, mêmes règles
// que l'API (api/src/services/platforms/threads.py), pour bloquer l'envoi avant son refus.
import { threadsLength, type PostKind } from '../../../socle/platforms.ts'

export const THREADS_POLL_CHOICES_MIN = 2
export const THREADS_POLL_CHOICES_MAX = 4
export const THREADS_POLL_CHOICE_MAX = 25
export const THREADS_LONG_TEXT_MAX = 10_000
export const THREADS_THREAD_MAX = 10
export const THREADS_TEXT_MAX = 500
export const THREADS_LINKS_MAX = 5

export type ThreadsTextKind = Extract<PostKind, 'poll' | 'long_text' | 'thread'>
export const THREADS_TEXT_KINDS: readonly ThreadsTextKind[] = ['poll', 'long_text', 'thread']

export interface ThreadsKindLimits {
  text: number
  pollChoicesMin: number
  pollChoicesMax: number
  pollChoice: number
  longText: number
  thread: number
  links: number
}

export function threadsKindLimits(config: {
  threads_text_max?: number
  threads_poll_choices_max?: number
  threads_long_text_max?: number
  threads_thread_max?: number
} | null | undefined): ThreadsKindLimits {
  return {
    text: config?.threads_text_max ?? THREADS_TEXT_MAX,
    pollChoicesMin: THREADS_POLL_CHOICES_MIN,
    pollChoicesMax: config?.threads_poll_choices_max ?? THREADS_POLL_CHOICES_MAX,
    pollChoice: THREADS_POLL_CHOICE_MAX,
    longText: config?.threads_long_text_max ?? THREADS_LONG_TEXT_MAX,
    thread: config?.threads_thread_max ?? THREADS_THREAD_MAX,
    links: THREADS_LINKS_MAX,
  }
}

/** Longueur d'un choix de sondage comptée par Threads : ses octets UTF-8 (é et à comptent 2, ’ compte 3, un emoji 4 ou
 *  plus), alors que le texte d'un post se compte en caractères (threadsLength). */
export function threadsPollChoiceLength(choice: string): number {
  return new TextEncoder().encode(choice).length
}

/** Saisie d'une nature texte : `text` est la question, le texte affiché ou le premier post selon la nature. */
export interface ThreadsKindInput {
  text: string
  choices: readonly string[]
  longText: string
  suites: readonly string[]
  link?: string
  altText?: string
}

export const THREADS_KIND_PROBLEM_TEXT = {
  question_empty: 'Écrivez la question du sondage.',
  question_too_long: 'Question trop longue ({max} caractères au plus, un emoji compte pour plusieurs).',
  poll_choice_count: 'Un sondage compte de {min} à {max} choix.',
  poll_choice_empty: 'Le choix {n} est vide.',
  poll_choice_too_long: 'Le choix {n} est trop long ({max} octets au plus : é, à comptent 2, ’ 3, un emoji 4 ou plus).',
  text_empty: 'Écrivez le texte affiché au-dessus du texte long.',
  text_too_long: 'Texte affiché trop long ({max} caractères au plus, un emoji compte pour plusieurs).',
  long_text_empty: 'Écrivez le texte long.',
  long_text_too_long: 'Texte long trop long ({max} caractères au plus, un emoji compte pour plusieurs).',
  text_long_text_links: '{max} liens au plus dans le texte et le texte long, comptés ensemble.',
  first_post_empty: 'Écrivez le premier post du fil.',
  first_post_too_long: 'Premier post trop long ({max} caractères au plus, un emoji compte pour plusieurs).',
  thread_count: 'Un fil compte de 1 à {max} suites.',
  thread_reply_empty: 'La suite {n} est vide.',
  thread_reply_too_long: 'La suite {n} est trop longue ({max} caractères au plus, un emoji compte pour plusieurs).',
  thread_reply_links: 'La suite {n} contient plus de {max} liens.',
  text_links: '{max} liens au plus dans le texte.',
  link_refused: 'Pas de lien joint sur un sondage, un texte long ou un fil.',
  alt_text_refused: 'Pas de texte alternatif sur un sondage, un texte long ou un fil.',
} as const

/** Compteur sous un choix de sondage, compté en octets comme Threads ({n} et {max} déjà formatés). */
export const THREADS_POLL_CHOICE_COUNTER = '{n} / {max} octets.'

/** Tous les textes (clés françaises) de ce module : chaque projet vérifie qu'ils ont leur anglais. */
export const THREADS_KIND_TEXTS: readonly string[] = [...Object.values(THREADS_KIND_PROBLEM_TEXT), THREADS_POLL_CHOICE_COUNTER]

export type ThreadsKindProblemCode = keyof typeof THREADS_KIND_PROBLEM_TEXT
/** `index` : position (à partir de 0) du choix ou de la suite en cause. */
export interface ThreadsKindProblem { code: ThreadsKindProblemCode; index?: number }

export function isThreadsTextKind(kind: string): kind is ThreadsTextKind {
  return (THREADS_TEXT_KINDS as readonly string[]).includes(kind)
}

const TEXT_TOO_LONG: Record<ThreadsTextKind, ThreadsKindProblemCode> =
  { poll: 'question_too_long', long_text: 'text_too_long', thread: 'first_post_too_long' }
const TEXT_EMPTY: Record<ThreadsTextKind, ThreadsKindProblemCode> =
  { poll: 'question_empty', long_text: 'text_empty', thread: 'first_post_empty' }

// Blancs de str.isspace en Python, que l'API emploie pour strip() et \s : ceux de JS diffèrent (U+FEFF, U+001C-U+001F, U+0085).
const PY_SPACE = '\\t\\n\\v\\f\\r\\x1c-\\x20\\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000'
const PY_EDGES = new RegExp(`^[${PY_SPACE}]+|[${PY_SPACE}]+$`, 'g')
const PY_SPACES = new RegExp(`[${PY_SPACE}]+`, 'g')
const PY_LINK = new RegExp(`https?://[^${PY_SPACE}]+`, 'g')

/** `str.strip()` de Python. */
function pyStrip(s: string): string {
  return s.replaceAll(PY_EDGES, '')
}

function links(text: string): string[] {
  return text.match(PY_LINK) ?? []
}

/** Problèmes dans l'ordre des contrôles de l'API ; liste vide pour une saisie acceptée ou une autre nature. */
export function threadsKindProblems(kind: PostKind, input: ThreadsKindInput, limits: ThreadsKindLimits): ThreadsKindProblem[] {
  if (!isThreadsTextKind(kind)) return []
  const text = pyStrip(input.text)
  const out: ThreadsKindProblem[] = []
  const each = (items: readonly string[], code: ThreadsKindProblemCode, bad: (s: string) => boolean) =>
    items.forEach((s, index) => { if (bad(s)) out.push({ code, index }) })
  if (threadsLength(input.text) > limits.text) out.push({ code: TEXT_TOO_LONG[kind] })
  const suites = input.suites.map(pyStrip)
  if (kind === 'thread') each(suites, 'thread_reply_links', s => new Set(links(s)).size > limits.links)
  const longText = pyStrip(input.longText)
  const link = pyStrip(input.link ?? '')
  // L'API compte ensemble les liens du texte, du texte long et le lien joint : la limite de Meta paraît commune.
  const linkCount = new Set([...links(input.text), ...(kind === 'long_text' ? links(longText) : []), ...(link ? [link] : [])]).size
  if (linkCount > limits.links) out.push({ code: kind === 'long_text' ? 'text_long_text_links' : 'text_links' })
  if (kind === 'poll') {
    const choices = input.choices.map(pyStrip)
    if (choices.length < limits.pollChoicesMin || choices.length > limits.pollChoicesMax) out.push({ code: 'poll_choice_count' })
    each(choices, 'poll_choice_empty', c => !c)
    each(choices, 'poll_choice_too_long', c => threadsPollChoiceLength(c) > limits.pollChoice)
  } else if (kind === 'long_text') {
    if (!longText) out.push({ code: 'long_text_empty' })
    else if (threadsLength(longText) > limits.longText) out.push({ code: 'long_text_too_long' })
  } else {
    if (suites.length < 1 || suites.length > limits.thread) out.push({ code: 'thread_count' })
    each(suites, 'thread_reply_empty', s => !s)
    each(suites, 'thread_reply_too_long', s => threadsLength(s) > limits.text)
  }
  if (!text) out.push({ code: TEXT_EMPTY[kind] })
  if (link) out.push({ code: 'link_refused' })
  if (pyStrip(input.altText ?? '')) out.push({ code: 'alt_text_refused' })
  return out
}

/** Valeurs des {max}, {min} et {n} du texte d'un problème. */
export function threadsKindProblemParams(problem: ThreadsKindProblem, limits: ThreadsKindLimits): Record<string, number> {
  const n: Record<string, number> = problem.index === undefined ? {} : { n: problem.index + 1 }
  switch (problem.code) {
    case 'question_too_long': case 'text_too_long': case 'first_post_too_long': case 'thread_reply_too_long':
      return { ...n, max: limits.text }
    case 'poll_choice_count': return { min: limits.pollChoicesMin, max: limits.pollChoicesMax }
    case 'poll_choice_too_long': return { ...n, max: limits.pollChoice }
    case 'long_text_too_long': return { max: limits.longText }
    case 'thread_count': return { max: limits.thread }
    case 'text_links': case 'text_long_text_links': case 'thread_reply_links': return { ...n, max: limits.links }
    default: return n
  }
}

export type ThreadsKindOptions = { poll_choices: string[] } | { long_text: string } | { thread: string[] } | Record<string, never>

/** Options Threads propres à la nature, jamais celles d'une autre : l'API refuse par exemple des choix hors sondage. */
export function threadsKindOptions(kind: PostKind, input: ThreadsKindInput): ThreadsKindOptions {
  if (kind === 'poll') return { poll_choices: input.choices.map(pyStrip) }
  if (kind === 'long_text') return { long_text: pyStrip(input.longText) }
  if (kind === 'thread') return { thread: input.suites.map(pyStrip) }
  return {}
}

export interface ThreadsKindDetails {
  choices?: string[]
  longText?: { excerpt: string | null; length: number; max: number }
  suites?: number
}

// Extrait simple : les hashtags de fin font partie du texte long, contrairement à la légende d'un post.
function longTextExcerpt(s: string, max = 140): string | null {
  const clean = pyStrip(s.replaceAll(PY_SPACES, ' '))
  if (!clean) return null
  return clean.length > max ? `${pyStrip(clean.slice(0, max - 1))}…` : clean
}

/** Ce que la fiche d'une cible montre de sa nature, d'après les options présentes. */
export function threadsKindDetails(
  options: Record<string, unknown> | null | undefined, limits: ThreadsKindLimits = threadsKindLimits(null),
): ThreadsKindDetails {
  const o = options ?? {}
  const out: ThreadsKindDetails = {}
  if (Array.isArray(o.poll_choices)) out.choices = o.poll_choices.filter((c): c is string => typeof c === 'string')
  if (typeof o.long_text === 'string') {
    out.longText = { excerpt: longTextExcerpt(o.long_text), length: threadsLength(o.long_text), max: limits.longText }
  }
  if (Array.isArray(o.thread)) out.suites = o.thread.length
  return out
}
