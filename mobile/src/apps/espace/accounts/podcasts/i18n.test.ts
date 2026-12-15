// Traductions des textes des podcasts passés à t() par variable (`npm run i18n:check` ne les voit pas) : libellés,
// problèmes et étapes d'inscription de core/apps/content/composer/podcast.ts, refus de logic.ts, textes de la plateforme Podcast des
// registres montrés dans Mes réseaux et la fiche du compte, refus de la nature « Son » de Nouvelle publication.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import {
  CLIENT_LABEL, DIRECTORIES, EPISODE_PROBLEM_TEXT, EPISODE_STATE_LABEL, EPISODE_TYPE_LABEL, SHOW_PROBLEM_TEXT, SHOW_TYPE_LABEL,
} from '../../../../core/apps/content/composer/podcast.ts'
import {
  EMPTY_FILE, IMAGE_HEAVY, IMAGE_MISSING, IMAGE_SIDE, IMAGE_TYPE, LISTING_URL_INVALID, UNSUPPORTED_SOUND,
} from './logic.ts'
import { APP_PLATFORMS, platformDef } from '../../../../lib/platforms.ts'
import { kindProblem, stepProblems, type ComposeState } from '../../../../features/planning/compose.ts'
import type { Account, Config } from '../../../../lib/api'

// Même lecture des clés que scripts/i18n-check.mjs.
const dir = new URL('../../../../lib/i18n/en/', import.meta.url).pathname
const entry = /^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm
const keys = new Set<string>()
for (const f of readdirSync(dir)) for (const m of readFileSync(join(dir, f), 'utf8').matchAll(entry)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))

test('chaque libellé de core/apps/content/composer/podcast.ts a sa traduction anglaise', () => {
  const textes = [
    ...Object.values(EPISODE_STATE_LABEL), ...Object.values(EPISODE_TYPE_LABEL), ...Object.values(SHOW_TYPE_LABEL),
    ...Object.values(SHOW_PROBLEM_TEXT), ...Object.values(EPISODE_PROBLEM_TEXT), CLIENT_LABEL.browser, CLIENT_LABEL.other,
    ...DIRECTORIES.flatMap(d => [...d.steps, d.delay]),
  ]
  assert.deepEqual(textes.filter(s => !keys.has(s)), [])
})

test('les refus de logic.ts et les textes de la fiche du compte sont traduits', () => {
  const P = APP_PLATFORMS.podcast
  const textes = [
    UNSUPPORTED_SOUND, EMPTY_FILE, IMAGE_MISSING, IMAGE_TYPE, IMAGE_HEAVY, IMAGE_SIDE, LISTING_URL_INVALID,
    P.connectHint, P.kindLabel ?? '', P.unavailable, platformDef('podcast').signupHint, platformDef('podcast').metricShort?.views ?? '',
  ]
  assert.deepEqual(textes.filter(s => !keys.has(s)), [])
})

test('les refus de la nature « Son » sont traduits, tels quels et en ligne de compte', () => {
  const kinds: Config['post_kinds'] = { video: ['tiktok', 'podcast'], audio: ['podcast'] }
  const pod = { platform: 'podcast', id: 7, name: 'Contes', can_publish: true, needs_reconnect: false, mode: 'api' } as Account
  const tt = { ...pod, platform: 'tiktok', id: 1, name: 'tt' } as Account
  const refus = [kindProblem({ post_kinds: kinds }, 'audio', 'tiktok') ?? '', kindProblem({ post_kinds: kinds }, 'image', 'podcast') ?? '']
  const s: ComposeState = { kind: 'audio', hasVideo: false, size: null, duration: null, title: 'T', chosen: [tt], opts: {}, creators: {},
    when: 'at', at: new Date('2030-01-01T10:00:00Z'), sameTime: true, times: {} }
  const textes = [
    ...refus, ...refus.map(r => `${r.charAt(0).toLowerCase()}${r.slice(1)}.`), ...refus.map(r => `{account} : ${r.charAt(0).toLowerCase()}${r.slice(1)}.`),
    ...stepProblems(s, { max_upload_bytes: 1 } as Config).content, 'Son trop volumineux ({max} au plus).',
  ]
  assert.deepEqual(textes.filter(x => !keys.has(x)), [])
})
