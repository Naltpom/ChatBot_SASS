// FICHIER COPIÉ depuis shared/cm-core/socle/flags.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  chipText, flagForKey, flagMatches, flagSavePlan, flagTone, foldSlug, foldValue, isUnconfirmed, keyedFlags, sortFlags, strictestReplyMode,
  systemLabel, systemValueLabel, toggleFlag, type Flag,
} from './flags.ts'

const flag = (id: number, key: string, position: number, extra: Partial<Flag> = {}): Flag => ({
  id, key, label: key, color: 'slate', kind: 'intent', description: null, value_label: null, reply_mode: 'suggest',
  accounts: [], groups: [], position, status: 'active', created_by: 'user', client: null, system: false, can_edit: true, ...extra,
})

test('mode de réponse : le plus strict des étiquettes, null sans étiquette', () => {
  assert.equal(strictestReplyMode([]), null)
  assert.equal(strictestReplyMode(['auto']), 'auto')
  assert.equal(strictestReplyMode(['auto', 'suggest']), 'suggest')
  assert.equal(strictestReplyMode(['suggest', 'never', 'auto']), 'never')
  assert.equal(strictestReplyMode([null, undefined, 'inconnu', 'auto']), 'auto')
})

test('repli des libellés : minuscules, sans accents, [a-z0-9_], 40 caractères', () => {
  assert.equal(foldSlug('Demande de morceau'), 'demande_de_morceau')
  assert.equal(foldSlug('  Émojis   seuls !'), 'emojis_seuls')
  assert.equal(foldSlug('Question sur l’IA'), 'question_sur_l_ia')
  assert.equal(foldSlug('Cœur'), 'coeur')
  assert.equal(foldSlug('***'), '')
  const long = foldSlug('un libellé vraiment très long qui dépasse les quarante caractères permis')
  assert.ok(long.length <= 40 && !long.endsWith('_'), long)
  assert.equal(foldValue('  Vivaldi –  Les Quatre   Saisons '), 'vivaldi – les quatre saisons')
  assert.equal(flagMatches({ key: 'demande_contenu', label: 'Demande de contenu' }, 'CONTENU'), true)
  assert.equal(flagMatches({ key: 'spam', label: 'Spam' }, 'arnaque'), false)
  assert.equal(flagMatches({ key: 'spam', label: 'Spam' }, ''), true)
})

test('puce : « Libellé · valeur », pointillés pour une pose IA non confirmée', () => {
  assert.equal(chipText({ label: 'Demande de contenu', value: 'Vivaldi – Les Quatre Saisons' }), 'Demande de contenu · Vivaldi – Les Quatre Saisons')
  assert.equal(chipText({ label: 'Remerciement', value: null }), 'Remerciement')
  assert.equal(chipText({ label: 'Remerciement', value: '   ' }), 'Remerciement')
  assert.equal(chipText({ label: 'Question', value: 'prix' }, 'Question (EN)'), 'Question (EN) · prix')
  assert.equal(isUnconfirmed({ source: 'ai', confirmed: false }), true)
  assert.equal(isUnconfirmed({ source: 'ai', confirmed: true }), false)
  assert.equal(isUnconfirmed({ source: 'human', confirmed: true }), false)
  assert.equal(isUnconfirmed({ source: 'rule', confirmed: false }), false)
})

