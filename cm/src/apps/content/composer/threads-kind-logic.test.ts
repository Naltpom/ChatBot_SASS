import { test } from 'node:test'
import assert from 'node:assert/strict'
import { threadsKindLimits } from '../../../core/apps/content/composer/threads-kinds.ts'
import {
  addChoice, addSuite, canAddChoice, canAddSuite, emptyThreadsKind, moveSuite, removeChoice, removeSuite, setChoice,
  setSuite, threadsKindFromOptions, threadsKindMessages, threadsKindPatch, threadsKindRecap, threadsKindTargetOptions,
  type Tr,
} from './threads-kind-logic.ts'

const limits = threadsKindLimits(null)
// Traduction factice : remplace les {variables}, pour lire les messages tels qu'affichés en français.
const tr: Tr = (fr, vars) => fr.replaceAll(/\{(\w+)\}/g, (m, k) => (vars && k in vars ? String(vars[k]) : m))
const num = (n: number) => String(n)
const value = (patch: Partial<ReturnType<typeof emptyThreadsKind>>) => ({ ...emptyThreadsKind(limits), ...patch })

test('saisie vide : deux choix, un texte long vide, une suite', () => {
  assert.deepEqual(emptyThreadsKind(limits), { choices: ['', ''], longText: '', suites: [''] })
})

test('ajout de choix bloqué au maximum de la config, retrait bloqué au minimum', () => {
  let v = emptyThreadsKind(limits)
  v = addChoice(addChoice(v, limits), limits)
  assert.equal(v.choices.length, 4)
  assert.equal(canAddChoice(v, limits), false)
  assert.equal(addChoice(v, limits), v)
  const three = threadsKindLimits({ threads_poll_choices_max: 3 })
  assert.equal(addChoice(addChoice(emptyThreadsKind(three), three), three).choices.length, 3)
  const two = setChoice(setChoice(emptyThreadsKind(limits), 0, 'Oui'), 1, 'Non')
  assert.deepEqual(removeChoice(two, 0, limits).choices, ['Oui', 'Non'])
  assert.deepEqual(removeChoice(addChoice(two, limits), 0, limits).choices, ['Non', ''])
})

test('suites : ajout jusqu’au maximum, retrait sauf la dernière, déplacement borné', () => {
  let v = emptyThreadsKind(limits)
  for (let i = 0; i < 12; i++) v = addSuite(v, limits)
  assert.equal(v.suites.length, 10)
  assert.equal(canAddSuite(v, limits), false)
  const one = emptyThreadsKind(limits)
  assert.equal(removeSuite(one, 0), one)
  const abc = value({ suites: ['a', 'b', 'c'] })
  assert.deepEqual(removeSuite(abc, 1).suites, ['a', 'c'])
  assert.deepEqual(moveSuite(abc, 1, -1).suites, ['b', 'a', 'c'])
  assert.deepEqual(moveSuite(abc, 1, 1).suites, ['a', 'c', 'b'])
  assert.equal(moveSuite(abc, 0, -1), abc)
  assert.equal(moveSuite(abc, 2, 1), abc)
  assert.deepEqual(setSuite(abc, 2, 'z').suites, ['a', 'b', 'z'])
})

test('options d’une cible Threads : choix sans espaces de bord, texte long, suites', () => {
  const v = value({ choices: ['  Oui ', 'Non\n'], longText: '  Long  ', suites: [' un ', 'deux'] })
  assert.deepEqual(threadsKindTargetOptions('threads', 'poll', 'Question ?', v), { poll_choices: ['Oui', 'Non'] })
  assert.deepEqual(threadsKindTargetOptions('threads', 'long_text', 'Texte', v), { long_text: 'Long' })
  assert.deepEqual(threadsKindTargetOptions('threads', 'thread', 'Premier', v), { thread: ['un', 'deux'] })
})

test('aucune option de nature hors Threads ni pour une autre nature (vidéo après sondage)', () => {
  const v = value({ choices: ['Oui', 'Non'], longText: 'Long', suites: ['un'] })
  assert.deepEqual(threadsKindTargetOptions('facebook', 'poll', 'Question ?', v), {})
  assert.deepEqual(threadsKindTargetOptions('linkedin', 'poll', ' Question ? ', v), { poll_question: 'Question ?', poll_choices: ['Oui', 'Non'] })
  assert.deepEqual(threadsKindTargetOptions('linkedin', 'text', 'Question ?', v), {})
  for (const kind of ['video', 'image', 'text', 'carousel'] as const) assert.deepEqual(threadsKindTargetOptions('threads', kind, 'x', v), {})
})

test('deux comptes Threads : mêmes options', () => {
  const v = value({ choices: ['Oui', 'Non', 'Peut-être'] })
  assert.deepEqual(threadsKindTargetOptions('threads', 'poll', 'Q', v), threadsKindTargetOptions('threads', 'poll', 'Q', v))
})

test('récapitulatif : choix et suites numérotés, extrait et longueur du texte long', () => {
  assert.deepEqual(threadsKindRecap('poll', value({ choices: ['Oui', 'Non'] }), limits, tr, num),
    [['Choix 1', 'Oui'], ['Choix 2', 'Non']])
  assert.deepEqual(threadsKindRecap('long_text', value({ longText: 'Un  texte\nlong' }), limits, tr, num),
    [['Texte long', 'Un texte long'], ['Longueur du texte long', '14 / 10000']])
  assert.deepEqual(threadsKindRecap('thread', value({ suites: ['un', ' '] }), limits, tr, num),
    [['Suite 1', 'un'], ['Suite 2', '—']])
  assert.deepEqual(threadsKindRecap('video', value({}), limits, tr, num), [])
})

