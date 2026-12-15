// Textes des rubriques Nouveau, Projets et Réglages passés à t() par variable (`npm run i18n:check` ne voit que les
// appels littéraux) : phrases de core/apps/clip/jobs/clip-home.ts et core/apps/clip/jobs/clip-settings.ts, tables de parts/home-texts.ts.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync } from 'node:fs'
import type { JobStatus, JobSummary, Settings, Status } from '../../../core/apps/clip/jobs/clip.ts'
import {
  DERUSH_SUMMARY, JOB_ACTION_LABEL, JOB_FILTERS, JOB_ORIGIN_LABEL, NEW_SOURCE_LABEL, advancedSummary, autoScheduleSummary, clipSettingsSummary, jobDetail,
} from '../../../core/apps/clip/jobs/clip-home.ts'
import {
  SETTINGS_GROUPS, SETTINGS_SECTION_LABEL, WHISPER_LANGS, alertsTitle, sectionState, settingsAlerts, type SettingsFacts,
} from '../../../core/apps/clip/jobs/clip-settings.ts'
import { AGO_TEXTS, CLIP_COUNTS, MODEL_TASKS, SECTION_LEAD, agoPhrase } from './parts/home-texts.ts'

const dir = new URL('../../../lib/i18n/en/', import.meta.url)
const EN: Record<string, string> = {}
// clip.ts ne fait que réunir les clip-*.ts (imports sans extension, illisibles par Node).
for (const f of readdirSync(dir).filter(f => f.endsWith('.ts') && f !== 'clip.ts')) {
  Object.assign(EN, (await import(new URL(f, dir).href)).default as Record<string, string>)
}
// Un texte fait seulement de valeurs (« {model} ») ou de chiffres n'a rien à traduire.
const words = (s: string) => /\p{L}{2,}/u.test(s.replaceAll(/\{\w+\}/g, ''))
const missing = (texts: (string | null | undefined)[]) => [...new Set(texts.filter((s): s is string => !!s && words(s) && !(s in EN)))]

const settings = (p: Partial<Settings> = {}): Settings => ({
  clips: 0, min_sec: 20, max_sec: 60, style: 'karaoke', layout: 'auto', instructions: '', language: 'fr', whisper_model: 'small',
  whisper_models: ['base', 'small'], max_source_min: 120, montage_auto: false, review: true, sub_bottom: 0.7, sub_side: 0.15, hook_top: 0.12,
  derush: 'light', access: { admin: true, relay: true }, quota: null,
  guest_projects_day: 3, guest_active: 1, guest_minutes_day: 90, guest_minutes_video: 45, guest_claude_day: 20, guest_keep: 10,
  model: 'claude-opus-5-5', model_suggest: 'claude-haiku-5-5', model_montage: 'claude-sonnet-5-5', model_review: 'claude-sonnet-5-5', effort: 'medium',
  has_key: true, key_hint: 'sk', has_cookies: false, has_proxy: false, pc_url: '', pc_always: false, has_pc_token: false, models: [], ...p,
})
const status = (p: Partial<Status> = {}): Status => ({ tools: { ffmpeg: true }, ready: true, disk: { free_gb: 180, total_gb: 400 }, ...p })

