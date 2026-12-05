// Traductions des textes des podcasts passés à t() par variable (`npm run i18n:check` ne les voit pas) : libellés,
// problèmes et étapes d'inscription de core/podcast.ts, refus de logic.ts, libellé et états d'un épisode dans l'agenda
// (GET /api/cm/calendar).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import {
  CLIENT_LABEL, DIRECTORIES, EPISODE_PROBLEM_TEXT, EPISODE_STATE_LABEL, EPISODE_TYPE_LABEL, SHOW_PROBLEM_TEXT, SHOW_TYPE_LABEL,
} from '../../core/podcast.ts'
import {
  ASSET_MISSING, EMPTY_FILE, FILE_MISSING, IMAGE_HEAVY, IMAGE_MISSING, IMAGE_SIDE, IMAGE_TYPE, LISTING_URL_INVALID, UNSUPPORTED_FILE,
  UPLOAD_CUT, UPLOAD_OTHER_FILE, UPLOAD_RESELECT, UPLOAD_STOPPED, WHEN_PAST,
} from './logic.ts'

// Même lecture des clés que scripts/i18n-check.mjs.
const dir = new URL('../../i18n/en/', import.meta.url).pathname
const entry = /^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm
const keys = new Set<string>()
for (const f of readdirSync(dir)) for (const m of readFileSync(join(dir, f), 'utf8').matchAll(entry)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))

test('chaque libellé de core/podcast.ts a sa traduction anglaise', () => {
  const textes = [
    ...Object.values(EPISODE_STATE_LABEL), ...Object.values(EPISODE_TYPE_LABEL), ...Object.values(SHOW_TYPE_LABEL),
    ...Object.values(SHOW_PROBLEM_TEXT), ...Object.values(EPISODE_PROBLEM_TEXT), CLIENT_LABEL.browser, CLIENT_LABEL.other,
    ...DIRECTORIES.flatMap(d => [...d.steps, d.delay]),
  ]
  assert.deepEqual(textes.filter(s => !keys.has(s)), [])
})

test('les refus de logic.ts et les textes de l’agenda sont traduits', () => {
  const textes = [
    UNSUPPORTED_FILE, EMPTY_FILE, IMAGE_MISSING, IMAGE_TYPE, IMAGE_HEAVY, IMAGE_SIDE, UPLOAD_STOPPED, UPLOAD_CUT, UPLOAD_RESELECT,
    UPLOAD_OTHER_FILE, FILE_MISSING, ASSET_MISSING, WHEN_PAST, LISTING_URL_INVALID,
    'Podcast', 'Programmé', 'Publié', 'Erreur',
  ]
  assert.deepEqual(textes.filter(s => !keys.has(s)), [])
})
