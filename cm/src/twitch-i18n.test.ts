// Traductions des textes Twitch passés à t() par variable (`npm run i18n:check` ne les voit pas) : états, erreurs par
// code et messages du retour de core/twitch.ts.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { TWITCH_CANCELLED, TWITCH_CONNECTED, TWITCH_ERROR_LABEL, readTwitchCallback, twitchStatusView } from './core/twitch.ts'

// Même lecture des clés que scripts/i18n-check.mjs.
const dir = new URL('./i18n/en/', import.meta.url).pathname
const entry = /^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm
const keys = new Set<string>()
for (const f of readdirSync(dir)) for (const m of readFileSync(join(dir, f), 'utf8').matchAll(entry)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))

test('chaque libellé de core/twitch.ts a sa traduction anglaise', () => {
  const errors = ['?error=server_error', '?code=1'].map(readTwitchCallback).map(r => (r.kind === 'error' ? r.text : ''))
  const textes = [
    twitchStatusView({ status: 'ok' }).label, twitchStatusView({ status: 'reconnect' }).label,
    ...Object.values(TWITCH_ERROR_LABEL), TWITCH_CONNECTED, TWITCH_CANCELLED, ...errors,
  ]
  assert.deepEqual(textes.filter(s => !keys.has(s)), [])
})
