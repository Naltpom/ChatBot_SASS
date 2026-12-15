// FICHIER COPIÉ depuis shared/cm-core/apps/clip/jobs/clip-home.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Clip Maker : règles de l'accueil communes au site et à l'app (sources de « Nouveau », liste des projets, résumés des
// sections repliées de la feuille de lancement). Sans interface ; textes en français, traduits par l'écran.
import { DURATIONS, LAYOUT_LABEL, MODEL_LABEL, MODEL_PRICE, STEPS, STYLE_LABEL, durationIndex } from './clip.ts'
import type { DerushChoice, JobStatus, JobSummary, Options, Tone } from './clip.ts'

/** Phrase à traduire, avec ses valeurs. */
export interface HomePhrase { text: string; vars: Record<string, string | number> }
export interface TonedPhrase extends HomePhrase { tone: Tone }

const phrase = (text: string, vars: Record<string, string | number> = {}): HomePhrase => ({ text, vars })

// --------------------------------------------------------------------------- sources de « Nouveau »

/** Tuiles de source : YouTube (recherche et lien), Twitch (chaîne connectée), Fichier (ouvre le sélecteur). */
export type NewSource = 'youtube' | 'twitch' | 'file'
/** Vue affichée sous les tuiles : le fichier ouvre le sélecteur sans changer de vue. */
export type NewSourceView = Exclude<NewSource, 'file'>
export const NEW_SOURCE_KEY = 'pc.source'
export const NEW_SOURCE_LABEL: Record<NewSource, string> = { youtube: 'YouTube', twitch: 'Twitch', file: 'Fichier' }

/** Tuiles permises : YouTube avec « recherche et liens », Twitch quand le serveur l'a configuré, le fichier toujours. */
export function newSources(o: { search: boolean; twitch: boolean }): NewSource[] {
  return [...(o.search ? ['youtube' as const] : []), ...(o.twitch ? ['twitch' as const] : []), 'file']
}

/** Vue gardée sur l'appareil si elle est encore permise, sinon la première permise ; aucune quand seul le fichier reste. */
export function newSourceView(raw: string | null | undefined, available: readonly NewSource[]): NewSourceView | null {
  const views = available.filter((s): s is NewSourceView => s !== 'file')
  return views.find(v => v === raw) ?? views[0] ?? null
}

// --------------------------------------------------------------------------- projets

/** D'où vient la vidéo d'un projet : lien YouTube, clip ou stream Twitch, fichier importé, autre lien. */
export type JobOrigin = 'youtube' | 'twitch' | 'file' | 'link'
export const JOB_ORIGIN_LABEL: Record<JobOrigin, string> = { youtube: 'YouTube', twitch: 'Twitch', file: 'Fichier', link: 'Lien' }

