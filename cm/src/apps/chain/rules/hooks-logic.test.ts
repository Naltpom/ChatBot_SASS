import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, readdirSync } from 'node:fs'
import { join } from 'node:path'
import type { Definition } from '../../core/apps/chain/rules/chain.ts'
import { CHAIN_HOOK_TEXTS, HOOK_CALLS_PAGE, type Hook, type HookCall } from '../../core/apps/chain/rules/chain-hooks.ts'
import type { Translate } from '../../core/socle/planning-actions.ts'
import {
  HOOKS_LOGIC_TEXTS, appendCalls, callView, closeShown, copyView, hasHookTrigger, hasMoreCalls, nextCallsBefore, refusedText,
  removeSecret, sizeText, sortSecrets, splitSecrets, streamDeckUrl, upsertSecret, type Shown,
} from './hooks-logic.ts'

// Dictionnaire anglais du site, lu comme scripts/i18n-check.mjs.
const dictDir = new URL('../../lib/i18n/en/', import.meta.url).pathname
const keys = new Set<string>()
for (const f of readdirSync(dictDir)) {
  const s = readFileSync(join(dictDir, f), 'utf8')
  for (const m of s.matchAll(/^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))
}
const t: Translate = (k, p = {}) => k.replaceAll(/\{(\w+)\}/g, (_, n) => String(p[n] ?? `{${n}}`))
const fmt = (iso: string) => `<${iso}>`
const num = (n: number) => String(n).replace('.', ',')

const HOOK: Hook = {
  public_id: 'Ab_9-x', url: 'https://cm.chapote.fr/api/cm/hooks/Ab_9-x', mode: 'token', enabled: true,
  rotated_at: null, last_called_at: null,
}
const call = (id: number, over: Partial<HookCall> = {}): HookCall =>
  ({ id, at: '2026-12-05T10:00:00Z', status: 202, bytes: 120, run_id: 40 + id, ...over })

test('textes des webhooks (logique commune et page) : tous traduits en anglais', () => {
  assert.deepEqual([...CHAIN_HOOK_TEXTS, ...HOOKS_LOGIC_TEXTS].filter(k => !keys.has(k)), [])
  assert.equal(new Set(HOOKS_LOGIC_TEXTS).size, HOOKS_LOGIC_TEXTS.length)
})

test('ligne du journal : date, statut, taille lisible, lien d’exécution seulement si run_id', () => {
  assert.deepEqual(callView(call(1), t, fmt, num), {
    id: 1, at: '<2026-12-05T10:00:00Z>', status: '202 · accepté', tone: 'ok', size: '120 o', runId: 41, run: 'exécution n° 41',
  })
  const refused = callView(call(2, { status: 401, bytes: 2048, run_id: null }), t, fmt, num)
  assert.deepEqual([refused.status, refused.tone, refused.size, refused.runId, refused.run],
    ['401 · signature ou identifiant d’événement refusé', 'danger', '2 Ko', null, null])
  assert.equal(callView(call(3, { status: 202, run_id: null }), t, fmt, num).run, null)
  assert.equal(callView(call(4, { status: 500 }), t, fmt, num).status, '500 · refusé')
  assert.equal(callView(call(5, { status: 404, run_id: null }), t, fmt, num).status,
    '404 · webhook coupé, automatisation inactive ou jeton refusé')
  assert.deepEqual([sizeText(0, t, num), sizeText(1536, t, num), sizeText(65536, t, num), sizeText(65537, t, num)],
    ['0 o', '1,5 Ko', '64 Ko', 'plus de 64 Ko'])
})

test('journal : pages sans doublon, curseur, dernière page moins pleine', () => {
  const list = appendCalls([call(9), call(8)], [call(8), call(7)])
  assert.deepEqual(list.map(c => c.id), [9, 8, 7])
  assert.equal(nextCallsBefore(list), 7)
  assert.equal(nextCallsBefore([]), undefined)
  assert.equal(hasMoreCalls(Array.from({ length: HOOK_CALLS_PAGE }, (_, i) => call(i))), true)
  assert.equal(hasMoreCalls([call(1)]), false)
})

