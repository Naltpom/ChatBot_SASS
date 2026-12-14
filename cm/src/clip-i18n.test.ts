// Traductions des textes de Clip Maker passés à t() par variable (`npm run i18n:check` ne les voit pas) : statuts,
// étapes, thèmes, libellés des réglages, limites, phrases des rubriques Nouveau, Projets et Réglages.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { DURATIONS, LAYOUT_LABEL, STEPS, STYLE_LABEL, THEMES, licenseLabel, originLabel, type JobStatus, type JobSummary, type Settings, type Status } from './core/apps/clip/jobs/clip.ts'
import {
  AUTO_PROBLEM, NO_KEY, REGION_LABEL, SERIES_PROBLEM, STATUS_PILL, TOOL_LABEL, WHISPER_LABEL, costRows, publicationParts,
} from './core/apps/clip/jobs/clip-jobs.ts'
import { GUEST_LIMITS, costUserLabel, quotaLines, sourceTooLong, type ClipQuota } from './core/apps/clip/jobs/clip-access.ts'
import { DERUSH_CHOICES, DERUSH_HINT } from './core/apps/clip/editor/clip-derush.ts'
import {
  DERUSH_SUMMARY, JOB_ACTION_LABEL, JOB_FILTERS, JOB_ORIGIN_LABEL, NEW_SOURCE_LABEL, advancedSummary, autoScheduleSummary, clipSettingsSummary, jobDetail,
} from './core/apps/clip/jobs/clip-home.ts'
import {
  SETTINGS_GROUPS, SETTINGS_SECTION_LABEL, WHISPER_LANGS, alertsTitle, sectionState, settingsAlerts, type SettingsFacts,
} from './core/apps/clip/jobs/clip-settings.ts'
import { CLIP_COUNTS, MODEL_TASKS, TAB_LEAD, TAB_TITLE } from './clip/home-texts.ts'

// Même lecture des clés que scripts/i18n-check.mjs.
const dir = new URL('./lib/i18n/en/', import.meta.url).pathname
const entry = /^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm
const keys = new Set<string>()
for (const f of readdirSync(dir)) for (const m of readFileSync(join(dir, f), 'utf8').matchAll(entry)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))
// Un texte fait seulement de valeurs (« {model} ») ou de chiffres n'a rien à traduire.
const words = (s: string) => /\p{L}{2,}/u.test(s.replaceAll(/\{\w+\}/g, ''))
const missing = (texts: (string | null | undefined)[]) => [...new Set(texts.filter((s): s is string => !!s && words(s) && !keys.has(s)))]

const settings = (p: Partial<Settings> = {}): Settings => ({
  clips: 0, min_sec: 20, max_sec: 60, style: 'karaoke', layout: 'auto', instructions: '', language: 'fr', whisper_model: 'small',
  whisper_models: ['base', 'small'], max_source_min: 120, montage_auto: false, review: true, sub_bottom: 0.7, sub_side: 0.15, hook_top: 0.12,
  derush: 'light', access: { admin: true, relay: true }, quota: null,
  guest_projects_day: 3, guest_active: 1, guest_minutes_day: 90, guest_minutes_video: 45, guest_claude_day: 20, guest_keep: 10,
  model: 'claude-opus-5-5', model_suggest: 'claude-haiku-5-5', model_montage: 'claude-sonnet-5-5', model_review: 'claude-sonnet-5-5', effort: 'medium',
  has_key: true, key_hint: 'sk', has_cookies: false, has_proxy: false, pc_url: '', pc_always: false, has_pc_token: false, models: [], ...p,
})
const status = (p: Partial<Status> = {}): Status => ({ tools: { ffmpeg: true }, ready: true, disk: { free_gb: 180, total_gb: 400 }, ...p })

test('statuts, étapes, thèmes et libellés de core/apps/clip/jobs/clip.ts et core/apps/clip/jobs/clip-jobs.ts', () => {
  const tools = ['selection', 'idees', 'montage', 'reglages', 'relecture', 'textes', 'miniature', 'derush']
  const costs = { usd: 1, calls: 1, by_model: {}, by_tool: Object.fromEntries(tools.map(k => [k, { usd: 1, calls: 1 }])) }
  const texts = [
    ...Object.values(STATUS_PILL).map(x => x.label), ...STEPS.map(x => x[1]), ...THEMES.map(x => x.label), ...Object.values(STYLE_LABEL),
    ...Object.values(LAYOUT_LABEL), ...DURATIONS.map(x => x[0]), ...Object.values(REGION_LABEL), NO_KEY, ...Object.values(SERIES_PROBLEM),
    ...Object.values(AUTO_PROBLEM), ...Object.values(TOOL_LABEL), ...Object.values(WHISPER_LABEL),
    originLabel('https://youtu.be/a'), originLabel('https://vimeo.com/1'), licenseLabel('Creative Commons'),
    ...costRows(costs as never).map(r => r.label),
    ...publicationParts({ published: 1, scheduled: 1, failed: 1, none: 1 }).map(p => p.text),
    ...publicationParts({ published: 2, scheduled: 2, failed: 2, none: 2 }).map(p => p.text),
    ...DERUSH_CHOICES.map(x => x[1]), ...Object.values(DERUSH_HINT),
  ]
  assert.deepEqual(missing(texts), [])
})