test('messages bloquants traduits', () => {
  const msgs = (kind: 'poll' | 'long_text' | 'thread', text: string, patch: Partial<ReturnType<typeof emptyThreadsKind>>) =>
    threadsKindMessages(kind, text, value(patch), limits, tr)
  assert.deepEqual(msgs('poll', 'Q ?', { choices: ['Oui', 'Non'] }), [])
  assert.ok(msgs('poll', '  ', { choices: ['Oui', 'Non'] }).includes('Écrivez la question du sondage.'))
  assert.ok(msgs('poll', 'Q', { choices: ['x'.repeat(26), 'Non'] })
    .includes('Le choix 1 est trop long (25 octets au plus : é, à comptent 2, ’ 3, un emoji 4 ou plus).'))
  assert.ok(msgs('poll', 'Q', { choices: ['Oui'] }).includes('Un sondage compte de 2 à 4 choix.'))
  assert.ok(msgs('poll', 'Q', { choices: ['Oui', ''] }).includes('Le choix 2 est vide.'))
  assert.ok(msgs('long_text', 'T', { longText: 'x'.repeat(10_001) })
    .includes('Texte long trop long (10000 caractères au plus, un emoji compte pour plusieurs).'))
  assert.ok(msgs('long_text', 'T', { longText: '' }).includes('Écrivez le texte long.'))
  assert.ok(msgs('thread', 'P', { suites: ['x'.repeat(501)] })
    .includes('La suite 1 est trop longue (500 caractères au plus, un emoji compte pour plusieurs).'))
  const links = Array.from({ length: 6 }, (_, i) => `https://e.fr/${i}`).join(' ')
  assert.ok(msgs('thread', 'P', { suites: ['ok', links] }).includes('La suite 2 contient plus de 5 liens.'))
  assert.ok(msgs('thread', '', { suites: ['ok'] }).includes('Écrivez le premier post du fil.'))
  assert.deepEqual(threadsKindMessages('video', '', value({}), limits, tr), [])
})

test('messages bloquants : nombres écrits dans la langue de l’interface', () => {
  const fr = new Intl.NumberFormat('fr-FR'), en = new Intl.NumberFormat('en-US')
  const long = value({ longText: 'x'.repeat(10_001) })
  assert.deepEqual(threadsKindMessages('long_text', 'T', long, limits, tr, n => fr.format(n)),
    [`Texte long trop long (${fr.format(10_000)} caractères au plus, un emoji compte pour plusieurs).`])
  assert.match(fr.format(10_000), /^10\s000$/u)
  const enTr: Tr = (key, vars) => tr(key === 'Texte long trop long ({max} caractères au plus, un emoji compte pour plusieurs).'
    ? 'Long text too long ({max} characters max, an emoji counts as several).' : key, vars)
  assert.deepEqual(threadsKindMessages('long_text', 'T', long, limits, enTr, n => en.format(n)),
    ['Long text too long (10,000 characters max, an emoji counts as several).'])
  assert.deepEqual(threadsKindMessages('poll', 'Q', value({ choices: ['Oui'] }), limits, tr, n => `«${n}»`),
    ['Un sondage compte de «2» à «4» choix.'])
})

test('modification : saisie relue depuis les options des trois natures', () => {
  assert.deepEqual(threadsKindFromOptions({ text: 'Q', poll_choices: ['Oui', 'Non', 'Bof'] }, limits).choices, ['Oui', 'Non', 'Bof'])
  assert.equal(threadsKindFromOptions({ long_text: 'Long' }, limits).longText, 'Long')
  assert.deepEqual(threadsKindFromOptions({ thread: ['un', 'deux'] }, limits).suites, ['un', 'deux'])
})

test('modification : options absentes ou mal formées, saisie vide de la nature', () => {
  assert.deepEqual(threadsKindFromOptions(null, limits), emptyThreadsKind(limits))
  assert.deepEqual(threadsKindFromOptions({ poll_choices: 'Oui', thread: [], long_text: 3 }, limits), emptyThreadsKind(limits))
  assert.deepEqual(threadsKindFromOptions({ poll_choices: ['Oui', 2, 'Non'] }, limits).choices, ['Oui', 'Non'])
})

test('modification : corps PATCH avec le texte et la seule option de la nature', () => {
  const v = value({ choices: [' Oui', 'Non '], longText: 'Long', suites: ['un'] })
  const at = '2026-12-24T17:30:00.000Z'
  assert.deepEqual(threadsKindPatch('poll', at, 'Q ?', v), { scheduled_at: at, options: { text: 'Q ?', poll_choices: ['Oui', 'Non'] } })
  assert.deepEqual(threadsKindPatch('long_text', at, 'T', v), { scheduled_at: at, options: { text: 'T', long_text: 'Long' } })
  assert.deepEqual(threadsKindPatch('thread', at, 'P', v), { scheduled_at: at, options: { text: 'P', thread: ['un'] } })
})
