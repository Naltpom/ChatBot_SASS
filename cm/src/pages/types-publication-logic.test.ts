import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { POST_KIND_ORDER, POST_KIND_RULES, kindRules } from '../core/post-kinds.ts'
import { byteSize, kindSections, pageTexts, ruleLine, uploadLines, type Translate } from './types-publication-logic.ts'

const dir = new URL('../i18n/en/', import.meta.url).pathname
const entry = /^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm
const keys = new Set<string>()
for (const f of readdirSync(dir)) for (const m of readFileSync(join(dir, f), 'utf8').matchAll(entry)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))

const fill: Translate = (text, values) => (values ? text.replaceAll(/\{(\w+)\}/g, (m, k) => (k in values ? String(values[k]) : m)) : text)
const num = (n: number) => String(n).replace('.', ',')

test('une section par type, dans l’ordre du référentiel, avec sa description', () => {
  const sections = kindSections(fill, num)
  assert.deepEqual(sections.map(s => s.kind), [...POST_KIND_ORDER])
  for (const s of sections) {
    assert.ok(s.description, `${s.kind} : description`)
    assert.ok(s.platforms.length > 0, `${s.kind} : au moins une plateforme`)
  }
})

test('toutes les plateformes du référentiel, ordre du registre', () => {
  const video = kindSections(fill, num).find(s => s.kind === 'video')
  assert.deepEqual(video?.platforms.map(p => p.platform), ['tiktok', 'youtube', 'instagram', 'threads', 'facebook', 'podcast', 'linkedin'])
  const declared = POST_KIND_RULES.filter(r => r.kind !== '*').length
  assert.equal(kindSections(fill, num).reduce((n, s) => n + s.platforms.length, 0), declared)
})

test('chaque phrase vient de kindRules : même modèle, même ordre, valeurs formatées', () => {
  for (const s of kindSections(fill, num)) {
    for (const p of s.platforms) {
      const rules = kindRules(s.kind, p.platform)
      const seen: string[] = []
      const spy: Translate = (text, values) => { seen.push(text); return fill(text, values) }
      const lines = rules.map(r => ruleLine(r, spy, num))
      assert.deepEqual(p.rules, lines, `${s.kind} × ${p.platform}`)
      assert.deepEqual(seen.filter(x => rules.some(r => r.text === x)), rules.map(r => r.text))
      assert.deepEqual(p.rules.map(r => r.byAccount), rules.map(r => r.byAccount))
    }
  }
})

test('phrases formatées : durées, tailles, listes, nombres', () => {
  const byPair = (kind: string, platform: string) =>
    kindSections(fill, num).find(s => s.kind === kind)?.platforms.find(p => p.platform === platform)?.rules.map(r => r.text)
  assert.deepEqual(byPair('video', 'youtube'), [
    'Formats : MP4, MOV, WebM',
    'Short jusqu’à 3 min ; au-delà, vidéo jusqu’à 12 h (15 min si la chaîne n’est pas vérifiée)',
    'Fichier de 1 Go au plus',
    'Short : vidéo verticale ou carrée.',
    'Short ou vidéo au choix dans les options ; sans choix, le format suit la durée.',
  ])
  assert.deepEqual(byPair('video', 'linkedin'), ['Formats : MP4', 'Durée : de 3 s à 30 min', 'Fichier de 75 Ko à 500 Mo'])
  assert.deepEqual(byPair('video', 'instagram')?.slice(1, 3), ['Durée : de 3 s à 15 min', 'Fichier de 300 Mo au plus'])
  assert.deepEqual(byPair('video', 'podcast')?.[1], 'Durée : 1 s au moins')
  assert.deepEqual(byPair('long_text', 'threads')?.[0], '10000 caractères au plus')
  const tiktok = kindSections(fill, num).find(s => s.kind === 'video')?.platforms.find(p => p.platform === 'tiktok')
  assert.deepEqual(tiktok?.rules.find(r => r.byAccount)?.text, 'Durée : 10 min au plus')
})

test('ligne globale : taille d’un fichier envoyé', () => {
  assert.deepEqual(uploadLines(fill, num), [{ text: 'Fichier de 1 Go au plus', byAccount: false }])
})

test('taille lisible en unités binaires', () => {
  assert.deepEqual([byteSize(1024 ** 3), byteSize(314572800), byteSize(8388608), byteSize(76800), byteSize(25), byteSize(1.5 * 1024 ** 3)],
    [{ text: '{n} Go', n: 1 }, { text: '{n} Mo', n: 300 }, { text: '{n} Mo', n: 8 }, { text: '{n} Ko', n: 75 }, { text: '{n} o', n: 25 }, { text: '{n} Go', n: 1.5 }])
})

test('textes passés à t() par variable : traduits', () => {
  assert.deepEqual(pageTexts().filter(s => !keys.has(s)), [])
})
