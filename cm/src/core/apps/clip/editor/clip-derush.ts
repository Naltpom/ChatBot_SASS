// FICHIER COPIÉ depuis shared/cm-core/apps/clip/editor/clip-derush.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Clip Maker : dérush d'un clip (silences, hésitations, faux départs, hors sujet), commun au site et à l'app. Table des
// rythmes identique à `RHYTHMS` de api/src/cm/apps/clip/cuts.py, réglages bornés comme le serveur, coupes appliquées, durée
// finale, saut des coupes pendant la lecture, corps de POST /jobs/{id}/derush. Libellés en français comme dans clip.ts.
import type { Clip, Cut, CutKind, Derush, DerushChoice, DerushResult, DerushRhythm, Tone } from '../jobs/clip.ts'

export type DerushValues = Required<Omit<Derush, 'rhythm'>>
export type TableRhythm = Exclude<DerushChoice, 'none'>

export const RHYTHMS: Readonly<Record<TableRhythm, Readonly<DerushValues>>> = {
  light: { silence_min: 1.0, breath: 0.30, fillers: true, false_starts: false, off_topic: false, keep_reactions: true },
  normal: { silence_min: 0.6, breath: 0.20, fillers: true, false_starts: true, off_topic: false, keep_reactions: true },
  nervous: { silence_min: 0.35, breath: 0.10, fillers: true, false_starts: true, off_topic: true, keep_reactions: false },
}
export const RHYTHM_NAMES: readonly DerushRhythm[] = ['none', 'light', 'normal', 'nervous', 'custom']
export const SETTING_KEYS = ['silence_min', 'breath', 'fillers', 'false_starts', 'off_topic', 'keep_reactions'] as const
export const SILENCE_RANGE: readonly [number, number] = [0.3, 2]
export const BREATH_RANGE: readonly [number, number] = [0, 0.5]
export const CUT_KINDS: readonly CutKind[] = ['silence', 'filler', 'false_start', 'off_topic']
/** Durée minimale du clip après les coupes (s) ; le serveur refuse en dessous. */
export const MIN_FINAL = 3
/** Coupe plus courte : ignorée, comme au serveur. */
const MIN_CUT = 0.02
/** Pendant la lecture, une coupe dont il reste moins que ça n'est plus sautée : le saut retomberait dans la coupe. */
const SKIP_EPS = 0.02

const clamp = (v: number, [lo, hi]: readonly [number, number]) => Math.round(Math.min(Math.max(v, lo), hi) * 1000) / 1000
const tableNames = Object.keys(RHYTHMS) as TableRhythm[]

/** Nom de la ligne de la table qui a exactement ces valeurs, sinon « custom ». */
export function rhythmOf(v: DerushValues): TableRhythm | 'custom' {
  return tableNames.find(n => SETTING_KEYS.every(k => RHYTHMS[n][k] === v[k])) ?? 'custom'
}

/** Réglages bornés comme au serveur : les valeurs données priment sur celles du rythme, le rythme est recalculé. */
export function normalizeDerush(raw: Partial<Derush> | null | undefined): Derush {
  const rhythm = raw?.rhythm
  if (!raw || !rhythm || rhythm === 'none' || !RHYTHM_NAMES.includes(rhythm)) return { rhythm: 'none' }
  const out: DerushValues = { ...(rhythm === 'custom' ? RHYTHMS.normal : RHYTHMS[rhythm]) }
  if (typeof raw.silence_min === 'number') out.silence_min = clamp(raw.silence_min, SILENCE_RANGE)
  if (typeof raw.breath === 'number') out.breath = clamp(raw.breath, BREATH_RANGE)
  for (const k of ['fillers', 'false_starts', 'off_topic', 'keep_reactions'] as const) {
    if (raw[k] != null) out[k] = !!raw[k]
  }
  return { rhythm: rhythmOf(out), ...out }
}

export const derushPreset = (choice: DerushChoice): Derush => normalizeDerush({ rhythm: choice })

/** Les six réglages d'un dérush ; sans dérush, ceux du rythme Normal (affichés grisés). */
export const derushValues = (d: Derush | null | undefined): DerushValues => {
  const n = normalizeDerush(d)
  return n.rhythm === 'none' ? { ...RHYTHMS.normal } : Object.fromEntries(SETTING_KEYS.map(k => [k, n[k]])) as DerushValues
}

/** Réglage changé à la main : « Personnalisé » sauf si les valeurs retombent sur une ligne de la table. */
export const changeSetting = (d: Derush | null | undefined, patch: Partial<DerushValues>): Derush =>
  normalizeDerush({ ...derushValues(d), ...patch, rhythm: 'custom' })

export const isDerushOn = (c: Pick<Clip, 'derush'>): boolean => !!c.derush && c.derush.rhythm !== 'none'

/** Coupes dans les bornes, triées ; hors des bornes ou trop courtes : ignorées. */
export function cleanCuts(cuts: readonly Cut[] | null | undefined, start: number, end: number): Cut[] {
  return (cuts || []).flatMap(c => {
    const a = Math.max(c.start, start), b = Math.min(c.end, end)
    return b - a < MIN_CUT ? [] : [{ ...c, start: a, end: b }]
  }).sort((x, y) => x.start - y.start || x.end - y.end)
}

export function unionSpans(spans: readonly [number, number][]): [number, number][] {
  const out: [number, number][] = []
  for (const [a, b] of [...spans].sort((x, y) => x[0] - y[0] || x[1] - y[1])) {
    const last = out.at(-1)
    if (last && a <= last[1]) last[1] = Math.max(last[1], b)
    else out.push([a, b])
  }
  return out
}

