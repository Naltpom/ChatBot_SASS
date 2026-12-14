// FICHIER COPIÉ depuis shared/cm-core/socle/keyword-targets.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { PLATFORM_IDS } from './platforms.ts'
import {
  KEYWORD_TEXTS, effectiveTriggers, isKeywordPlatform, keywordAccounts, keywordCapableAccounts, keywordChannels,
  keywordErrorText, keywordGroups, keywordMembers, keywordProblemText, keywordRuleProblem, keywordTextNeeds, keywordTriggers, platformTriggers, ruleTriggers,
  selectionPlatforms, type KeywordTargets,
} from './keyword-targets.ts'

// Réseaux fictifs : le module ne connaît que les capacités annoncées.
const TARGETS: KeywordTargets = {
  accounts: ['both:1', 'pub:2', 'both:3', 'none:4'],
  groups: [10, 11, 12],
  platforms: {
    both: { triggers: ['comment', 'dm'], replies: { comment: ['dm', 'public'], dm: ['dm'] } },
    pub: { triggers: ['comment'], replies: { comment: ['public'] } },
    none: { triggers: [], replies: {} },
    future: { triggers: ['story'], replies: {} },
  },
}
const acc = (platform: string, id: number) => ({ platform, id })
const ACCOUNTS = [acc('both', 1), acc('pub', 2), acc('both', 3), acc('none', 4), acc('both', 5), acc('other', 6)]
const G10 = { id: 10, accounts: [acc('pub', 2), acc('none', 4)] }
const G11 = { id: 11, accounts: [acc('none', 4)] }
const G13 = { id: 13, accounts: [acc('both', 1)] }

test('réponse sans `platforms` : aucun compte ni groupe proposé, aucun déclencheur', () => {
  const old = { accounts: ['both:1'], groups: [10] }
  assert.deepEqual(keywordAccounts(old, ACCOUNTS), [])
  assert.deepEqual(keywordCapableAccounts(old, ACCOUNTS), [])
  assert.deepEqual(keywordGroups(old, [G10]), [])
  assert.deepEqual(keywordTriggers(old, ['both']), [])
  assert.deepEqual(keywordAccounts(null, ACCOUNTS), [])
  assert.equal(keywordRuleProblem(old, { accounts: ['both:1'], groups: [], triggers: ['comment'], messages: ['Salut'] }), 'no_trigger')
})

test('comptes proposés : réseau qui a un déclencheur et compte que je peux viser', () => {
  assert.deepEqual(keywordAccounts(TARGETS, ACCOUNTS), [acc('both', 1), acc('pub', 2), acc('both', 3)])
  assert.deepEqual(keywordCapableAccounts(TARGETS, ACCOUNTS), [acc('both', 1), acc('pub', 2), acc('both', 3), acc('both', 5)])
  assert.equal(isKeywordPlatform(TARGETS, 'none'), false)
  assert.equal(isKeywordPlatform(TARGETS, 'future'), false, 'déclencheur inconnu de ce front : réseau non proposé')
})

test('groupes proposés : groupe que je peux viser, avec un compte sur un réseau à mots-clés', () => {
  assert.deepEqual(keywordGroups(TARGETS, [G10, G11, G13]), [G10])
  assert.deepEqual(keywordMembers(TARGETS, G10), [acc('pub', 2)])
})

test('réseaux d’une sélection : comptes et membres des groupes, sans doublon ni réseau sans mots-clés', () => {
  assert.deepEqual(selectionPlatforms(TARGETS, ['both:1', 'both:3', 'none:4'], [G10]), ['both', 'pub'])
  assert.deepEqual(selectionPlatforms(TARGETS, ['mal-forme'], []), [])
})

test('déclencheurs et canaux par réseau, dans un ordre fixe', () => {
  assert.deepEqual(platformTriggers(TARGETS, 'both'), ['comment', 'dm'])
  assert.deepEqual(keywordTriggers(TARGETS, ['pub']), ['comment'])
  assert.deepEqual(keywordTriggers(TARGETS, ['pub', 'both']), ['comment', 'dm'])
  assert.deepEqual(keywordChannels(TARGETS, 'both', 'comment'), ['dm', 'public'])
  assert.deepEqual(keywordChannels(TARGETS, 'both', 'dm'), ['dm'])
  assert.deepEqual(keywordChannels(TARGETS, 'pub', 'dm'), [], 'déclencheur absent du réseau')
  assert.deepEqual(effectiveTriggers(TARGETS, ['pub'], ['comment', 'dm']), ['comment'])
})

