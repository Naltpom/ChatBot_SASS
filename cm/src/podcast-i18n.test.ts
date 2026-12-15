// Traductions des textes des podcasts : ceux passés à t() par variable (`npm run i18n:check` ne les voit pas) :
// libellés, problèmes et étapes d'inscription de core/apps/content/composer/podcast.ts, langues du formulaire d'émission, messages « ce qui
// manque » du serveur (api/src/services/cm_podcast_feed.py → missing()) ; et tous ceux de la fiche du compte podcast
// (apps/espace/accounts/), écrite en dehors des pages que vérifient les autres tests.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import {
  CLIENT_LABEL, DIRECTORIES, EPISODE_PROBLEM_TEXT, EPISODE_STATE_LABEL, EPISODE_TYPE_LABEL, SHOW_PROBLEM_TEXT, SHOW_TYPE_LABEL,
} from './core/apps/content/composer/podcast.ts'
import { englishKeys } from './lib/i18n/english-keys.mjs'

// Même lecture des clés que scripts/i18n-check.mjs.
const keys = englishKeys()

test('chaque libellé de core/apps/content/composer/podcast.ts a sa traduction anglaise', () => {
  const textes = [
    ...Object.values(EPISODE_STATE_LABEL), ...Object.values(EPISODE_TYPE_LABEL), ...Object.values(SHOW_TYPE_LABEL),
    ...Object.values(SHOW_PROBLEM_TEXT), ...Object.values(EPISODE_PROBLEM_TEXT), CLIENT_LABEL.browser, CLIENT_LABEL.other,
    ...DIRECTORIES.flatMap(d => [...d.steps, d.delay]),
    'Podcast', 'écoutes',
  ]
  assert.deepEqual(textes.filter(s => !keys.has(s)), [])
})

test('fiche du compte podcast : formulaire, réglages et épisodes entièrement traduits', () => {
  const files = ['ShowForm.tsx', 'PodcastSettings.tsx', 'PodcastEpisodes.tsx']
    .map(f => readFileSync(new URL(`./apps/espace/accounts/${f}`, import.meta.url), 'utf8'))
  const literal = /\bt\(\s*(['"`])((?:\\.|(?!\1).)*)\1/g
  const textes = files.flatMap(src => [...src.matchAll(literal)].map(m => m[2].replaceAll(/\\(['"`\\])/g, '$1')))
  const langs = [...files[0].matchAll(/\['[a-z]{2}', '([^']+)'\]/g)].map(m => m[1])
  assert.ok(textes.length > 60 && langs.length >= 6)
  assert.deepEqual([...textes, ...langs].filter(s => !keys.has(s)), [])
})

test('les messages « ce qui manque » du serveur sont traduits', () => {
  const src = readFileSync(new URL('../../api/src/services/cm_podcast_feed.py', import.meta.url), 'utf8')
  const msgs = [...src.matchAll(/out\.append\("([^"]+)"\)/g)].map(m => m[1])
  assert.ok(msgs.length >= 2)
  assert.deepEqual(msgs.filter(s => !keys.has(s)), [])
})