export function jobOrigin(j: Pick<JobSummary, 'url'>): JobOrigin {
  const url = j.url || ''
  if (!url) return 'file'
  if (/^https?:\/\/([\w-]+\.)*(youtube\.com|youtu\.be)\//i.test(url)) return 'youtube'
  if (/^https?:\/\/([\w-]+\.)*twitch\.tv\//i.test(url)) return 'twitch'
  return 'link'
}

export type JobFilter = 'all' | 'running' | 'review' | 'done' | 'error'
export const JOB_FILTERS: readonly [JobFilter, string][] = [
  ['all', 'Tous'], ['running', 'En cours'], ['review', 'À valider'], ['done', 'Terminés'], ['error', 'Erreurs'],
]

/** Filtre d'un statut : en file, en cours et repris comptent « En cours ». */
export function jobFilterOf(status: JobStatus): Exclude<JobFilter, 'all'> {
  if (status === 'review' || status === 'done' || status === 'error') return status
  return 'running'
}

export function parseJobFilter(raw: string | null | undefined): JobFilter {
  return JOB_FILTERS.find(([k]) => k === raw)?.[0] ?? 'all'
}

const fold = (s: string) => s.normalize('NFD').replaceAll(/[\u0300-\u036f]/g, '').toLowerCase()

/** Recherche dans le titre, la chaîne et le lien, sans tenir compte des accents ni des majuscules. */
export function jobMatches(j: Pick<JobSummary, 'title' | 'channel' | 'url'>, query: string): boolean {
  const q = fold(query.trim())
  if (!q) return true
  return [j.title, j.channel, j.url].some(v => !!v && fold(v).includes(q))
}

export function filterJobs<T extends Pick<JobSummary, 'status' | 'title' | 'channel' | 'url'>>(jobs: readonly T[], filter: JobFilter, query: string): T[] {
  return jobs.filter(j => (filter === 'all' || jobFilterOf(j.status) === filter) && jobMatches(j, query))
}

/** Nombre de projets par filtre, pour la recherche en cours. */
export function jobFilterCounts(jobs: readonly Pick<JobSummary, 'status' | 'title' | 'channel' | 'url'>[], query: string): Record<JobFilter, number> {
  const out: Record<JobFilter, number> = { all: 0, running: 0, review: 0, done: 0, error: 0 }
  for (const j of jobs) {
    if (!jobMatches(j, query)) continue
    out.all++
    out[jobFilterOf(j.status)]++
  }
  return out
}

/** Gestes directs d'un projet de la liste : relancer et supprimer un projet en erreur (mêmes appels que sa page),
 *  relancer un projet interrompu, ouvrir la revue d'un projet à valider. */
export type JobAction = 'retry' | 'delete' | 'review'
export const JOB_ACTION_LABEL: Record<JobAction, string> = { retry: 'Relancer', delete: 'Supprimer', review: 'Valider les moments' }

export function jobActions(j: Pick<JobSummary, 'status'>): JobAction[] {
  if (j.status === 'error') return ['retry', 'delete']
  if (j.status === 'interrupted') return ['retry']
  if (j.status === 'review') return ['review']
  return []
}

/** Barre d'avancement : seulement pendant le travail, pas pour un projet qui attend son tour. */
export const jobShowsProgress = (j: Pick<JobSummary, 'status'>): boolean => j.status === 'running'

/** Ligne de détail d'un projet : la raison d'une erreur telle que reçue, l'étape en cours, les moments à valider. */
export function jobDetail(j: Pick<JobSummary, 'status' | 'step' | 'message' | 'clips' | 'done'>): TonedPhrase | null {
  if (j.status === 'error') return { text: j.message || 'Arrêté sur une erreur.', vars: {}, tone: 'danger' }
  if (j.status === 'queued') return { text: 'En file d’attente', vars: {}, tone: 'muted' }
  if (j.status === 'running' || j.status === 'interrupted') {
    const i = STEPS.findIndex(([k]) => k === j.step)
    if (i < 0) return null
    return { text: 'Étape {n} sur {total} · {step}', vars: { n: i + 1, total: STEPS.length, step: STEPS[i][1] }, tone: 'muted' }
  }
  if (j.status === 'review') {
    if (!j.clips) return null
    return { text: j.clips > 1 ? '{n} moments proposés' : '1 moment proposé', vars: { n: j.clips }, tone: 'info' }
  }
  if (!j.clips) return null
  return { text: j.clips > 1 ? '{done}/{n} clips' : '{done}/1 clip', vars: { n: j.clips, done: j.done }, tone: 'muted' }
}

export type AgoUnit = 'minute' | 'hour' | 'day' | 'week' | 'month' | 'year'

/** Écart entre une date passée et maintenant, dans l'unité la plus parlante, pour `Intl.RelativeTimeFormat`. */
export function agoUnit(atMs: number, nowMs: number): { value: number; unit: AgoUnit } {
  const min = Math.max(0, Math.floor((nowMs - atMs) / 60000))
  if (min < 60) return { value: min, unit: 'minute' }
  const h = Math.floor(min / 60)
  if (h < 24) return { value: h, unit: 'hour' }
  const d = Math.floor(h / 24)
  if (d < 7) return { value: d, unit: 'day' }
  if (d < 35) return { value: Math.floor(d / 7), unit: 'week' }
  if (d < 365) return { value: Math.floor(d / 30), unit: 'month' }
  return { value: Math.floor(d / 365), unit: 'year' }
}

// --------------------------------------------------------------------------- feuille de lancement

export const DERUSH_SUMMARY: Record<DerushChoice, string> = {
  none: 'Sans dérush', light: 'Dérush léger', normal: 'Dérush normal', nervous: 'Dérush nerveux',
}

/** Résumé de « Réglages des clips » replié : choix de l'IA, ou nombre, durée, sous-titres et cadrage choisis. */
export function clipSettingsSummary(o: Pick<Options, 'clips' | 'min_sec' | 'max_sec' | 'style' | 'layout' | 'derush'>, byAi: boolean): HomePhrase[] {
  const derush = phrase(DERUSH_SUMMARY[o.derush || 'none'])
  if (byAi) return [phrase('Choisis par l’IA'), derush]
  const di = durationIndex(o.min_sec, o.max_sec)
  return [
    o.clips ? phrase('{n} clips', { n: o.clips }) : phrase('Nombre auto'),
    di < 0 ? phrase('{min}–{max} s', { min: o.min_sec, max: o.max_sec }) : phrase(DURATIONS[di][0]),
    phrase(STYLE_LABEL[o.style]), phrase(LAYOUT_LABEL[o.layout]), derush,
  ]
}

/** Résumé de « Programmer automatiquement » replié. */
export function autoScheduleSummary(o: { hasKey: boolean; on: boolean; accounts: number; perDay: number; from: string; to: string }): HomePhrase[] {
  if (!o.hasKey) return [phrase('Clé Anthropic nécessaire')]
  if (!o.on) return [phrase('Désactivé : clips à programmer à la main')]
  const accounts = o.accounts === 0 ? phrase('Aucun compte choisi') : o.accounts === 1 ? phrase('1 compte') : phrase('{n} comptes', { n: o.accounts })
  return [accounts, phrase(o.perDay > 1 ? '{n} clips par jour, {from} – {to}' : '1 clip par jour, {from} – {to}', { n: o.perDay, from: o.from, to: o.to })]
}

/** Résumé de « Avancé » replié : modèle de la sélection (admin avec clé), fichier de la vidéo (lien seulement). */
export function advancedSummary(o: { model?: string | null; file?: string | null; canFile: boolean }): HomePhrase[] {
  return [
    ...(o.model ? [phrase('Modèle {model}', { model: MODEL_LABEL[o.model] || o.model })] : []),
    ...(o.canFile ? [o.file ? phrase('Fichier : {name}', { name: o.file }) : phrase('Téléchargée par le serveur')] : []),
  ]
}

/** Modèle dans une liste, court pour tenir sur un téléphone : « Opus 5.5 · 4 $ / 20 $ » (prix par million de jetons). */
export const modelShort = (m: string): string => `${MODEL_LABEL[m] || m}${MODEL_PRICE[m] ? ` · ${MODEL_PRICE[m][0]} $ / ${MODEL_PRICE[m][1]} $` : ''}`
