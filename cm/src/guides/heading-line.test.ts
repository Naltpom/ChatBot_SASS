import { test } from 'node:test'
import assert from 'node:assert/strict'
import { headingLine } from './heading-line.ts'

test('headingLine : la ligne du titre H1, vide sans titre, null pour un texte vide', () => {
  assert.equal(headingLine('Intro\n\n# Programmer un *Reel*\n\n## Étapes\n'), '# Programmer un *Reel*')
  assert.equal(headingLine('## Étapes seulement\n'), '')
  assert.equal(headingLine('  \n'), null)
})
