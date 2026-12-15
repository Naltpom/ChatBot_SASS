import test from 'node:test'
import assert from 'node:assert/strict'
import { isRecordingDate, playlistLines, playlistRefs } from './youtube-studio-logic.ts'

test('date d’enregistrement : AAAA-MM-JJ qui existe au calendrier', () => {
  assert.equal(isRecordingDate('2026-12-10'), true)
  assert.equal(isRecordingDate('2024-02-29'), true)
  assert.equal(isRecordingDate('2026-02-29'), false)
  assert.equal(isRecordingDate('2026-13-01'), false)
  assert.equal(isRecordingDate('2026-12-1'), false)
  assert.equal(isRecordingDate('10/12/2026'), false)
  assert.equal(isRecordingDate(''), false)
})

test('playlists : « PL » et 16 caractères ou plus = identifiant, sinon titre ; une par ligne', () => {
  const id = 'PLabcdefghijklmnop'
  assert.deepEqual(playlistRefs(`${id}\n  Contes en entier \n\nPLcourt\n`), [{ id }, { title: 'Contes en entier' }, { title: 'PLcourt' }])
  assert.deepEqual(playlistRefs('PL_abc-DEF_123456789'), [{ id: 'PL_abc-DEF_123456789' }])
  assert.deepEqual(playlistRefs(''), [])
  assert.equal(playlistLines([{ id }, { title: 'Contes' }]), `${id}\nContes`)
  assert.deepEqual(playlistRefs(playlistLines([{ id }, { title: 'Contes' }])), [{ id }, { title: 'Contes' }])
})