test('limites des invités et dépenses par personne', () => {
  const q = (left: Partial<ClipQuota['left']>, limits: Partial<ClipQuota['limits']> = {}): ClipQuota => ({
    limits: { projects_day: 3, active: 1, minutes_day: 90, minutes_video: 45, claude_day: 20, keep: 10, ...limits },
    left: { projects: 2, active: 1, minutes: 60, claude: 10, ...left },
  })
  const lines = [
    q({ projects: 0 }), q({ projects: 0 }, { projects_day: 1 }), q({ minutes: 0 }), q({}), q({ projects: 1 }), q({ active: 0 }), q({ active: 0 }, { active: 2 }),
  ].flatMap(x => quotaLines(x).map(l => l.text))
  const s = { max_source_min: 120, quota: q({ minutes: 30 }) }
  const long = [sourceTooLong({ duration: 99999 }, { max_source_min: 10, quota: null }), sourceTooLong({ duration: 99999 }, s),
    sourceTooLong({ duration: 99999 }, { max_source_min: 120, quota: q({ minutes: 200 }, { minutes_video: 20 }) })].map(l => l?.text)
  const users = [costUserLabel({ user_id: null, name: null, email: null }), costUserLabel({ user_id: 3, name: null, email: null })]
    .map(l => ('text' in l ? l.text : null))
  assert.deepEqual(missing([...lines, ...long, ...users, ...GUEST_LIMITS.flatMap(l => [l.label, l.hint])]), [])
})

test('phrases des rubriques Nouveau et Projets (core/apps/clip/jobs/clip-home.ts)', () => {
  const job = (p: Partial<JobSummary>): JobSummary => ({
    id: 'j', created_at: 0, status: 'done', step: 'render', message: null, title: 't', channel: null, duration: 60, thumbnail: null,
    has_thumb: false, clips: 0, done: 0, progress: 0, ...p,
  })
  const statuses: JobStatus[] = ['queued', 'running', 'done', 'error', 'interrupted', 'review']
  const details = [...statuses.flatMap(status => [1, 3].map(n => jobDetail(job({ status, clips: n, done: n }))?.text)),
    jobDetail(job({ status: 'running', step: 'download' }))?.text]
  const opts = { clips: 0, min_sec: 20, max_sec: 60, style: 'karaoke' as const, layout: 'auto' as const, derush: 'none' as const }
  const summaries = [
    clipSettingsSummary(opts, true), clipSettingsSummary(opts, false), clipSettingsSummary({ ...opts, clips: 5, min_sec: 12, max_sec: 70 }, false),
    ...[[false, false, 0, 1], [true, false, 0, 1], [true, true, 0, 1], [true, true, 1, 1], [true, true, 2, 3]].map(([hasKey, on, accounts, perDay]) =>
      autoScheduleSummary({ hasKey: !!hasKey, on: !!on, accounts: Number(accounts), perDay: Number(perDay), from: '09:00', to: '21:00' })),
    advancedSummary({ model: 'claude-opus-5-5', file: null, canFile: true }), advancedSummary({ model: null, file: 'a.mp4', canFile: true }),
  ].flat().map(p => p.text)
  const labels = [...Object.values(NEW_SOURCE_LABEL), ...Object.values(JOB_ORIGIN_LABEL), ...JOB_FILTERS.map(x => x[1]),
    ...Object.values(JOB_ACTION_LABEL), ...Object.values(DERUSH_SUMMARY), ...Object.values(TAB_TITLE),
    ...Object.values(TAB_LEAD), ...CLIP_COUNTS.map(x => x[1])]
  assert.deepEqual(missing([...details, ...summaries, ...labels]), [])
})

test('sommaire, états et alertes des réglages (core/apps/clip/jobs/clip-settings.ts)', () => {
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
    ...WHISPER_LANGS.map(x => x[1]), ...MODEL_TASKS.flatMap(m => [m.label, m.hint]),
  ]
  assert.deepEqual(missing(texts), [])
})
