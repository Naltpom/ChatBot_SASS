// Libellés des tables de Clip Maker (shared/cm-core/clip*.ts) affichés par t(variable) : `npm run i18n:check` ne voit
// que les appels littéraux, ce test vérifie qu'ils ont tous leur traduction.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import {
  DURATIONS, LAYOUT_LABEL, MODEL_LABEL, SAFE_ZONES, STEPS, STYLE_LABEL, THEMES, ago, licenseLabel, modelOption, originLabel,
} from '../../../core/apps/clip/jobs/clip.ts'
import {
  AI_PICKED, AI_PICKED_FIELDS, AI_SETTING_LABEL, AUTO_PROBLEM, DEFAULT_AUTO_PREFS, DEFAULT_FILTERS, NO_KEY, PUBLICATION_PILL, REGION_LABEL,
  REVIEW_PROBLEM_LABEL, STATUS_PILL, TOOL_LABEL, WHISPER_LABEL, aiSettingRows, autoScheduleLine, autoScheduleProblems, costRows,
  platformTexts, publicationLine, publicationParts, publicationPill, reviewBadge, reviewProblems, scheduleHint, seriesProblems,
} from '../../../core/apps/clip/jobs/clip-jobs.ts'
import { BGS, EFFECTS, SHAPES, TEMPLATES_FALLBACK, TRACK_NOTE, trackPatch } from '../../../core/apps/clip/editor/clip-compose.ts'
import { CLIP_STATE, EDIT_LAYOUTS, IDEAS, PLATFORM, SUB, durationHint } from '../../../core/apps/clip/editor/clip-editor.ts'
import { FRAME_PANEL_TEXT, framePanel } from '../../../core/apps/clip/editor/clip-frame-plan.ts'
import {
  AI_NOTE, CUT_KINDS, CUT_KIND_LABEL, DERUSH_CHOICES, DERUSH_HINT, RHYTHM_LABEL, SETTING_LABEL, TOO_SHORT, cutGroups,
} from '../../../core/apps/clip/editor/clip-derush.ts'
import { GUEST_LIMITS, costUserLabel, quotaLines, sourceTooLong } from '../../../core/apps/clip/jobs/clip-access.ts'
import { TWITCH_ERROR_LABEL, twitchStatusView } from '../../../core/socle/twitch.ts'
import {
  CLIP_TWITCH_ERROR_LABEL, TWITCH_CLIPS_FULL, TWITCH_PERIODS, TWITCH_TYPE_LABEL, accountCopiesLine, checkPassage, copyView, expiryLine, launchTitle,
  TWITCH_FETCH_ADMIN_ONLY, refusedLine, storageLine, videoUsable, type TwitchClip, type TwitchCopyState, type TwitchVideo,
} from '../../../core/apps/clip/jobs/clip-twitch.ts'
import type { Clip, ClipPublication, ClipQuota, Cut, Layer } from '../../../core/apps/clip/jobs/clip.ts'

const dir = new URL('../../../lib/i18n/en/', import.meta.url)
const dicts = new Map<string, Record<string, string>>()
// clip.ts ne fait que réunir les clip-*.ts (imports sans extension, illisibles par Node).
for (const f of readdirSync(dir).filter(f => f.endsWith('.ts') && f !== 'clip.ts')) {
  dicts.set(f, (await import(new URL(f, dir).href)).default as Record<string, string>)
}
const EN: Record<string, string> = Object.assign({}, ...dicts.values())

// Même règle que `lookup` de lib/i18n/index.ts : texte exact, sinon modèle {nom} avec au moins 12 caractères fixes.
const patterns = Object.keys(EN)
  .filter(k => /\{\w+\}/.test(k) && k.replaceAll(/\{\w+\}/g, '').trim().length >= 12)
  .map(k => new RegExp(`^${k.split(/(\{\w+\})/).map(p => (/^\{\w+\}$/.test(p) ? '[\\s\\S]+?' : p.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))).join('')}$`))
const translated = (fr: string) => fr in EN || patterns.some(rx => rx.test(fr))

const check = (label: string, texts: Iterable<string>) => {
  const missing = [...texts].filter(s => !translated(s))
  assert.deepEqual(missing, [], `${label} : sans traduction`)
}
const defined = <T>(value: T | null | undefined): T => {
  assert.ok(value != null)
  return value
}

