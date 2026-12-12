import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, readdirSync } from 'node:fs'
import { join } from 'node:path'
import { APPLY_OTHERS_TEXTS } from '../../core/apply-others.ts'

test('« Appliquer aussi aux autres plateformes » : chaque texte, remarques de l’API comprises, a son anglais', () => {
  const dictDir = new URL('../../i18n/en/', import.meta.url).pathname
  const keys = new Set<string>()
  for (const f of readdirSync(dictDir)) {
    const s = readFileSync(join(dictDir, f), 'utf8')
    for (const m of s.matchAll(/^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))
  }
  assert.deepEqual(APPLY_OTHERS_TEXTS.filter(k => !keys.has(k)), [])
})
