import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  addChoice, addSuite, emptyThreadsKind, moveSuite, readThreadsKindDraft, removeChoice, removeSuite, setChoice, setLongText, setSuite,
  threadsKindFromOptions, threadsKindHasContent, threadsKindLimits, threadsKindPatch, threadsKindProblemTexts, threadsKindRecap,
  threadsKindTargetOptions, withoutOwnText,
} from './threads-kind.ts'
import { threadsKindEditOf } from './sheet.ts'
import type { ThreadsOpts } from '../../../lib/platforms.ts'

const limits = threadsKindLimits(null)

test('saisie de départ : deux choix vides, une suite vide', () => {
  assert.deepEqual(emptyThreadsKind(limits), { choices: ['', ''], longText: '', suites: [''] })
  assert.equal(emptyThreadsKind(threadsKindLimits({ threads_poll_choices_max: 3 })).choices.length, 2)
})

test('choix : ajout bloqué au maximum, retrait bloqué au minimum', () => {
  let s = emptyThreadsKind(limits)
  s = addChoice(addChoice(s, limits), limits)
  assert.equal(s.choices.length, 4)
  assert.equal(addChoice(s, limits), s)
  const three = threadsKindLimits({ threads_poll_choices_max: 3 })
  assert.equal(addChoice(addChoice(emptyThreadsKind(three), three), three).choices.length, 3)
  s = setChoice(s, 1, 'B')
  assert.deepEqual(removeChoice(s, 0, limits).choices, ['B', '', ''])
  const two = emptyThreadsKind(limits)
  assert.equal(removeChoice(two, 0, limits), two)
})

test('suites : ajout jusqu’à la limite, retrait, déplacement', () => {
  let s = emptyThreadsKind(limits)
  for (let i = 0; i < 12; i++) s = addSuite(s, limits)
  assert.equal(s.suites.length, 10)
  s = { ...s, suites: ['a', 'b', 'c'] }
  assert.deepEqual(moveSuite(s, 0, 1).suites, ['b', 'a', 'c'])
  assert.deepEqual(moveSuite(s, 2, -1).suites, ['a', 'c', 'b'])
  assert.equal(moveSuite(s, 0, -1), s)
  assert.equal(moveSuite(s, 2, 1), s)
  assert.deepEqual(removeSuite(s, 1).suites, ['a', 'c'])
  const one = setSuite(emptyThreadsKind(limits), 0, 'x')
  assert.equal(removeSuite(one, 0), one)
  assert.equal(setLongText(one, 'long').longText, 'long')
})

test('problèmes en français, valeurs remplies', () => {
  const s = emptyThreadsKind(limits)
  assert.ok(threadsKindProblemTexts('poll', '', { ...s, choices: ['a', 'b'] }, limits).includes('Écrivez la question du sondage.'))
  assert.deepEqual(threadsKindProblemTexts('poll', 'Q ?', { ...s, choices: ['a', ''] }, limits), ['Le choix 2 est vide.'])
  assert.deepEqual(threadsKindProblemTexts('poll', 'Q ?', { ...s, choices: ['a', 'x'.repeat(26)] }, limits),
    ['Le choix 2 est trop long (25 octets au plus : é, à comptent 2, ’ 3, un emoji 4 ou plus).'])
  assert.deepEqual(threadsKindProblemTexts('poll', 'Q ?', { ...s, choices: ['a'] }, limits), ['Un sondage compte de 2 à 4 choix.'])
  assert.deepEqual(threadsKindProblemTexts('poll', 'Q ?', { ...s, choices: ['a', 'b'] }, limits), [])
  assert.deepEqual(threadsKindProblemTexts('long_text', 'Titre', s, limits), ['Écrivez le texte long.'])
  assert.deepEqual(threadsKindProblemTexts('long_text', 'Titre', { ...s, longText: 'x'.repeat(10_001) }, limits),
    ['Texte long trop long (10000 caractères au plus, un emoji compte pour plusieurs).'])
  assert.deepEqual(threadsKindProblemTexts('thread', 'Premier', { ...s, suites: ['x'.repeat(501)] }, limits),
    ['La suite 1 est trop longue (500 caractères au plus, un emoji compte pour plusieurs).'])
  const links = Array.from({ length: 6 }, (_, i) => `https://e.fr/${i}`).join(' ')
  assert.deepEqual(threadsKindProblemTexts('thread', 'Premier', { ...s, suites: ['ok', links] }, limits), ['La suite 2 contient plus de 5 liens.'])
  assert.deepEqual(threadsKindProblemTexts('thread', ' ', { ...s, suites: ['ok'] }, limits), ['Écrivez le premier post du fil.'])
  assert.deepEqual(threadsKindProblemTexts('thread', 'Premier', s, limits), ['La suite 1 est vide.'])
  assert.deepEqual(threadsKindProblemTexts('video', '', s, limits), [])
})