test('libellés des tables de clip.ts', () => {
  check('STEPS', STEPS.map(s => s[1]))
  check('THEMES', THEMES.map(x => x.label))
  check('STYLE_LABEL', Object.values(STYLE_LABEL))
  check('LAYOUT_LABEL', Object.values(LAYOUT_LABEL))
  check('DURATIONS', DURATIONS.map(d => d[0]))
  check('SAFE_ZONES', Object.values(SAFE_ZONES).map(z => z.label))
  check('originLabel', [originLabel('https://www.youtube.com/watch?v=abc'), originLabel('https://vimeo.com/1')])
  check('licenseLabel', [defined(licenseLabel('https://creativecommons.org/licenses/by-sa/4.0/')), defined(licenseLabel('Creative Commons'))])
  check('modelOption', Object.keys(MODEL_LABEL).map(modelOption))
  check('ago', [ago(new Date(Date.now() - 60000).toISOString())])
})

test('libellés des tables de clip-jobs.ts', () => {
  check('STATUS_PILL', Object.values(STATUS_PILL).map(p => p.label))
  check('TOOL_LABEL', Object.values(TOOL_LABEL))
  check('WHISPER_LABEL', Object.values(WHISPER_LABEL))
  check('REGION_LABEL', Object.values(REGION_LABEL))
  const tools = ['selection', 'idees', 'montage', 'reglages', 'relecture', 'textes', 'miniature', 'derush']
  const cost = { usd: 0, calls: 0, by_model: {}, by_tool: Object.fromEntries(tools.map(k => [k, { usd: 0, calls: 1 }])) }
  const rows = costRows(cost)
  assert.equal(rows.length, tools.length)
  assert.deepEqual(rows.filter(r => tools.includes(r.label)), [], 'outil sans libellé')
  check('costRows', rows.map(r => r.label))
  const now = new Date(2026, 0, 10, 12)
  check('seriesProblems', [
    ...seriesProblems({ chosenOrgs: [], rows: [], from: 600, to: 610, now }),
    ...seriesProblems({ chosenOrgs: [1, 2], rows: [{ at: null }, { at: now }], from: 420, to: 1260, now }),
  ])
  assert.ok(DEFAULT_FILTERS.region in REGION_LABEL)
})

test('IA de A à Z : libellés du lancement, de la relecture, des réglages et de la programmation automatique', () => {
  check('lancement', [NO_KEY, AI_PICKED, ...AI_PICKED_FIELDS, ...Object.values(AUTO_PROBLEM)])
  const on = { ...DEFAULT_AUTO_PREFS, on: true, from: '10:00', to: '10:10' }
  check('autoScheduleProblems', [
    ...autoScheduleProblems(on, []),
    ...autoScheduleProblems({ ...on, to: '21:00' }, [{ platform: 'tiktok', org_id: 1 }, { platform: 'youtube', org_id: 2 }]),
  ])
  check('AI_SETTING_LABEL', Object.values(AI_SETTING_LABEL))
  const settings = aiSettingRows({
    duration: { value: 42.4, reason: '' }, style: { value: 'pop', reason: '' }, sub_bottom: { value: 0.7, reason: '' },
    hook_top: { value: 0.12, reason: '' }, framing: { value: 'blur', reason: '' }, tracking: { value: true, reason: '' },
  })
  assert.equal(settings.length, 6)
  check('aiSettingRows', [...settings.map(r => r.value.text), aiSettingRows({ tracking: { value: false, reason: '' } })[0].value.text])
  check('REVIEW_PROBLEM_LABEL', Object.values(REVIEW_PROBLEM_LABEL))
  const review = { ok: false, problems: [{ kind: 'face_cut' as const, detail: '' }], fixed: true, reviews: 2, error: 'délai dépassé' }
  check('reviewBadge', [
    reviewBadge({ ...review, pending: true }), reviewBadge({ ...review, ok: true }), reviewBadge({ ...review, ok: true, fixed: false }), reviewBadge(review),
  ].map(b => { assert.ok(b); return b.label }))
  check('reviewProblems', reviewProblems(review).map(x => x.label))
  const lines = (['scheduled', 'already', 'review', 'failed'] as const).map(state => autoScheduleLine({ state }))
  check('autoScheduleLine', lines.flatMap(l => { assert.ok(l); return [l.text, ...(typeof l.vars.reason === 'string' ? [l.vars.reason] : [])] }))
  const texts = platformTexts({
    tiktok: { caption: 'a', hashtags: ['#a'] }, youtube: { title: 'a', description: 'a', tags: ['a'] }, instagram: { caption: 'a' },
    facebook: { description: 'a' },
  })
  assert.equal(texts.length, 4)
  check('platformTexts', texts.flatMap(x => x.fields.map(f => f.label)))
})

