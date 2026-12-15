import { test } from 'node:test'
import assert from 'node:assert/strict'
import { chunkAt, nextStep, startImport, type ImportAction, type ImportEvent, type ImportState } from './import-logic.ts'
import { IMPORT_MAX_FAILS } from '../../../core/apps/clip/jobs/clip.ts'

const MIB = 1024 * 1024
const CHUNK = 9 * MIB

test('envoi complet : morceaux de 9 Mio, le dernier plus court', () => {
  const size = 20 * MIB
  let { state, action } = startImport(size, CHUNK)
  const sent: [number, number][] = []
  while (action.kind === 'send') {
    sent.push([action.offset, action.length])
    ;({ state, action } = nextStep(state, { kind: 'sent', received: action.offset + action.length }))
  }
  assert.deepEqual(sent, [[0, CHUNK], [CHUNK, CHUNK], [2 * CHUNK, 2 * MIB]])
  assert.equal(action.kind, 'done')
  assert.equal(state.offset, size)
})

test('chunkAt : jamais au-delà du fichier', () => {
  assert.deepEqual(chunkAt(0, 5, 9), { offset: 0, length: 5 })
  assert.deepEqual(chunkAt(9, 20, 9), { offset: 9, length: 9 })
  assert.deepEqual(chunkAt(18, 20, 9), { offset: 18, length: 2 })
  assert.deepEqual(chunkAt(25, 20, 9), { offset: 20, length: 0 })
})

test('fichier vide : rien à envoyer', () => {
  assert.equal(startImport(0, CHUNK).action.kind, 'done')
})

const run = (s: ImportState, ...events: ImportEvent[]): { state: ImportState; action: ImportAction } => {
  let out = { state: s, action: { kind: 'read' } as ImportAction }
  for (const e of events) out = nextStep(out.state, e)
  return out
}

test('coupure : attente puis reprise à l’octet reçu, pas à 0', () => {
  const s0 = startImport(30 * MIB, CHUNK).state
  const cut = run(s0, { kind: 'sent', received: CHUNK }, { kind: 'failed', status: 0 })
  assert.deepEqual(cut.action, { kind: 'wait', ms: 1000 })
  const back = nextStep(cut.state, { kind: 'state', received: CHUNK })
  assert.deepEqual(back.action, { kind: 'send', offset: CHUNK, length: CHUNK })
})

test('attente min(15 s, 1 s × essais), compteur remis à zéro par un morceau accepté', () => {
  let s = startImport(30 * MIB, CHUNK).state
  const waits: number[] = []
  for (let i = 0; i < 17; i++) {
    const r = nextStep(s, { kind: 'failed', status: 503 })
    assert.equal(r.action.kind, 'wait')
    waits.push((r.action as { ms: number }).ms)
    s = r.state
  }
  assert.deepEqual(waits.slice(0, 3), [1000, 2000, 3000])
  assert.equal(waits[14], 15000)
  assert.equal(waits[16], 15000)
  s = nextStep(s, { kind: 'sent', received: CHUNK }).state
  assert.equal(s.fails, 0)
  assert.deepEqual(nextStep(s, { kind: 'failed', status: 0 }).action, { kind: 'wait', ms: 1000 })
})

test('abandon après 40 échecs d’affilée, relectures comprises', () => {
  let s = startImport(30 * MIB, CHUNK).state
  let action: ImportAction = { kind: 'read' }
  let n = 0
  while (action.kind !== 'abort') {
    ;({ state: s, action } = nextStep(s, { kind: 'failed', status: n % 2 ? 0 : 502 }))
    n++
    if (action.kind === 'wait') ({ state: s } = nextStep(s, { kind: 'state', received: s.offset }))
  }
  assert.equal(IMPORT_MAX_FAILS, 40)
  assert.equal(n, IMPORT_MAX_FAILS)
  assert.deepEqual(action, { kind: 'abort', reason: 'fails' })
})

test('409 « morceau manquant » : relit l’octet reçu tout de suite et reprend là', () => {
  const s = run(startImport(30 * MIB, CHUNK).state, { kind: 'sent', received: CHUNK })
  const miss = nextStep(s.state, { kind: 'failed', status: 409 })
  assert.deepEqual(miss.action, { kind: 'read' })
  assert.deepEqual(nextStep(miss.state, { kind: 'state', received: 4 * MIB }).action, { kind: 'send', offset: 4 * MIB, length: CHUNK })
})

test('après la re-vérification : reprise à l’octet relu', () => {
  const s = run(startImport(30 * MIB, CHUNK).state, { kind: 'sent', received: CHUNK })
  const r = nextStep(s.state, { kind: 'state', received: CHUNK })
  assert.deepEqual(r.action, { kind: 'send', offset: CHUNK, length: CHUNK })
  assert.equal(r.state.fails, 0)
})

test('morceau déjà reçu non renvoyé : on repart de l’octet reçu par le serveur', () => {
  const s = run(startImport(30 * MIB, CHUNK).state, { kind: 'sent', received: CHUNK }, { kind: 'failed', status: 0 })
  const r = nextStep(s.state, { kind: 'state', received: 2 * CHUNK })
  assert.deepEqual(r.action, { kind: 'send', offset: 2 * CHUNK, length: CHUNK })
  const all = nextStep(s.state, { kind: 'state', received: 30 * MIB })
  assert.equal(all.action.kind, 'done')
})

test('import inconnu (404), trop gros (413) ou refusé : abandon immédiat', () => {
  const s = startImport(30 * MIB, CHUNK).state
  assert.deepEqual(nextStep(s, { kind: 'failed', status: 404 }).action, { kind: 'abort', reason: 'gone' })
  assert.deepEqual(nextStep(s, { kind: 'failed', status: 413 }).action, { kind: 'abort', reason: 'refused' })
  assert.deepEqual(nextStep(s, { kind: 'failed', status: 403 }).action, { kind: 'abort', reason: 'refused' })
})

test('fichier plus court que la taille annoncée : un morceau accepté qui n’avance pas arrête l’import', () => {
  const s = run(startImport(30 * MIB, CHUNK).state, { kind: 'sent', received: CHUNK }, { kind: 'sent', received: CHUNK + 5 })
  assert.deepEqual(s.action, { kind: 'send', offset: CHUNK + 5, length: CHUNK })
  const empty = nextStep(s.state, { kind: 'sent', received: CHUNK + 5 })
  assert.deepEqual(empty.action, { kind: 'abort', reason: 'short' })
  assert.equal(empty.state.offset, CHUNK + 5)
  assert.deepEqual(nextStep(s.state, { kind: 'sent', received: 0 }).action, { kind: 'abort', reason: 'short' })
})
