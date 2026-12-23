// Fichiers par plateforme (x.android.tsx, x.web.ts…) : Metro essaie toutes les plateformes d'une extension avant de
// passer à l'extension suivante. Un x.ts commun serait donc pris avant un x.android.tsx, et la version Android jamais
// chargée.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { existsSync, readdirSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

const SRC = fileURLToPath(new URL('..', import.meta.url))
const EXTS = ['ts', 'tsx', 'js', 'jsx']
const PLATFORMS = ['android', 'ios', 'native', 'web']

function files(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap(e => e.isDirectory() ? files(join(dir, e.name)) : [join(dir, e.name)])
}

test('aucun fichier commun ne passe avant sa version par plateforme', () => {
  const shadowed: string[] = []
  for (const file of files(SRC)) {
    const m = /^(.*)\.([a-z]+)\.([a-z]+)$/.exec(file)
    if (!m || !PLATFORMS.includes(m[2]) || !EXTS.includes(m[3])) continue
    const [, base, , ext] = m
    for (const earlier of EXTS.slice(0, EXTS.indexOf(ext))) {
      if (existsSync(`${base}.${earlier}`)) shadowed.push(`${base}.${earlier} masque ${file}`.replaceAll(SRC, ''))
    }
  }
  assert.deepEqual(shadowed, [])
})