test('problèmes : nombres écrits dans la langue de l’app', () => {
  const s = { ...emptyThreadsKind(limits), longText: 'x'.repeat(10_001) }
  const fr = new Intl.NumberFormat('fr-FR'), en = new Intl.NumberFormat('en-US')
  assert.deepEqual(threadsKindProblemTexts('long_text', 'Titre', s, limits, n => fr.format(n)),
    [`Texte long trop long (${fr.format(10_000)} caractères au plus, un emoji compte pour plusieurs).`])
  assert.match(fr.format(10_000), /^10\s000$/u)
  assert.deepEqual(threadsKindProblemTexts('long_text', 'Titre', s, limits, n => en.format(n)),
    ['Texte long trop long (10,000 caractères au plus, un emoji compte pour plusieurs).'])
  assert.deepEqual(threadsKindProblemTexts('poll', 'Q ?', { ...s, choices: ['a'] }, limits, n => `«${n}»`), ['Un sondage compte de «2» à «4» choix.'])
})

test('options de cible : Threads seulement, celles de la nature seulement', () => {
  const s = { choices: [' Oui ', 'Non'], longText: ' Long ', suites: [' a ', 'b'] }
  assert.deepEqual(threadsKindTargetOptions('threads', 'poll', s), { poll_choices: ['Oui', 'Non'] })
  assert.deepEqual(threadsKindTargetOptions('linkedin', 'poll', s, ' Q ? '), { poll_question: 'Q ?', poll_choices: ['Oui', 'Non'] })
  assert.deepEqual(threadsKindTargetOptions('linkedin', 'text', s, 'Q ?'), {})
  assert.deepEqual(threadsKindTargetOptions('threads', 'long_text', s), { long_text: 'Long' })
  assert.deepEqual(threadsKindTargetOptions('threads', 'thread', s), { thread: ['a', 'b'] })
  assert.deepEqual(threadsKindTargetOptions('facebook', 'poll', s), {})
  assert.deepEqual(threadsKindTargetOptions('threads', 'video', s), {})
  assert.deepEqual(threadsKindTargetOptions('threads', 'poll', undefined), {})
  const o: ThreadsOpts = { text: 'propre', replyControl: 'everyone', topicTag: '', link: 'https://e.fr' }
  assert.deepEqual(withoutOwnText('threads', o, 'poll'), { ...o, text: '', link: '' })
  assert.equal(withoutOwnText('threads', o, 'text'), o)
})

