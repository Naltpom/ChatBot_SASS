// Dictionnaire anglais du site lu dans ses fichiers, comme scripts/i18n-check.mjs : les tests sous node n'ont pas
// import.meta.glob de Vite.
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

const SRC = fileURLToPath(new URL('../../', import.meta.url))
const EN_DIR = join(SRC, 'lib/i18n/en')
const ENTRY = /^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm

/** @param {string} dir @returns {string[]} */
const walk = dir =>
  readdirSync(dir).flatMap(f => (statSync(join(dir, f)).isDirectory() ? walk(join(dir, f)) : [join(dir, f)]))

/** Fichiers du dictionnaire dans l'ordre de lib/i18n/en.ts : les i18n.en.ts des features, puis lib/i18n/en/*.ts. */
/** @returns {string[]} */
export const dictionaryFiles = () => [
  ...walk(SRC).filter(p => p.endsWith('/i18n.en.ts')).sort(),
  ...readdirSync(EN_DIR).sort().map(f => join(EN_DIR, f)),
]

/** @returns {Set<string>} */
export function englishKeys() {
  const keys = new Set()
  for (const f of dictionaryFiles()) for (const m of readFileSync(f, 'utf8').matchAll(ENTRY)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))
  return keys
}
