import { test } from 'node:test'
import assert from 'node:assert/strict'
import { POST_KIND_ORDER, POST_KIND_RULES, formatRule, kindRules, type RuleFormat } from '../../../core/apps/content/composer/post-kinds.ts'
import { kindSections, uploadLines } from './post-types-logic.ts'

const fill: RuleFormat['t'] = (text, values) => (values ? text.replaceAll(/\{(\w+)\}/g, (m, k: string) => (k in values ? String(values[k]) : m)) : text)
const F: RuleFormat = { t: fill, num: n => String(n).replace('.', ',') }

test('une section par type, dans l’ordre du référentiel, avec sa description', () => {
  const sections = kindSections(F)
  assert.deepEqual(sections.map(s => s.kind), [...POST_KIND_ORDER])
  for (const s of sections) {
    assert.ok(s.description, `${s.kind} : description`)
    assert.ok(s.platforms.length > 0, `${s.kind} : au moins une plateforme`)
  }
})

test('toutes les plateformes du référentiel, ordre du registre', () => {
  const video = kindSections(F).find(s => s.kind === 'video')
  assert.deepEqual(video?.platforms.map(p => p.platform), ['tiktok', 'youtube', 'instagram', 'threads', 'facebook', 'podcast', 'linkedin'])
  const declared = POST_KIND_RULES.filter(r => r.kind !== '*').length
  assert.equal(kindSections(F).reduce((n, s) => n + s.platforms.length, 0), declared)
})

test('chaque phrase est celle de formatRule sur kindRules, tailles du référentiel', () => {
  for (const s of kindSections(F)) {
    for (const p of s.platforms) {
      const rules = kindRules(s.kind, p.platform)
      assert.deepEqual(p.rules, rules.map(r => ({ text: formatRule(r, F), byAccount: r.byAccount })), `${s.kind} × ${p.platform}`)
    }
  }
  const byPair = (kind: string, platform: string) =>
    kindSections(F).find(s => s.kind === kind)?.platforms.find(p => p.platform === platform)?.rules.map(r => r.text)
  assert.ok(byPair('video', 'linkedin')?.includes('Fichier de 75\u00a0Ko à 500\u00a0Mo'))
  assert.ok(byPair('video', 'instagram')?.includes('Fichier de 300\u00a0Mo au plus'))
  const tiktok = kindSections(F).find(s => s.kind === 'video')?.platforms.find(p => p.platform === 'tiktok')
  assert.deepEqual(tiktok?.rules.find(r => r.byAccount)?.text, 'Durée : 10\u00a0min au plus')
})

test('ligne globale : taille d’un fichier envoyé, celle du référentiel', () => {
  assert.deepEqual(uploadLines(F), [{ text: 'Fichier de 1\u00a0Go au plus', byAccount: false }])
})