test('récapitulatif : nature, question, choix numérotés, texte long, suites', () => {
  const rows: [string, string][] = [['Texte', 'Quel morceau ?'], ['Qui peut répondre', 'Tout le monde']]
  const s = { choices: ['Clair de lune', ' Nocturne '], longText: 'Un  texte\nlong', suites: ['un', 'deux'] }
  assert.deepEqual(threadsKindRecap('poll', rows, s), [
    ['Nature', 'Sondage'], ['Question', 'Quel morceau ?'], ['Qui peut répondre', 'Tout le monde'], ['Choix du sondage', '1. Clair de lune · 2. Nocturne'],
  ])
  assert.deepEqual(threadsKindRecap('long_text', rows, s).slice(-2), [['Texte long', 'Un texte long'], ['Longueur du texte long', `14 / ${new Intl.NumberFormat('fr-FR').format(10_000)}`]])
  assert.deepEqual(threadsKindRecap('thread', rows, s).at(-1), ['Suites du fil', '1. un\n2. deux'])
  assert.equal(threadsKindRecap('thread', rows, s)[1][0], 'Premier post')
  const en = new Intl.NumberFormat('en-US')
  assert.deepEqual(threadsKindRecap('long_text', rows, { ...s, longText: 'x'.repeat(1234) }, limits, n => en.format(n)).at(-1),
    ['Longueur du texte long', '1,234 / 10,000'])
})

test('brouillon local : saisie écrite puis relue, valeur mal formée ignorée', () => {
  const s = { choices: ['a', 'b', 'c'], longText: 'long', suites: ['x', 'y'] }
  assert.deepEqual(readThreadsKindDraft(JSON.parse(JSON.stringify(s))), s)
  assert.deepEqual(readThreadsKindDraft(undefined), emptyThreadsKind(limits))
  assert.deepEqual(readThreadsKindDraft({ choices: [1, 2], longText: 3, suites: [] }), emptyThreadsKind(limits))
  assert.equal(threadsKindHasContent(s), true)
  assert.equal(threadsKindHasContent(emptyThreadsKind(limits)), false)
  assert.equal(threadsKindHasContent(undefined), false)
})

test('modification au planning : cible concernée, saisie relue, corps du PATCH', () => {
  assert.equal(threadsKindEditOf({ platform: 'threads', status: 'SCHEDULED' }, 'poll'), 'poll')
  assert.equal(threadsKindEditOf({ platform: 'threads', status: 'DRAFT' }, 'poll'), 'poll')
  assert.equal(threadsKindEditOf({ platform: 'threads', status: 'PUBLISHED' }, 'poll'), null)
  assert.equal(threadsKindEditOf({ platform: 'threads', status: 'FAILED' }, 'thread'), null)
  assert.equal(threadsKindEditOf({ platform: 'threads', status: 'PUBLISHING' }, 'long_text'), null)
  assert.equal(threadsKindEditOf({ platform: 'threads', status: 'SCHEDULED' }, 'text'), null)
  assert.equal(threadsKindEditOf({ platform: 'threads', status: 'SCHEDULED' }, null), null)
  assert.equal(threadsKindEditOf({ platform: 'facebook', status: 'SCHEDULED' }, 'poll'), null)

  assert.deepEqual(threadsKindFromOptions({ text: 'Q ?', poll_choices: ['a', 'b', 'c'] }).choices, ['a', 'b', 'c'])
  assert.equal(threadsKindFromOptions({ long_text: 'Long' }).longText, 'Long')
  assert.deepEqual(threadsKindFromOptions({ thread: ['un', 'deux'] }).suites, ['un', 'deux'])
  assert.deepEqual(threadsKindFromOptions(null), emptyThreadsKind(limits))
  assert.deepEqual(threadsKindFromOptions({ poll_choices: 'a' }).choices, ['', ''])

  const when = new Date('2026-12-24T17:30:00Z')
  const s = { choices: [' a ', 'b'], longText: 'L', suites: ['x'] }
  assert.deepEqual(threadsKindPatch('poll', when, 'Q ?', s), { scheduled_at: '2026-12-24T17:30:00.000Z', options: { text: 'Q ?', poll_choices: ['a', 'b'] } })
  assert.deepEqual(threadsKindPatch('long_text', when, 'T', s).options, { text: 'T', long_text: 'L' })
  assert.deepEqual(threadsKindPatch('thread', when, 'P', s).options, { text: 'P', thread: ['x'] })
  assert.deepEqual(threadsKindPatch('poll', null, 'Q ?', s), { options: { text: 'Q ?', poll_choices: ['a', 'b'] } })
})
