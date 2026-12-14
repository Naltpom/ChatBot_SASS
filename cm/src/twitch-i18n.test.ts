// Traductions des textes Twitch passés à t() par variable (`npm run i18n:check` ne les voit pas) : états, erreurs par
// code et messages du retour de core/socle/twitch.ts, libellés des clips, streams, copies et passages de core/clip-twitch.ts.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { TWITCH_CANCELLED, TWITCH_CONNECTED, TWITCH_ERROR_LABEL, readTwitchCallback, twitchStatusView } from './core/socle/twitch.ts'
import {
  CLIP_TWITCH_ERROR_LABEL, TWITCH_CLIPS_FULL, TWITCH_PERIODS, TWITCH_TYPE_LABEL, accountCopiesLine, checkPassage, copyView, expiryLine,
  TWITCH_FETCH_ADMIN_ONLY, launchTitle, refusedLine, storageLine, videoUsable, type TwitchClip, type TwitchCopyState, type TwitchVideo,
} from './core/apps/clip/jobs/clip-twitch.ts'

// Même lecture des clés que scripts/i18n-check.mjs.
const dir = new URL('./lib/i18n/en/', import.meta.url).pathname
const entry = /^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm
const keys = new Set<string>()
for (const f of readdirSync(dir)) for (const m of readFileSync(join(dir, f), 'utf8').matchAll(entry)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))

test('chaque libellé de core/socle/twitch.ts a sa traduction anglaise', () => {
  const errors = ['?error=server_error', '?code=1'].map(readTwitchCallback).map(r => (r.kind === 'error' ? r.text : ''))
  const textes = [
    twitchStatusView({ status: 'ok' }).label, twitchStatusView({ status: 'reconnect' }).label,
    ...Object.values(TWITCH_ERROR_LABEL), TWITCH_CONNECTED, TWITCH_CANCELLED, ...errors,
  ]
  assert.deepEqual(textes.filter(s => !keys.has(s)), [])
})

test('chaque libellé de core/apps/clip/jobs/clip-twitch.ts a sa traduction anglaise', () => {
  const now = Date.parse('2026-12-06T12:00:00Z')
  const states: TwitchCopyState[] = ['none', 'queued', 'downloading', 'ready', 'expired', 'skipped_disk', 'error', 'removed']
  const copy = { bytes: 1e9, keep_until: '2026-12-10T13:00:00Z', progress: null, note: null }
  const refused = { code: 'clip_quota' as const, message: 'm', limit: 'projects_day' as const }
  const passages = [['x', '1:00'], ['0:00', 'x'], ['1:00', '1:00'], ['0:00', '5:00:00'], ['0:00', '2:00:00']]
    .map(([start, end]) => checkPassage({ start, end }, { maxMin: 200, duration: 3600 }))
  const usable = [videoUsable({ live: true, gone: false, copy: { ...copy, state: 'none' } }), videoUsable({ live: false, gone: true, copy: { ...copy, state: 'expired' } })]
  const textes = [
    ...TWITCH_PERIODS.map(p => p[1]), TWITCH_CLIPS_FULL, ...Object.values(TWITCH_TYPE_LABEL), ...Object.values(CLIP_TWITCH_ERROR_LABEL),
    ...states.map(state => copyView({ ...copy, state }, now).text), copyView({ ...copy, state: 'downloading', progress: 0.5 }, now).text,
    copyView({ ...copy, state: 'ready', keep_until: null }, now).text,
    ...['2026-12-01T00:00:00Z', '2026-12-06T18:00:00Z', '2026-12-07T13:00:00Z', '2026-12-10T13:00:00Z'].map(d => expiryLine(d, now)?.text ?? ''),
    ...[1, 2].map(count => refusedLine({ ...refused, count })?.text ?? ''),
    ...passages.map(p => (p.ok ? '' : p.text)), ...usable.map(u => (u.ok ? '' : u.reason)),
    storageLine({ used_bytes: 1, max_bytes: 2, keep_days: 14 }).text, TWITCH_FETCH_ADMIN_ONLY,
    ...[0, 1, 2].map(copies => accountCopiesLine({ copies, used_bytes: 1e9 }).text),
    ...[[{ id: 'a' }], [{ id: 'a' }, { id: 'b' }]].map(clips => launchTitle({ kind: 'clips', account_id: 1, clips: clips as TwitchClip[] }).text),
    ...['Soirée', ''].map(title => launchTitle({ kind: 'vod', account_id: 1, video: { title } as TwitchVideo, start: 0, end: 60 }).text),
  ]
  assert.deepEqual(textes.filter(s => !keys.has(s)), [])
})