test('libellés système traduits, libellés saisis jamais', () => {
  const tr = (s: string) => `EN:${s}`
  assert.equal(systemLabel({ key: 'remerciement', label: 'Remerciement', system: true }, tr), 'EN:Remerciement')
  assert.equal(systemLabel({ key: 'remerciement', label: 'Remerciement' }, tr), 'EN:Remerciement')
  // Clé système mais libellé déjà traduit par le serveur, ou étiquette d'un tiroir : tel quel.
  assert.equal(systemLabel({ key: 'remerciement', label: 'Thanks' }, tr), 'Thanks')
  assert.equal(systemLabel({ key: 'demande_morceau', label: 'Demande de morceau', system: false }, tr), 'Demande de morceau')
  assert.equal(systemLabel({ key: 'question', label: 'Question', system: false }, tr), 'Question')
  // Même libellé que le serveur (cm/apps/community/flags/service.py, apostrophe droite) : traduit.
  assert.equal(systemLabel({ key: 'question_ia', label: "Question sur l'IA", system: true }, tr), "EN:Question sur l'IA")
  assert.equal(systemValueLabel({ key: 'demande_contenu', value_label: 'Sujet', system: true }, tr), 'EN:Sujet')
  assert.equal(systemValueLabel({ key: 'demande_morceau', value_label: 'Morceau', system: false }, tr), 'Morceau')
  assert.equal(systemValueLabel({ key: 'spam', value_label: null, system: true }, tr), null)
})

test('vue Trier : touches 1-9 dans l’ordre d’affichage, actives et proposées seulement', () => {
  const flags = [
    flag(1, 'c', 3), flag(2, 'a', 1), flag(3, 'b', 2), flag(4, 'archivee', 0, { status: 'archived' }),
    flag(5, 'proposee', 4, { status: 'proposed' }), flag(6, 'refusee', 0, { status: 'rejected' }),
    ...Array.from({ length: 8 }, (_, i) => flag(10 + i, `z${i}`, 10 + i)),
  ]
  assert.deepEqual(sortFlags(flags).slice(0, 4).map(f => f.key), ['a', 'b', 'c', 'proposee'])
  assert.equal(keyedFlags(flags).length, 9)
  assert.equal(flagForKey(flags, '1')?.key, 'a')
  assert.equal(flagForKey(flags, '4')?.key, 'proposee')
  assert.equal(flagForKey(flags, '9')?.key, 'z4')
  assert.equal(flagForKey(flags, '0'), null)
  assert.equal(flagForKey(flags, 'x'), null)
  assert.equal(flagForKey(flags.slice(0, 2), '3'), null)
  // Même position : par libellé.
  assert.deepEqual(sortFlags([flag(1, 'zeta', 0, { label: 'Zêta' }), flag(2, 'alpha', 0, { label: 'Alpha' })]).map(f => f.key), ['alpha', 'zeta'])
  assert.deepEqual(toggleFlag({}, 'a'), { a: '' })
  assert.deepEqual(toggleFlag({ a: 'x', b: '' }, 'a'), { b: '' })
})

test('enregistrer une sélection : une étiquette posée hors du catalogue n’est retirée que décochée', () => {
  // Tout est dans le catalogue : une seule requête qui remplace.
  assert.deepEqual(flagSavePlan([{ key: 'a' }], { a: ' x ', b: '' }, ['a', 'b']),
    { set: [{ key: 'a', value: 'x' }, { key: 'b', value: null }], remove: [], replace: true, none: false })
  assert.deepEqual(flagSavePlan([{ key: 'a' }], {}, ['a']), { set: [], remove: [], replace: true, none: true })
  // « p » posée par une routine, absente du catalogue chargé : gardée tant qu'elle reste cochée.
  assert.deepEqual(flagSavePlan([{ key: 'a' }, { key: 'p' }], { p: '' }, ['a', 'b']),
    { set: [], remove: ['a'], replace: false, none: false })
  assert.deepEqual(flagSavePlan([{ key: 'p' }], { p: '', b: '' }, ['a', 'b']),
    { set: [{ key: 'b', value: null }], remove: [], replace: false, none: false })
  // Décochée : retirée ; plus rien de posé : « Rien à signaler ».
  assert.deepEqual(flagSavePlan([{ key: 'a' }, { key: 'p' }], {}, ['a']), { set: [], remove: ['a', 'p'], replace: false, none: true })
})

test('couleurs : noms de la palette vers les couleurs des groupes, inconnue en gris', () => {
  assert.equal(flagTone('green'), 'green')
  assert.equal(flagTone('violet'), 'purple')
  assert.equal(flagTone('RED'), 'red')
  assert.equal(flagTone('fluo'), 'slate')
  assert.equal(flagTone(null), 'slate')
})
