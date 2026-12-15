// FICHIER COPIÉ depuis shared/cm-core/apps/content/composer/threads-kinds.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  THREADS_KIND_PROBLEM_TEXT, THREADS_KIND_TEXTS, THREADS_POLL_CHOICE_COUNTER, THREADS_TEXT_KINDS, threadsKindDetails, threadsKindLimits, threadsKindOptions, threadsKindProblemParams,
  threadsKindProblems, threadsPollChoiceLength, type ThreadsKindInput,
} from './threads-kinds.ts'
import type { PostKind } from '../../../socle/platforms.ts'

const limits = threadsKindLimits(null)
const input = (extra: Partial<ThreadsKindInput> = {}): ThreadsKindInput =>
  ({ text: 'Question ?', choices: ['Oui', 'Non'], longText: 'Texte long', suites: ['Suite'], ...extra })
const codes = (kind: PostKind, extra: Partial<ThreadsKindInput> = {}, l = limits) =>
  threadsKindProblems(kind, input(extra), l).map(p => p.index === undefined ? p.code : `${p.code}:${p.index}`)
const links = (n: number, prefix = 'a') => Array.from({ length: n }, (_, i) => `https://${prefix}${i}.fr`).join(' ')

test('limites : repli sur les valeurs de l\'API, la config passe avant', () => {
  assert.deepEqual(limits, { text: 500, pollChoicesMin: 2, pollChoicesMax: 4, pollChoice: 25, longText: 10_000, thread: 10, links: 5 })
  assert.deepEqual(threadsKindLimits(undefined), limits)
  const l = threadsKindLimits({ threads_poll_choices_max: 3, threads_text_max: 400, threads_long_text_max: 8000, threads_thread_max: 6 })
  assert.deepEqual(l, { ...limits, pollChoicesMax: 3, text: 400, longText: 8000, thread: 6 })
  assert.deepEqual(codes('poll', { choices: ['a', 'b', 'c', 'd'] }, l), ['poll_choice_count'])
  assert.deepEqual(codes('poll', { choices: ['a', 'b', 'c'] }, l), [])
})

test('natures texte de Threads', () => {
  assert.deepEqual(THREADS_TEXT_KINDS, ['poll', 'long_text', 'thread'])
  assert.deepEqual(codes('video', { text: '' }), [])
  assert.deepEqual(codes('text', { text: links(6) }), [])
})

test('sondage : nombre, contenu et longueur des choix, question', () => {
  assert.deepEqual(codes('poll', { choices: ['a'] }), ['poll_choice_count'])
  assert.deepEqual(codes('poll', { choices: ['a', 'b'] }), [])
  assert.deepEqual(codes('poll', { choices: ['a', 'b', 'c', 'd'] }), [])
  assert.deepEqual(codes('poll', { choices: ['a', 'b', 'c', 'd', 'e'] }), ['poll_choice_count'])
  assert.deepEqual(codes('poll', { choices: ['a', '  '] }), ['poll_choice_empty:1'])
  assert.deepEqual(codes('poll', { choices: ['x'.repeat(25), 'b'] }), [])
  assert.deepEqual(codes('poll', { choices: ['a', 'x'.repeat(26)] }), ['poll_choice_too_long:1'])
  // 7 emojis comptent 28 comme pour l'API, au-delà des 25 caractères d'un choix.
  assert.deepEqual(codes('poll', { choices: ['😀'.repeat(7), 'b'] }), ['poll_choice_too_long:0'])
  assert.deepEqual(codes('poll', { choices: [`${'😀'.repeat(6)}x`, 'b'] }), [])
  assert.deepEqual(codes('poll', { text: ' ' }), ['question_empty'])
  assert.deepEqual(codes('poll', { text: 'x'.repeat(501) }), ['question_too_long'])
  assert.deepEqual(codes('poll', { text: links(6) }), ['text_links'])
  // Comme l'API : texte mesuré tel quel, choix mesurés sans leurs blancs de bord.
  assert.deepEqual(codes('poll', { text: `  ${'x'.repeat(500)}  `, choices: [` ${'x'.repeat(25)} `, 'b'] }), ['question_too_long'])
  assert.deepEqual(codes('poll', { text: `  ${'x'.repeat(496)}  ` }), [])
})

