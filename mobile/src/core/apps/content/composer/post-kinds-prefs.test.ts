// FICHIER COPIÉ depuis shared/cm-core/apps/content/composer/post-kinds-prefs.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { hidePrefMemory, hideUnavailableKinds } from './post-kinds-prefs.ts'

test('préférence « types indisponibles masqués » : vraie seulement si le serveur dit true', () => {
  assert.equal(hideUnavailableKinds({ open: 'last', hide_unavailable_kinds: true }), true)
  for (const raw of [{ hide_unavailable_kinds: false }, { hide_unavailable_kinds: 'true' }, {}, null, 'x']) assert.equal(hideUnavailableKinds(raw), false)
})

test('mémoire de la préférence : dernier choix de la même personne, lecture du serveur ignorée après un clic', () => {
  const memory = hidePrefMemory()
  assert.equal(memory.initial(1), false)
  assert.equal(memory.read(1, true, false), true)
  assert.equal(memory.initial(1), true)
  assert.equal(memory.initial(2), false)
  assert.equal(memory.choose(1, false), false)
  assert.equal(memory.read(1, true, true), null)
  assert.equal(memory.initial(1), false)
  assert.equal(hidePrefMemory().initial(1), false)
})

test('module sans dépendance : chargé au démarrage du site sans les types de publication', () => {
  assert.doesNotMatch(readFileSync(new URL('./post-kinds-prefs.ts', import.meta.url), 'utf8'), /^import /m)
})