test('états de publication des clips : chaque modèle rendu a sa traduction', () => {
  const pub = (o: Partial<ClipPublication>): ClipPublication => ({
    state: 'none', published: 0, scheduled: 0, failed: 0, removed: 0, draft: 0, manual: 0, next_at: null, published_at: null,
    platforms: [], ...o,
  })
  const at = '2026-01-10T12:00:00Z'
  const text = (p: { text: string } | null) => { assert.ok(p, 'phrase attendue'); return p.text }
  check('PUBLICATION_PILL', Object.values(PUBLICATION_PILL).map(p => p.label))
  check('publicationParts', [1, 2].flatMap(n =>
    publicationParts({ published: n, scheduled: n, failed: n, none: n }).map(p => p.text)))
  assert.equal(publicationParts({ published: 1, scheduled: 2, failed: 1, none: 2 }).length, 4)
  check('publicationPill', [
    publicationPill(pub({ state: 'published', published: 1, scheduled: 1 })).text,
    ...(['none', 'scheduled', 'published', 'failed'] as const).map(state => publicationPill(pub({ state })).text),
  ])
  check('publicationLine', [
    text(publicationLine(pub({ state: 'scheduled', scheduled: 1, next_at: at, platforms: ['tiktok', 'youtube'] }))),
    text(publicationLine(pub({ state: 'scheduled', scheduled: 1, next_at: at }))),
    text(publicationLine(pub({ state: 'scheduled', scheduled: 2, manual: 2 }))),
    text(publicationLine(pub({ state: 'published', published: 1, published_at: at }))),
    text(publicationLine(pub({ state: 'failed', failed: 1 }))),
  ])
  check('scheduleHint', [
    text(scheduleHint(pub({ state: 'scheduled', scheduled: 1, next_at: at }))),
    text(scheduleHint(pub({ state: 'scheduled', scheduled: 1, manual: 1 }))),
    text(scheduleHint(pub({ state: 'published', published: 1 }))),
    text(scheduleHint(pub({ state: 'failed', failed: 1 }))),
    text(scheduleHint(pub({ draft: 1 }))),
    text(scheduleHint(pub({ removed: 1 }))),
  ])
  assert.equal(scheduleHint(pub({})), null)
  assert.equal(scheduleHint(null), null)
})

test('libellés des tables de clip-compose.ts et clip-editor.ts', () => {
  check('TEMPLATES_FALLBACK', TEMPLATES_FALLBACK.map(x => x.label))
  check('SHAPES', SHAPES.map(s => s[1]))
  check('EFFECTS', EFFECTS.map(s => s[1]))
  check('BGS', BGS.map(s => s[1]))
  check('CLIP_STATE', Object.values(CLIP_STATE).map(s => s.label))
  check('EDIT_LAYOUTS', EDIT_LAYOUTS.map(s => s[1]))
  check('PLATFORM', Object.values(PLATFORM))
  check('SUB', SUB.flatMap(s => [s[1], s[2]]))
  check('IDEAS', IDEAS)
  check('durationHint', [5, 30, 75, 120].map(s => durationHint(s).label))
})

test('textes du panneau de la vidéo d’origine (clip-frame-plan.ts) : chaque genre traduit', () => {
  check('FRAME_PANEL_TEXT', Object.values(FRAME_PANEL_TEXT))
  const clip: Clip = {
    id: 'c', start: 0, end: 10, title: '', hook: '', reason: '', score: 0, caption: '', hashtags: [], status: 'draft', style: 'karaoke',
  }
  const texts = (['auto', 'speaker', 'fixed', 'blur'] as const).flatMap(layout => {
    const text = framePanel({ ...clip, layout }, 16 / 9).text
    return text ? [text] : []
  })
  assert.equal(new Set(texts).size, 3)
  check('framePanel', texts)
})

