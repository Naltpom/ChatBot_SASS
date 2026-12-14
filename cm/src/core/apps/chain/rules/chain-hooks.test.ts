// FICHIER COPIÉ depuis shared/cm-core/apps/chain/rules/chain-hooks.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  CHAIN_HOOK_TEXTS, HOOK_BODY_MAX, HOOK_TOLERANCE_S, HOOK_TRIGGER, chainRuleHookCallsPath, chainRuleHookPath, chainRuleHookRotatePath,
  SECRET_VALUE_MAX, SECRET_VALUE_MIN, chainSecretPath, chainSecretsPath, hookPublicPath, hookUrl, secretNameError, secretValueError,
  tokenUrl,
} from './chain-hooks.ts'

test('chemins de l’API des webhooks et des secrets', () => {
  assert.equal(chainRuleHookPath(7), '/api/cm/chain/rules/7/hook')
  assert.equal(chainRuleHookRotatePath(7), '/api/cm/chain/rules/7/hook/rotate')
  assert.equal(chainRuleHookCallsPath(7), '/api/cm/chain/rules/7/hook/calls')
  assert.equal(chainRuleHookCallsPath(7, 120), '/api/cm/chain/rules/7/hook/calls?before=120')
  assert.equal(chainSecretsPath(), '/api/cm/chain/secrets')
  assert.equal(chainSecretPath('discord_key'), '/api/cm/chain/secrets/discord_key')
  assert.equal(hookPublicPath('Ab_9-x'), '/api/cm/hooks/Ab_9-x')
})

test('adresses à coller : origine sans barre finale, jeton encodé dans ?token=', () => {
  assert.equal(hookUrl('https://cm.chapote.fr/', 'Ab_9-x'), 'https://cm.chapote.fr/api/cm/hooks/Ab_9-x')
  assert.equal(hookUrl('https://cm.chapote.fr', 'Ab_9-x'), 'https://cm.chapote.fr/api/cm/hooks/Ab_9-x')
  assert.equal(tokenUrl('https://cm.chapote.fr', 'Ab_9-x', 'a+b/c=d&e'),
    'https://cm.chapote.fr/api/cm/hooks/Ab_9-x?token=a%2Bb%2Fc%3Dd%26e')
})

test('plafonds du corps et de l’horodatage', () => {
  assert.equal(HOOK_BODY_MAX, 65536)
  assert.equal(HOOK_TOLERANCE_S, 300)
  assert.equal(HOOK_TRIGGER, 'chain.hook.received')
})

test('nom d’un secret : vide, majuscule, 41 caractères, tiret, chiffre en tête refusés', () => {
  assert.equal(secretNameError(''), 'Champ obligatoire.')
  for (const bad of ['Discord', 'a'.repeat(41), 'discord-key', '1key', 'clé']) {
    assert.equal(secretNameError(bad), CHAIN_HOOK_TEXTS[1], bad)
  }
  for (const ok of ['a', 'discord_key', 'k2', 'a'.repeat(40)]) assert.equal(secretNameError(ok), null, ok)
  assert.equal(new Set(CHAIN_HOOK_TEXTS).size, CHAIN_HOOK_TEXTS.length)
})

test('valeur d’un secret : obligatoire, de 8 à 4096 caractères', () => {
  assert.deepEqual([SECRET_VALUE_MIN, SECRET_VALUE_MAX], [8, 4096])
  assert.deepEqual(secretValueError(''), { text: 'Champ obligatoire.' })
  const range = { text: 'Entre {min} et {max} caractères.', params: { min: 8, max: 4096 } }
  assert.deepEqual(secretValueError('a'.repeat(7)), range)
  assert.deepEqual(secretValueError('a'.repeat(4097)), range)
  assert.equal(secretValueError('a'.repeat(8)), null)
  assert.equal(secretValueError('a'.repeat(4096)), null)
})

test('valeur d’un secret : jugée sans les blancs des bords, ASCII imprimable seulement, comme l’API', () => {
  const range = { text: 'Entre {min} et {max} caractères.', params: { min: 8, max: 4096 } }
  const ascii = { text: CHAIN_HOOK_TEXTS[3] }
  assert.equal(secretValueError('  abcdefgh \n'), null)
  assert.equal(secretValueError('\x1c\u00a0abcdefgh\u3000'), null)
  assert.deepEqual(secretValueError('   abcdefg   '), range)
  assert.deepEqual(secretValueError(' \t\n '), { text: 'Champ obligatoire.' })
  assert.deepEqual(secretValueError(` ${'a'.repeat(4096)} `), null)
  assert.deepEqual(secretValueError(`${'a'.repeat(4097)}`), range)
  for (const bad of ['clé-secrète', 'abcd\tefgh', 'abcdefgh\u{1F600}', 'abc\u00a0defgh', '\ufeffabcdefgh', 'abcd\x7fefgh']) {
    assert.deepEqual(secretValueError(bad), ascii, JSON.stringify(bad))
  }
  assert.equal(secretValueError('a b~c!d"e{f}'), null)
})