/** Plages coupées (réunion des coupes actives dans les bornes), vide sans dérush. */
export function activeSpans(c: Pick<Clip, 'start' | 'end' | 'derush' | 'cuts'>): [number, number][] {
  if (!isDerushOn(c)) return []
  return unionSpans(cleanCuts(c.cuts, c.start, c.end).filter(x => x.active).map(x => [x.start, x.end]))
}

/** Durée du clip final : bornes moins la réunion des coupes actives. */
export function finalDuration(c: Pick<Clip, 'start' | 'end' | 'derush' | 'cuts'>): number {
  if (!(c.end > c.start)) return 0
  return c.end - c.start - activeSpans(c).reduce((sum, [a, b]) => sum + b - a, 0)
}

/** Instant où reprendre la lecture si `t` tombe dans une plage coupée, sinon null. */
export function skipTarget(t: number, spans: readonly [number, number][]): number | null {
  const hit = spans.find(([a, b]) => t >= a && t < b - SKIP_EPS)
  return hit ? hit[1] : null
}

export interface CutRow { cut: Cut; index: number }
/** Coupes par sorte pour la liste du studio, avec la durée coupée par les actives ; les propositions hors sujet (inactives)
 *  sont à part (`offTopicProposals`). */
export function cutGroups(cuts: readonly Cut[] | null | undefined): { kind: CutKind; label: string; rows: CutRow[]; seconds: number }[] {
  const rows = (cuts || []).map((cut, index) => ({ cut, index })).filter(r => !isProposal(r.cut))
  return CUT_KINDS.map(kind => {
    const mine = rows.filter(r => r.cut.kind === kind)
    return { kind, label: CUT_KIND_LABEL[kind], rows: mine, seconds: mine.reduce((s, r) => s + (r.cut.active ? r.cut.end - r.cut.start : 0), 0) }
  }).filter(g => g.rows.length > 0)
}

const isProposal = (c: Cut) => c.kind === 'off_topic' && !c.active
export const offTopicProposals = (cuts: readonly Cut[] | null | undefined): CutRow[] =>
  (cuts || []).map((cut, index) => ({ cut, index })).filter(r => isProposal(r.cut))

export const setCutActive = (cuts: readonly Cut[], index: number, active: boolean): Cut[] =>
  cuts.map((c, i) => i === index ? { ...c, active } : c)
/** Proposition refusée : retirée de la liste (un nouveau calcul la repropose, toujours inactive). */
export const dropCut = (cuts: readonly Cut[], index: number): Cut[] => cuts.filter((_, i) => i !== index)

/** Corps de POST /jobs/{id}/derush : bornes, réglages, coupes actuelles (choix de la personne), sujet du clip. */
export const derushBody = (c: Pick<Clip, 'start' | 'end' | 'title' | 'hook' | 'derush' | 'cuts'>, derush: Derush) => ({
  start: c.start, end: c.end, derush, cuts: c.cuts || [], title: c.title || undefined, hook: c.hook || undefined,
})

/** Le dérush du clip le ferait passer sous la durée minimale. */
export const tooShortAfterCuts = (c: Pick<Clip, 'start' | 'end' | 'derush' | 'cuts'>): boolean =>
  isDerushOn(c) && finalDuration(c) < MIN_FINAL - 1e-6

/** 45 → « 45,0 s ». */
export const fmtSec = (s: number): string => `${s.toFixed(1).replace('.', ',')} s`

export const RHYTHM_LABEL: Record<DerushRhythm, string> = {
  none: 'Aucun', light: 'Léger', normal: 'Normal', nervous: 'Nerveux', custom: 'Personnalisé',
}
/** Choix du lancement et des réglages par défaut. */
export const DERUSH_CHOICES: [DerushChoice, string][] = (['none', 'light', 'normal', 'nervous'] as const).map(k => [k, RHYTHM_LABEL[k]])
export const DERUSH_HINT: Record<DerushChoice, string> = {
  none: 'Clips sans coupe.',
  light: 'Silences d’au moins 1 s et hésitations coupés.',
  normal: 'Silences dès 0,6 s, hésitations, faux départs et répétitions coupés.',
  nervous: 'Silences dès 0,35 s (rires compris), hésitations, faux départs ; hors sujet proposé dans le studio.',
}
export const SETTING_LABEL: Record<keyof DerushValues, string> = {
  silence_min: 'Couper les silences à partir de', breath: 'Respiration gardée à la place', fillers: 'Couper les euh, hum, bah',
  false_starts: 'Couper les faux départs et répétitions (IA)', off_topic: 'Proposer ce qui sort du sujet (IA, à valider)',
  keep_reactions: 'Garder les rires et réactions',
}
export const CUT_KIND_LABEL: Record<CutKind, string> = {
  silence: 'Silences', filler: 'Hésitations', false_start: 'Faux départs et répétitions', off_topic: 'Hors sujet',
}
/** Origine des faux départs et du hors sujet ; sans clé ou en échec, le serveur envoie son propre message (`notice`). */
export const AI_NOTE: Record<DerushResult['ai'], { text: string; tone: Tone } | null> = {
  off: null, local: null, error: null,
  claude: { text: 'Faux départs et hors sujet repérés par Claude.', tone: 'info' },
  cache: { text: 'Analyse de l’IA réutilisée : aucun nouvel appel.', tone: 'muted' },
}
export const TOO_SHORT = 'Après les coupes, le clip durerait moins de 3 secondes : désactivez des coupes ou élargissez le moment.'