test('libellés des tables de clip-derush.ts (rythmes, réglages, sortes de coupes, message de l’IA)', () => {
  check('RHYTHM_LABEL', Object.values(RHYTHM_LABEL))
  check('DERUSH_CHOICES', DERUSH_CHOICES.map(c => c[1]))
  check('DERUSH_HINT', Object.values(DERUSH_HINT))
  check('SETTING_LABEL', Object.values(SETTING_LABEL))
  check('CUT_KIND_LABEL', Object.values(CUT_KIND_LABEL))
  const cuts: Cut[] = CUT_KINDS.map((kind, i) => ({ start: i, end: i + 0.5, kind, reason: '', active: true }))
  const groups = cutGroups(cuts)
  assert.equal(groups.length, CUT_KINDS.length)
  check('cutGroups', groups.map(g => g.label))
  check('AI_NOTE', Object.values(AI_NOTE).flatMap(n => (n ? [n.text] : [])))
  check('TOO_SHORT', [TOO_SHORT])
})

test('phrases à valeur de trackPatch : un modèle {nom} chacune', () => {
  const layer = { start: null, end: null, enter: 'cut', exit: 'cut' } as unknown as Layer
  const box = { x: 0, y: 0, w: 0.5, h: 0.5 }
  const clip = { start: 10, end: 40 }
  const phrases = [
    trackPatch(layer, { points: [[12, 0.5, 0.5]], window: [12, 20] }, 12, box, clip)[1],
    trackPatch(layer, { points: [[12, 0.5, 0.5]], window: [12, 20], quality: 0.8 }, 12, box, clip)[1],
    trackPatch(layer, { points: [[12, 0.5, 0.5]], window: null }, 12, box, clip)[1],
    trackPatch(layer, { points: [[12, 0.5, 0.5]], window: null, quality: 0.8 }, 12, box, clip)[1],
  ]
  check('trackPatch', phrases)
  for (const k of Object.values(TRACK_NOTE)) {
    if (/\{\w+\}/.test(k)) assert.ok(k.replaceAll(/\{\w+\}/g, '').trim().length >= 12, k)
    assert.ok(k in EN, k)
  }
})

test('libellés de clip-access.ts : limites des invités, ce qui reste, vidéo trop longue, dépenses par personne', () => {
  check('GUEST_LIMITS', GUEST_LIMITS.flatMap(l => [l.label, l.hint]))
  const limits: ClipQuota['limits'] = { projects_day: 3, active: 1, minutes_day: 120, minutes_video: 60, claude_day: 20, keep: 10 }
  const quota = (left: Partial<ClipQuota['left']>, more: Partial<ClipQuota['limits']> = {}): ClipQuota => ({
    limits: { ...limits, ...more }, used: { projects: 0, minutes: 0, claude: 0, active: 0 },
    left: { projects: 2, minutes: 75, claude: 20, active: 1, ...left }, resets_at: '2026-01-11T00:00:00+01:00',
  })
  const lines = [
    quota({}), quota({ projects: 1 }), quota({ projects: 0 }), quota({ projects: 0 }, { projects_day: 1 }), quota({ minutes: 0 }),
    quota({ active: 0 }), quota({ active: 0 }, { active: 2 }),
  ].flatMap(q => quotaLines(q))
  assert.equal(new Set(lines.map(l => l.text)).size, 8)
  check('quotaLines', lines.map(l => l.text))
  check('sourceTooLong', [
    sourceTooLong({ duration: 241 * 60 }, { max_source_min: 240, quota: null }),
    sourceTooLong({ duration: 61 * 60 }, { max_source_min: 240, quota: quota({}) }),
    sourceTooLong({ duration: 50 * 60 }, { max_source_min: 240, quota: quota({ minutes: 40 }) }),
  ].map(l => defined(l).text))
  const user = { user_id: null, name: null, email: null }
  check('costUserLabel', [costUserLabel(user), costUserLabel({ ...user, user_id: 4 })].map(l => {
    assert.ok('text' in l)
    return l.text
  }))
})