test('jeton et secret : séparés du webhook gardé, effacés à la fermeture', () => {
  const { hook, shown } = splitSecrets({ ...HOOK, token: 'a+b/c', secret: 's3cr3t' })
  assert.deepEqual(hook, HOOK)
  assert.equal('token' in hook || 'secret' in hook, false)
  assert.deepEqual(shown, {
    token: 'a+b/c', secret: 's3cr3t', streamDeckUrl: 'https://cm.chapote.fr/api/cm/hooks/Ab_9-x?token=a%2Bb%2Fc',
  })
  const closed: Shown = closeShown()
  assert.equal(closed, null)
})

test('adresse Stream Deck : jeton encodé en ?token=, même si l’adresse n’a pas la forme attendue', () => {
  assert.equal(streamDeckUrl(HOOK, 'x&y'), 'https://cm.chapote.fr/api/cm/hooks/Ab_9-x?token=x%26y')
  assert.equal(streamDeckUrl({ ...HOOK, url: 'https://ailleurs.test/h' }, 'x&y'), 'https://ailleurs.test/h?token=x%26y')
})

test('page d’une automatisation : panneau du webhook seulement pour le déclencheur « webhook reçu »', () => {
  const def = (key: string | null): Definition =>
    ({ trigger: key ? { key, version: 1, params: {} } : null, conditions: [], steps: [] })
  assert.deepEqual([hasHookTrigger(def('chain.hook.received')), hasHookTrigger(def('chain.clock.daily')), hasHookTrigger(def(null))],
    [true, false, false])
})

test('secrets : triés par nom, ajout ou remplacement, suppression', () => {
  const a = { name: 'discord', updated_at: '2026-12-01T00:00:00Z' }
  const b = { name: 'api_key', updated_at: '2026-12-02T00:00:00Z' }
  assert.deepEqual(sortSecrets([a, b]).map(s => s.name), ['api_key', 'discord'])
  const replaced = upsertSecret([b, a], { name: 'discord', updated_at: '2026-12-05T00:00:00Z' })
  assert.deepEqual(replaced.map(s => [s.name, s.updated_at]), [['api_key', b.updated_at], ['discord', '2026-12-05T00:00:00Z']])
  assert.deepEqual(upsertSecret([a], { name: 'zeta', updated_at: 'x' }).map(s => s.name), ['discord', 'zeta'])
  assert.deepEqual(removeSecret([a, b], 'discord'), [b])
})

test('avertissement : appels refusés tant que l’automatisation n’est pas active', () => {
  assert.equal(refusedText({ enabled: true, status: 'active' }), null)
  assert.equal(refusedText({ enabled: false, status: 'active' }), 'Automatisation inactive : ses appels sont refusés.')
  assert.equal(refusedText({ enabled: true, status: 'blocked' }), 'Automatisation bloquée : ses appels sont refusés.')
  assert.equal(refusedText({ enabled: true, status: 'stopped' }), 'Automatisation arrêtée : ses appels sont refusés.')
})

test('copie : nom accessible qui suit l’état, échec affiché', () => {
  assert.deepEqual(copyView('idle', 'Jeton', t), { text: 'Copier', ariaLabel: 'Copier : Jeton', error: null })
  assert.deepEqual(copyView('copied', 'Jeton', t), { text: 'Copié', ariaLabel: 'Copié : Jeton', error: null })
  assert.equal(copyView('failed', 'Jeton', t).error, 'Copie impossible : sélectionnez le texte.')
})

test('jeton, secret et valeur d’un secret : zone exclue de la mesure d’audience', () => {
  const src = (f: string) => readFileSync(new URL(f, import.meta.url), 'utf8')
  const shownOnce = src('./HookPanel.tsx').split('function ShownOnce')[1].split('\nfunction ')[0]
  assert.match(shownOnce, /<div \{\.\.\.SENSITIVE_ATTRS\} className=\{`card col \$\{SENSITIVE_ATTRS\.className\}`\}/)
  assert.match(src('./SecretsPanel.tsx'), /<input \{\.\.\.SENSITIVE_ATTRS\} id=\{`\$\{id\}-value`\} className=\{`input \$\{SENSITIVE_ATTRS\.className\}`\}/)
})