test('déclencheurs d’une règle lue : commentaires par défaut, codes inconnus écartés', () => {
  assert.deepEqual(ruleTriggers(undefined), ['comment'])
  assert.deepEqual(ruleTriggers(['dm', 'story']), ['dm'])
})

test('réseau dont le seul canal est public : réponse publique exigée, message privé facultatif', () => {
  assert.deepEqual(keywordTextNeeds(TARGETS, ['pub'], ['comment']), { channels: { dm: 'unused', public: 'required' }, anyOf: [] })
  assert.deepEqual(keywordTextNeeds(TARGETS, ['pub', 'both'], ['comment']),
    { channels: { dm: 'optional', public: 'required' }, anyOf: [['dm', 'public']] })
  const rule = { accounts: ['pub:2'], groups: [], triggers: ['comment'] }
  assert.equal(keywordRuleProblem(TARGETS, { ...rule, messages: ['Salut'] }), 'public_missing')
  assert.equal(keywordRuleProblem(TARGETS, { ...rule, public_replies: ['@{pseudo} merci !'] }), null)
})

test('réseau à deux canaux : au moins un des deux textes', () => {
  const rule = { accounts: ['both:1'], groups: [], triggers: ['comment'] }
  assert.deepEqual(keywordTextNeeds(TARGETS, ['both'], ['comment']), { channels: { dm: 'optional', public: 'optional' }, anyOf: [['dm', 'public']] })
  assert.equal(keywordRuleProblem(TARGETS, { ...rule, messages: ['  '], public_replies: [''] }), 'text_missing')
  assert.equal(keywordRuleProblem(TARGETS, { ...rule, messages: ['Salut'] }), null)
  assert.equal(keywordRuleProblem(TARGETS, { ...rule, public_replies: ['Regarde tes messages'] }), null)
})

test('message privé reçu choisi : message privé exigé', () => {
  const rule = { accounts: ['both:1'], groups: [], triggers: ['comment', 'dm'] }
  assert.equal(keywordTextNeeds(TARGETS, ['both'], rule.triggers).channels.dm, 'required')
  assert.equal(keywordRuleProblem(TARGETS, { ...rule, public_replies: ['Regarde tes messages'] }), 'dm_missing')
  assert.equal(keywordRuleProblem(TARGETS, { ...rule, messages: ['Salut'] }), null)
})

test('ce qui est exigé pour enregistrer : une cible, puis un déclencheur possible', () => {
  assert.equal(keywordRuleProblem(TARGETS, { accounts: [], groups: [], triggers: ['comment'], messages: ['Salut'] }), 'no_target')
  assert.equal(keywordRuleProblem(TARGETS, { accounts: ['pub:2'], groups: [], triggers: ['dm'], messages: ['Salut'] }), 'no_trigger')
  assert.equal(keywordRuleProblem(TARGETS, { accounts: ['none:4'], groups: [], triggers: ['comment'], messages: ['Salut'] }), 'no_trigger')
  assert.equal(keywordRuleProblem(TARGETS, { accounts: [], groups: [G10], triggers: ['comment'], public_replies: ['Merci'] }), null)
})

test('aucun nom de réseau dans le module', () => {
  const src = readFileSync(new URL('./keyword-targets.ts', import.meta.url), 'utf8').toLowerCase()
  for (const p of PLATFORM_IDS) assert.ok(!new RegExp(`\\b${p}\\b`).test(src), p)
})

test('textes d’erreur : codes du moteur traduits, message de la plateforme tel quel', () => {
  const t = (k: string) => `«${k}»`
  assert.equal(keywordErrorText('quota', t), '«plafond d’envois atteint»')
  assert.equal(keywordErrorText('Message refusé par Meta', t), 'Message refusé par Meta')
  assert.equal(keywordErrorText('toString', t), 'toString')
  assert.equal(keywordProblemText('no_target', t), '«Choisissez les comptes ou les groupes où ce mot-clé s’applique.»')
  assert.ok(KEYWORD_TEXTS.includes('Écrivez la réponse publique.'))
})

test('messages privés reçus : « Auto » exigé, et un message sans pseudo ni référence', () => {
  const rule = { accounts: ['both:1'], groups: [], triggers: ['comment', 'dm'], messages: ['Salut {pseudo}'], auto: true }
  assert.equal(keywordRuleProblem(TARGETS, rule), 'dm_plain_missing')
  assert.equal(keywordRuleProblem(TARGETS, { ...rule, messages: ['Salut {pseudo}', 'Voici le lien'] }), null)
  assert.equal(keywordRuleProblem(TARGETS, { ...rule, messages: ['Voici le lien'], auto: false }), 'dm_needs_auto')
  assert.equal(keywordRuleProblem(TARGETS, { ...rule, triggers: ['comment'] }), null)
})