test('texte long : longueur, texte affiché, liens comptés avec le texte', () => {
  assert.deepEqual(codes('long_text', { longText: 'x'.repeat(10_000) }), [])
  assert.deepEqual(codes('long_text', { longText: 'x'.repeat(10_001) }), ['long_text_too_long'])
  assert.deepEqual(codes('long_text', { longText: '  ' }), ['long_text_empty'])
  assert.deepEqual(codes('long_text', { text: '' }), ['text_empty'])
  assert.deepEqual(codes('long_text', { text: 'x'.repeat(501) }), ['text_too_long'])
  assert.deepEqual(codes('long_text', { text: links(3), longText: links(3, 'b') }), ['text_long_text_links'])
  assert.deepEqual(codes('long_text', { text: links(3), longText: links(3) }), [])
  assert.deepEqual(codes('long_text', { text: links(3), longText: `${links(2, 'b')} https://a0.fr` }), [])
})

test('fil : nombre et longueur des suites, liens par suite, premier post', () => {
  assert.deepEqual(codes('thread', { suites: [] }), ['thread_count'])
  assert.deepEqual(codes('thread', { suites: ['a'] }), [])
  assert.deepEqual(codes('thread', { suites: Array(10).fill('a') }), [])
  assert.deepEqual(codes('thread', { suites: Array(11).fill('a') }), ['thread_count'])
  assert.deepEqual(codes('thread', { suites: ['x'.repeat(500)] }), [])
  assert.deepEqual(codes('thread', { suites: ['a', 'x'.repeat(501)] }), ['thread_reply_too_long:1'])
  assert.deepEqual(codes('thread', { suites: ['a', ' '] }), ['thread_reply_empty:1'])
  assert.deepEqual(codes('thread', { suites: [links(6)] }), ['thread_reply_links:0'])
  assert.deepEqual(codes('thread', { suites: [Array(6).fill('https://a.fr').join(' ')] }), [])
  // Limite par suite, pas sur le fil entier.
  assert.deepEqual(codes('thread', { suites: [links(5), links(5, 'b')] }), [])
  assert.deepEqual(codes('thread', { text: '' }), ['first_post_empty'])
  assert.deepEqual(codes('thread', { text: 'x'.repeat(501) }), ['first_post_too_long'])
  assert.deepEqual(codes('thread', { text: links(6) }), ['text_links'])
})

test('lien joint et texte alternatif refusés sur les trois natures', () => {
  for (const kind of THREADS_TEXT_KINDS) {
    assert.deepEqual(codes(kind, { link: 'https://a.fr' }), ['link_refused'])
    assert.deepEqual(codes(kind, { altText: 'Photo' }), ['alt_text_refused'])
    assert.deepEqual(codes(kind, { link: ' ', altText: '\u0085' }), [])
  }
  assert.deepEqual(codes('text', { link: 'https://a.fr', altText: 'Photo' }), [])
  // Le lien joint compte avec les liens du texte, une seule fois s'il y figure déjà.
  assert.deepEqual(codes('poll', { text: links(5), link: 'https://z.fr' }), ['text_links', 'link_refused'])
  assert.deepEqual(codes('poll', { text: links(5), link: 'https://a0.fr' }), ['link_refused'])
  assert.deepEqual(codes('long_text', { text: links(2), longText: links(3, 'b'), link: 'https://z.fr' }), ['text_long_text_links', 'link_refused'])
})

test('blancs comme str.isspace de Python', () => {
  assert.deepEqual(codes('poll', { text: '\u001c\u0085' }), ['question_empty'])
  assert.deepEqual(codes('poll', { text: '\ufeff' }), [])
  assert.deepEqual(codes('poll', { choices: ['a', '\u001f'] }), ['poll_choice_empty:1'])
  assert.deepEqual(codes('poll', { choices: ['a', '\ufeff'] }), [])
  assert.deepEqual(codes('long_text', { longText: '\u0085' }), ['long_text_empty'])
  assert.deepEqual(codes('thread', { suites: ['\u001e'] }), ['thread_reply_empty:0'])
  assert.deepEqual(codes('poll', { text: links(6).replaceAll(' ', '\u001c') }), ['text_links'])
  assert.deepEqual(codes('poll', { text: links(6).replaceAll(' ', '\ufeff') }), [])
  const x = input({ choices: ['\u0085Oui\u001c', '\ufeffNon'], longText: '\u001dLong', suites: ['Un\u0085'] })
  assert.deepEqual(threadsKindOptions('poll', x), { poll_choices: ['Oui', '\ufeffNon'] })
  assert.deepEqual(threadsKindOptions('long_text', x), { long_text: 'Long' })
  assert.deepEqual(threadsKindOptions('thread', x), { thread: ['Un'] })
})

