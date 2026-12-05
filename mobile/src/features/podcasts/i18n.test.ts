// Traductions des textes des podcasts passés à t() par variable (`npm run i18n:check` ne les voit pas) : libellés,
// problèmes et étapes d'inscription de core/podcast.ts, refus de logic.ts, libellé et états d'un épisode dans l'agenda
// (GET /api/cm/calendar), messages « ce qui manque » du serveur (api/src/services/cm_podcast_feed.py → missing()).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import {
  CLIENT_LABEL, DIRECTORIES, EPISODE_PROBLEM_TEXT, EPISODE_STATE_LABEL, EPISODE_TYPE_LABEL, SHOW_PROBLEM_TEXT, SHOW_TYPE_LABEL,
} from '../../core/podcast.ts'
import {
  EMPTY_FILE, IMAGE_HEAVY, IMAGE_MISSING, IMAGE_SIDE, IMAGE_TYPE, UNSUPPORTED_FILE, UPLOAD_CUT, UPLOAD_OTHER_FILE, UPLOAD_RESELECT,
  UPLOAD_STOPPED,
} from './logic.ts'

// Même lecture des clés que scripts/i18n-check.mjs.
const dir = new URL('../../i18n/en/', import.meta.url).pathname
const entry = /^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm
const keys = new Set<string>()
for (const f of readdirSync(dir)) for (const m of readFileSync(join(dir, f), 'utf8').matchAll(entry)) keys.add(m[2].replace(/\\(['"`\\])/g, '$1'))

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
    UPLOAD_OTHER_FILE,
    'Podcast', 'Programmé', 'Publié', 'Erreur',
  ]
  assert.deepEqual(textes.filter(s => !keys.has(s)), [])
})

test('les messages « ce qui manque » du serveur sont traduits', () => {
  const src = readFileSync(new URL('../../../../api/src/services/cm_podcast_feed.py', import.meta.url), 'utf8')
  const msgs = [...src.matchAll(/out\.append\("([^"]+)"\)/g)].map(m => m[1])
  assert.ok(msgs.length >= 2)
  assert.deepEqual(msgs.filter(s => !keys.has(s)), [])
})
