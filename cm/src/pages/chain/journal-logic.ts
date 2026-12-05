// Page d'une automatisation (/chain/:id) : ligne de chaque exécution, détail de ses étapes et versions enregistrées.
// Libellés des statuts et des raisons : ../../core/chain.ts, communs avec l'app.
import {
  parseReason, reasonLabel, ruleSummary, runStatusLabel,
  type CardTone, type Catalog, type Rule, type RuleVersion, type Run, type RunStatus, type Step,
} from '../../core/chain.ts'
import type { Translate } from '../../core/planning-actions.ts'

/** Date et heure lisibles, fournies par la page (format du navigateur). */
export type FormatDate = (iso: string) => string

const TEXT = {
  statusReason: '{status} : {reason}',
  reasonDetail: '{reason} ({detail})',
  resume: 'reprise prévue {at}',
  ruleVersion: 'version {v}',
  brickVersion: 'v{v}',
  attempts: '{n} tentatives',
  parent: 'lancée par l’exécution n° {id}',
}

const TONE: Record<RunStatus, CardTone> = {
  running: 'muted', waiting: 'muted', succeeded: 'ok', failed: 'danger', skipped: 'muted', cancelled: 'muted',
}
const toneOf = (status: string): CardTone => (TONE as Record<string, CardTone | undefined>)[status] ?? 'muted'
export const TONE_COLOR: Record<CardTone, string> = { ok: 'var(--ok)', muted: 'var(--muted)', danger: 'var(--danger)' }

export const brickName = (key: string, catalog: Catalog): string => catalog.bricks.find(b => b.key === key)?.label ?? key

/** Raison lisible ; le détail d'une raison de brique (brick_missing:<clé>) donne le nom de la brique. */
export function reasonText(reason: string, catalog: Catalog, t: Translate): string {
  const { detail } = parseReason(reason)
  const label = reasonLabel(reason, t)
  return detail ? t(TEXT.reasonDetail, { reason: label, detail: brickName(detail, catalog) }) : label
}

/** « ignorée : déjà présente », « en échec : délai », « en attente : plafond atteint », « réussie ». */
export function statusText(status: string, reason: string | null, catalog: Catalog, t: Translate): string {
  if (!reason || status === 'succeeded') return runStatusLabel(status, null, t)
  return t(TEXT.statusReason, { status: runStatusLabel(status, null, t), reason: reasonText(reason, catalog, t) })
}

export interface RunView {
  id: number
  status: string
  tone: CardTone
  at: string
  trigger: string
  /** Version de l'automatisation qui a tourné. */
  version: string
  resume: string | null
  parent: string | null
  error: string | null
}

export function runView(run: Run, catalog: Catalog, t: Translate, fmt: FormatDate): RunView {
  return {
    id: run.id,
    status: statusText(run.status, run.reason_code, catalog, t),
    tone: toneOf(run.status),
    at: fmt(run.started_at),
    trigger: brickName(run.trigger_key, catalog),
    version: t(TEXT.ruleVersion, { v: run.rule_version }),
    resume: run.status === 'waiting' && run.resume_at ? t(TEXT.resume, { at: fmt(run.resume_at) }) : null,
    parent: run.parent_run_id ? t(TEXT.parent, { id: run.parent_run_id }) : null,
    error: run.error || null,
  }
}

/** Entrée ou sortie d'une étape, lisible ; rien pour une valeur vide. */
export function dataText(v: unknown): string | null {
  if (v === null || v === undefined || v === '') return null
  if (typeof v === 'string') return v
  if (typeof v === 'object' && Object.keys(v as object).length === 0) return null
  return JSON.stringify(v, null, 2)
}

export interface StepView {
  idx: number
  brick: string
  /** Version de la brique qui a tourné. */
  version: string
  status: string
  tone: CardTone
  attempts: string | null
  at: string | null
  input: string | null
  output: string | null
}

export function stepView(step: Step, catalog: Catalog, t: Translate, fmt: FormatDate): StepView {
  const at = step.finished_at ?? step.started_at
  return {
    idx: step.idx,
    brick: brickName(step.brick_key, catalog),
    version: t(TEXT.brickVersion, { v: step.brick_version }),
    status: statusText(step.status, step.reason_code, catalog, t),
    tone: toneOf(step.status),
    attempts: step.attempts > 1 ? t(TEXT.attempts, { n: step.attempts }) : null,
    at: at ? fmt(at) : null,
    input: dataText(step.input),
    output: dataText(step.output),
  }
}

export const sortSteps = (steps: readonly Step[]): Step[] => [...steps].sort((a, b) => a.idx - b.idx)

/** Page suivante ajoutée à la liste, sans doublon ; `before` de la page d'après : id de la dernière reçue. */
export function appendRuns(runs: readonly Run[], page: readonly Run[]): Run[] {
  const seen = new Set(runs.map(r => r.id))
  return [...runs, ...page.filter(r => !seen.has(r.id))]
}
export const nextBefore = (runs: readonly Run[]): number | undefined => runs[runs.length - 1]?.id

export interface VersionView { version: number; label: string; at: string; current: boolean; summary: string }

/** Versions enregistrées, la plus récente en tête. */
export function versionViews(versions: readonly RuleVersion[], rule: Rule, catalog: Catalog, t: Translate,
  fmt: FormatDate): VersionView[] {
  return [...versions].sort((a, b) => b.version - a.version).map(v => ({
    version: v.version,
    label: t(TEXT.ruleVersion, { v: v.version }),
    at: fmt(v.at),
    current: v.version === rule.version,
    summary: ruleSummary(v.definition, catalog, t),
  }))
}

export const ruleEditHref = (id: number) => `/chain/${id}/edit`

/** Identifiant de l'adresse, ou null s'il n'en est pas un. */
export function ruleIdOf(param: string | undefined): number | null {
  const id = Number(param)
  return /^\d+$/.test(param ?? '') && id > 0 ? id : null
}

export const JOURNAL_LOGIC_TEXTS: readonly string[] = Object.values(TEXT)
