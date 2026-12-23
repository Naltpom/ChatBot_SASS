// Traductions des textes du sondage, du texte long et du fil Threads : problèmes de core/apps/content/composer/threads-kinds.ts passés à t()
// par variable (`npm run i18n:check` ne les voit pas), et textes de la saisie et de la fiche.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { THREADS_KIND_PROBLEM_TEXT, THREADS_KIND_TEXTS } from '../../../core/apps/content/composer/threads-kinds.ts'
import { kindProblem } from './compose.ts'

// Même lecture des clés que scripts/i18n-check.mjs.
const dir = new URL('../../../lib/i18n/en/', import.meta.url).pathname
const entry = /^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm
const keys = new Set<string>()
for (const f of readdirSync(dir)) for (const m of readFileSync(join(dir, f), 'utf8').matchAll(entry)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))

const SAISIE = [
  'Question du sondage', 'Choix {n}', 'Ajouter un choix', 'Retirer le choix {n}', 'Pas plus de {max} choix.', 'Texte affiché',
  'Premier post', 'Suite {n}', 'Ajouter une suite', 'Retirer la suite {n}', 'Monter la suite {n}', 'Descendre la suite {n}',
  'Pas plus de {max} suites.', 'La question posée', 'Le texte affiché au-dessus du texte long',
  'Le texte long (jusqu’à {max} caractères)', 'Le premier post du fil', 'Le texte de cette suite',
  'Même saisie pour tous les comptes Threads choisis.', '{n} / {max} caractères.',
  'Sondage : Threads et LinkedIn seulement', 'Texte long : Threads seulement', 'Fil de posts : Threads seulement',
]
const FICHE = ['Question', 'Choix du sondage', 'Texte long', 'Longueur du texte long', 'Suites du fil', 'Sondage', 'Fil de posts']

test('chaque problème de core/apps/content/composer/threads-kinds.ts a sa traduction anglaise', () => {
  assert.deepEqual(Object.values(THREADS_KIND_PROBLEM_TEXT).filter(s => !THREADS_KIND_TEXTS.includes(s)), [])
  assert.deepEqual(THREADS_KIND_TEXTS.filter(s => !keys.has(s)), [])
})

test('saisie, récapitulatif et fiche : textes traduits', () => {
  assert.deepEqual([...SAISIE, ...FICHE].filter(s => !keys.has(s)), [])
})

test('refus des natures Threads sur un autre réseau : traduits tels quels et en ligne de compte', () => {
  const refus = (['poll', 'long_text', 'thread'] as const).map(k => kindProblem({ post_kinds: { [k]: ['threads'] } }, k, 'facebook') ?? '')
  const lower = refus.map(r => `${r.charAt(0).toLowerCase()}${r.slice(1)}.`)
  assert.deepEqual([...refus, ...lower, ...lower.map(r => `{account} : ${r}`)].filter(s => !keys.has(s)), [])
})
