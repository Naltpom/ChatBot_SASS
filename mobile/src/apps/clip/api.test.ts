// La re-vérification de l'administration (code ou empreinte) ne sert qu'aux routes réservées aux admins de CM : un
// invité ouvre Clip Maker, lance et suit ses projets avec la session normale (docs/PROTO_CUT.md, « Accès et limites »).
// api.ts importe le transport natif : sa source est lue telle quelle.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const src = readFileSync(new URL('./api.ts', import.meta.url), 'utf8')
const calls = [...src.matchAll(/^export const (\w+) = [^\n]*\n?(?:[ \t]+[^\n]*\n)*/gm)].map(m => ({ name: m[1], body: m[0] }))

test('seuls les réglages globaux, leurs essais et les dépenses passent par la re-vérification', () => {
  assert.ok(calls.length > 30, 'appels lus dans api.ts')
  const verified = calls.filter(c => /\badmin(?:Get|Send|Call)\b/.test(c.body)).map(c => c.name).sort()
  assert.deepEqual(verified, ['getCosts', 'saveSettings', 'testKey', 'testPc'])
})

test('les fichiers de Clip Maker hors api.ts ne demandent jamais la re-vérification', () => {
  for (const f of ['./jobs/import.ts', './jobs/media.ts', './jobs/parts/files.ts']) {
    assert.ok(!/adminCall|stepup/.test(readFileSync(new URL(f, import.meta.url), 'utf8')), f)
  }
})
