// lib/i18n.ts liste ses dictionnaires un par un et `npm run i18n:check` lit tout le dossier : un dictionnaire oublié
// ici passerait le check sans jamais être chargé par l'app.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'

const dir = new URL('../i18n/en/', import.meta.url)
const imports = (src: string, prefix: string) =>
  [...src.matchAll(/^import \w+ from '([^']+)'/gm)].map(m => m[1]).filter(p => p.startsWith(prefix)).map(p => p.slice(prefix.length))

test('chaque dictionnaire de i18n/en/ est chargé par lib/i18n.ts, directement ou par un dictionnaire importé', () => {
  const loaded = new Set<string>()
  const queue = imports(readFileSync(new URL('./i18n.ts', import.meta.url), 'utf8'), '../i18n/en/')
  for (let name = queue.shift(); name !== undefined; name = queue.shift()) {
    if (loaded.has(name)) continue
    loaded.add(name)
    queue.push(...imports(readFileSync(new URL(`${name}.ts`, dir), 'utf8'), './'))
  }
  const files = readdirSync(dir).filter(f => f.endsWith('.ts')).map(f => f.slice(0, -3))
  assert.deepEqual(files.filter(f => !loaded.has(f)), [])
})
