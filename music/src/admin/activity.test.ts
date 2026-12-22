import { test } from 'node:test'
import assert from 'node:assert/strict'
import { ago, appVersion, isOnline } from './activity.ts'

const now = Date.parse('2026-12-16T12:00:00Z')
const at = (min: number) => new Date(now - min * 60_000).toISOString()

test('en ligne pendant 15 minutes', () => {
  assert.equal(isOnline({ app: 'music', platform: 'web', last_seen_at: at(14) }, now), true)
  assert.equal(isOnline({ app: 'music', platform: 'web', last_seen_at: at(16) }, now), false)
})

test('il y a …, puis la date après une semaine', () => {
  assert.equal(ago(at(0.5), 'en', now, 'now'), 'now')
  assert.match(ago(at(3), 'en', now, 'now') || '', /3 min/)
  assert.match(ago(at(150), 'fr', now, 'now') || '', /il y a 2\s?h/)
  assert.equal(ago(at(8 * 1440), 'en', now, 'now'), null)
})

test('appVersion : version et build', () => {
  assert.equal(appVersion('0.2.0+31'), '0.2.0, build 31')
  assert.equal(appVersion('0.2.0+0'), '0.2.0')
  assert.equal(appVersion(undefined), null)
})