test('sondage : choix comptés en octets UTF-8, comme Threads', () => {
  assert.equal(threadsPollChoiceLength('L’homme au petit chapeau'), 26)
  assert.equal(threadsPollChoiceLength('Café'), 5)
  assert.equal(threadsPollChoiceLength('😀'), 4)
  assert.deepEqual(codes('poll', { choices: ['L’homme au petit chapeau', 'b'] }), ['poll_choice_too_long:0'])
  assert.deepEqual(codes('poll', { choices: ['L\'homme au petit chapeau', 'b'] }), [])
  assert.deepEqual(codes('poll', { choices: ['a'.repeat(25), 'b'] }), [])
  assert.deepEqual(codes('poll', { choices: ['é'.repeat(13), 'b'] }), ['poll_choice_too_long:0'])
  assert.deepEqual(codes('poll', { choices: ['é'.repeat(12) + 'a', 'b'] }), [])
})

test('problèmes : ordre des contrôles de l\'API', () => {
  assert.deepEqual(codes('thread', { text: links(6), suites: ['', links(6)] }), ['thread_reply_links:1', 'text_links', 'thread_reply_empty:0'])
  assert.deepEqual(codes('poll', { text: '', choices: ['', 'x'.repeat(26), 'c', 'd', 'e'] }),
    ['poll_choice_count', 'poll_choice_empty:0', 'poll_choice_too_long:1', 'question_empty'])
})

test('textes et valeurs des problèmes', () => {
  for (const s of Object.values(THREADS_KIND_PROBLEM_TEXT)) assert.ok(s.endsWith('.'))
  assert.deepEqual(THREADS_KIND_TEXTS, [...Object.values(THREADS_KIND_PROBLEM_TEXT), THREADS_POLL_CHOICE_COUNTER])
  assert.deepEqual(threadsKindProblemParams({ code: 'link_refused' }, limits), {})
  assert.deepEqual(threadsKindProblemParams({ code: 'poll_choice_too_long', index: 1 }, limits), { n: 2, max: 25 })
  assert.deepEqual(threadsKindProblemParams({ code: 'poll_choice_count' }, limits), { min: 2, max: 4 })
  assert.deepEqual(threadsKindProblemParams({ code: 'thread_reply_links', index: 0 }, limits), { n: 1, max: 5 })
  assert.deepEqual(threadsKindProblemParams({ code: 'long_text_too_long' }, limits), { max: 10_000 })
  assert.deepEqual(threadsKindProblemParams({ code: 'thread_count' }, limits), { max: 10 })
  assert.deepEqual(threadsKindProblemParams({ code: 'thread_reply_empty', index: 2 }, limits), { n: 3 })
  assert.deepEqual(threadsKindProblemParams({ code: 'question_empty' }, limits), {})
})

test('options : seulement celles de la nature, espaces de bord retirés', () => {
  const x = input({ choices: [' Oui ', 'Non '], longText: ' Long ', suites: [' Un', 'Deux '] })
  assert.deepEqual(threadsKindOptions('poll', x), { poll_choices: ['Oui', 'Non'] })
  assert.deepEqual(threadsKindOptions('long_text', x), { long_text: 'Long' })
  assert.deepEqual(threadsKindOptions('thread', x), { thread: ['Un', 'Deux'] })
  assert.deepEqual(threadsKindOptions('video', x), {})
  assert.deepEqual(threadsKindOptions('text', x), {})
})

test('fiche : choix, extrait et longueur du texte long, nombre de suites', () => {
  assert.deepEqual(threadsKindDetails({ text: 'Q', poll_choices: ['Oui', 'Non'] }), { choices: ['Oui', 'Non'] })
  assert.deepEqual(threadsKindDetails({ long_text: 'Un  texte\nlong 😀' }), { longText: { excerpt: 'Un texte long 😀', length: 19, max: 10_000 } })
  assert.equal(threadsKindDetails({ long_text: 'x'.repeat(200) }).longText?.excerpt?.length, 140)
  assert.equal(threadsKindDetails({ long_text: 'Fin #chat #cm ' }).longText?.excerpt, 'Fin #chat #cm')
  assert.equal(threadsKindDetails({ long_text: ' \u0085 ' }).longText?.excerpt, null)
  assert.deepEqual(threadsKindDetails({ thread: ['a', 'b', 'c'] }), { suites: 3 })
  assert.deepEqual(threadsKindDetails({ text: 'Vidéo' }), {})
  assert.deepEqual(threadsKindDetails(null), {})
  assert.deepEqual(threadsKindDetails({ long_text: 'abc' }, threadsKindLimits({ threads_long_text_max: 5000 })).longText?.max, 5000)
})