test('rubriques Nouveau et Projets : sources, origines, filtres, gestes, détails et résumés de la feuille de lancement', () => {
  const job = (p: Partial<JobSummary>): JobSummary => ({
    id: 'j', created_at: 0, status: 'done', step: 'render', message: null, title: 't', channel: null, duration: 60, thumbnail: null,
    has_thumb: false, clips: 0, done: 0, progress: 0, ...p,
  })
  const statuses: JobStatus[] = ['queued', 'running', 'done', 'error', 'interrupted', 'review']
  const details = [...statuses.flatMap(st => [1, 3].map(n => jobDetail(job({ status: st, clips: n, done: n }))?.text)),
    jobDetail(job({ status: 'running', step: 'download' }))?.text]
  const opts = { clips: 0, min_sec: 20, max_sec: 60, style: 'karaoke' as const, layout: 'auto' as const, derush: 'none' as const }
  const summaries = [
    clipSettingsSummary(opts, true), clipSettingsSummary(opts, false), clipSettingsSummary({ ...opts, clips: 5, min_sec: 12, max_sec: 70 }, false),
    ...[[false, false, 0, 1], [true, false, 0, 1], [true, true, 0, 1], [true, true, 1, 1], [true, true, 2, 3]].map(([hasKey, on, accounts, perDay]) =>
      autoScheduleSummary({ hasKey: !!hasKey, on: !!on, accounts: Number(accounts), perDay: Number(perDay), from: '09:00', to: '21:00' })),
    advancedSummary({ model: 'claude-opus-5-5', file: null, canFile: true }), advancedSummary({ model: null, file: 'a.mp4', canFile: true }),
  ].flat().map(p => p.text)
  const labels = [...Object.values(NEW_SOURCE_LABEL), ...Object.values(JOB_ORIGIN_LABEL), ...JOB_FILTERS.map(x => x[1]),
    ...Object.values(JOB_ACTION_LABEL), ...Object.values(DERUSH_SUMMARY), ...CLIP_COUNTS.map(x => x[1]), ...AGO_TEXTS]
  assert.deepEqual(missing([...details, ...summaries, ...labels]), [])
})

test('rubrique Réglages : sommaire, états des sections, alertes, modèles et textes d’introduction', () => {
  const facts: SettingsFacts[] = [
    { s: settings(), status: status(), costs: { usd: 1, calls: 2 }, storage: { used_bytes: 1e9, max_bytes: 1e10 } },
    { s: settings({ has_key: false, has_cookies: true, has_proxy: true, pc_url: 'u', has_pc_token: true, pc_always: true, montage_auto: true, guest_projects_day: 1, sub_side: 0 }),
      status: status({ ready: false, disk: { free_gb: 1, total_gb: 400 } }), costs: { usd: 0, calls: 0 }, storage: { used_bytes: 95, max_bytes: 100 } },
    { s: settings({ has_cookies: true, clips: 5, min_sec: 12, max_sec: 70 }) }, { s: settings({ has_proxy: true }) },
  ]
  const sections = SETTINGS_GROUPS.flatMap(g => g.sections)
  const texts = [
    ...facts.flatMap(f => sections.flatMap(id => sectionState(id, f).parts.map(p => p.text))), ...facts.flatMap(f => settingsAlerts(f).map(a => a.text)),
    alertsTitle(1).text, alertsTitle(3).text, ...SETTINGS_GROUPS.map(g => g.label), ...Object.values(SETTINGS_SECTION_LABEL),
    ...WHISPER_LANGS.map(x => x[1]), ...MODEL_TASKS.flatMap(m => [m.label, m.hint]), ...Object.values(SECTION_LEAD),
  ]
  assert.deepEqual(missing(texts), [])
})

test('agoPhrase : à l’instant, minutes, hier, puis l’unité la plus parlante', () => {
  const now = Date.parse('2026-12-07T12:00:00Z')
  const min = 60000
  assert.deepEqual(agoPhrase(now - 20000, now), { text: 'à l’instant', vars: {} })
  assert.deepEqual(agoPhrase(now - 5 * min, now), { text: 'il y a {n} min', vars: { n: 5 } })
  assert.deepEqual(agoPhrase(now - 3 * 60 * min, now), { text: 'il y a {n} h', vars: { n: 3 } })
  assert.deepEqual(agoPhrase(now - 26 * 60 * min, now), { text: 'hier', vars: { n: 1 } })
  assert.deepEqual(agoPhrase(now - 3 * 24 * 60 * min, now), { text: 'il y a {n} j', vars: { n: 3 } })
  assert.deepEqual(agoPhrase(now - 400 * 24 * 60 * min, now), { text: 'il y a 1 an', vars: { n: 1 } })
  assert.deepEqual(agoPhrase(now - 800 * 24 * 60 * min, now), { text: 'il y a {n} ans', vars: { n: 2 } })
})