test('dictionnaire de Clip Maker : 11 parties, chargé dans l’app, sans traduction contraire à une autre', () => {
  const agg = readFileSync(new URL('clip.ts', dir), 'utf8')
  const parts = [...dicts.keys()].filter(f => /^clip-.+\.ts$/.test(f))
  assert.equal(parts.length, 11)
  for (const f of parts) assert.ok(agg.includes(`from './${f.replace(/\.ts$/, '')}'`), f)
  const lib = readFileSync(new URL('../../../lib/i18n/index.ts', import.meta.url), 'utf8')
  assert.ok(lib.includes("import clip from './en/clip'"))
  const clash: string[] = []
  for (const f of parts) {
    const dict = dicts.get(f)
    assert.ok(dict, f)
    for (const [k, v] of Object.entries(dict)) {
      for (const [g, other] of dicts) {
        if (!/^clip-/.test(g) && k in other && other[k] !== v) clash.push(`${f} / ${g} : ${k}`)
      }
    }
  }
  assert.deepEqual(clash, [])
})

test('aperçu en échec : message, bouton « Réessayer » et son libellé traduits', () => {
  const src = readFileSync(new URL('./preview/Preview.tsx', import.meta.url), 'utf8')
  const texts = ['Lecture impossible pour le moment.', 'Réessayer', 'Recharger la vidéo de l’aperçu']
  for (const s of texts) assert.ok(src.includes(`('${s}')`), s)
  check('Preview', texts)
  const preview = dicts.get('clip-preview.ts')
  assert.ok(preview)
  assert.ok('Recharger la vidéo de l’aperçu' in preview)
})

test('libellés de twitch.ts : états et erreurs par code', () => {
  check('twitchStatusView', [twitchStatusView({ status: 'ok' }).label, twitchStatusView({ status: 'reconnect' }).label])
  check('TWITCH_ERROR_LABEL', Object.values(TWITCH_ERROR_LABEL))
})

test('libellés de clip-twitch.ts : périodes, types, copies, échéances, passages, lancements, réglages et erreurs', () => {
  const now = Date.parse('2026-12-06T12:00:00Z')
  const states: TwitchCopyState[] = ['none', 'queued', 'downloading', 'ready', 'expired', 'skipped_disk', 'error', 'removed']
  const copy = { bytes: 1e9, keep_until: '2026-12-10T13:00:00Z', progress: null, note: null }
  check('TWITCH_PERIODS', TWITCH_PERIODS.map(p => p[1]))
  check('TWITCH_TYPE_LABEL', Object.values(TWITCH_TYPE_LABEL))
  check('CLIP_TWITCH_ERROR_LABEL', [...Object.values(CLIP_TWITCH_ERROR_LABEL), TWITCH_CLIPS_FULL])
  check('copyView', [...states.map(state => copyView({ ...copy, state }, now).text),
    copyView({ ...copy, state: 'downloading', progress: 0.5 }, now).text, copyView({ ...copy, state: 'ready', keep_until: null }, now).text])
  check('expiryLine', ['2026-12-01T00:00:00Z', '2026-12-06T18:00:00Z', '2026-12-07T13:00:00Z', '2026-12-10T13:00:00Z']
    .map(d => defined(expiryLine(d, now)).text))
  const passages = [['x', '1:00'], ['0:00', 'x'], ['1:00', '1:00'], ['0:00', '5:00:00'], ['0:00', '2:00:00']]
    .map(([start, end]) => checkPassage({ start, end }, { maxMin: 200, duration: 3600 }))
  check('checkPassage', passages.map(p => (p.ok ? '' : p.text)))
  check('videoUsable', [videoUsable({ live: true, gone: false, copy: { ...copy, state: 'none' } }),
    videoUsable({ live: false, gone: true, copy: { ...copy, state: 'expired' } })].map(u => (u.ok ? '' : u.reason)))
  const refused = { code: 'clip_quota' as const, message: 'm', limit: 'projects_day' as const }
  check('refusedLine', [1, 2].map(count => defined(refusedLine({ ...refused, count })).text))
  check('launchTitle', [
    ...[[{ id: 'a' }], [{ id: 'a' }, { id: 'b' }]].map(clips => launchTitle({ kind: 'clips', account_id: 1, clips: clips as TwitchClip[] }).text),
    ...['Soirée', ''].map(title => launchTitle({ kind: 'vod', account_id: 1, video: { title } as TwitchVideo, start: 0, end: 60 }).text),
  ])
  check('TWITCH_FETCH_ADMIN_ONLY', [TWITCH_FETCH_ADMIN_ONLY])
  check('storageLine', [storageLine({ used_bytes: 1, max_bytes: 2, keep_days: 14 }).text, ...[0, 1, 2].map(copies => accountCopiesLine({ copies, used_bytes: 1e9 }).text)])
})
