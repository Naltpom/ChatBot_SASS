import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { describe, it } from 'node:test'
import {
  APP_POINTS, S17_PAGE_SELECTORS, SITE_POINTS, gridScore, measureApp, measureSite, reactNativeImports, splitSelectors,
  stripCssComments, versionOf, walkCss,
} from './bonnes-pratiques-grilles.mjs'

const GRIDS_MODULE = fileURLToPath(new URL('./bonnes-pratiques-grilles.mjs', import.meta.url))
const DOC = fileURLToPath(new URL('../docs/BONNES-PRATIQUES.md', import.meta.url))

describe('score : formule', () => {
  it('(adoptés + 0,5 × partiels) / N, arrondi à l\'entier', () => {
    const states = (adopted, partial, absent) =>
      [...Array(adopted).fill('adopted'), ...Array(partial).fill('partial'), ...Array(absent).fill('absent')]
    assert.deepEqual(gridScore(states(15, 5, 11)), { adopted: 15, partial: 5, absent: 11, total: 31, score: 56 })
    assert.deepEqual(gridScore(states(5, 4, 1)), { adopted: 5, partial: 4, absent: 1, total: 10, score: 70 })
    assert.equal(gridScore(states(31, 0, 0)).score, 100)
    assert.equal(gridScore(states(0, 1, 1)).score, 25)
    assert.equal(gridScore([]).score, 0)
  })
})

describe('score : grilles', () => {
  const ids = (prefix, n) => Array.from({ length: n }, (_, i) => `${prefix}${String(i + 1).padStart(2, '0')}`)

  it('31 points du site et 10 points de l\'app, numérotés sans trou', () => {
    assert.deepEqual(SITE_POINTS.map(({ id }) => id), ids('S', 31))
    assert.deepEqual(APP_POINTS.map(({ id }) => id), ids('A', 10))
  })

  it('reprend les identifiants de docs/BONNES-PRATIQUES.md (tableaux des points et listes des mesures)', () => {
    const doc = readFileSync(DOC, 'utf8')
    const found = (pattern) => [...new Set([...doc.matchAll(pattern)].map((match) => match[1]))].sort()
    const script = [...SITE_POINTS, ...APP_POINTS].map(({ id }) => id).sort()
    assert.deepEqual(found(/^\| ([SA]\d\d) \|/gm), script)
    assert.deepEqual(found(/^- \*\*([SA]\d\d)\*\*/gm), script)
  })

  it('reprend tels quels les motifs des listes de mesures du doc (§4.2, §5.2)', () => {
    const doc = readFileSync(DOC, 'utf8')
    const source = readFileSync(GRIDS_MODULE, 'utf8')
    const lines = doc.split('\n').filter((line) => /^- \*\*[SA]\d\d\*\*/.test(line))
    const patterns = lines.flatMap((line) => [...line.matchAll(/(?:\b(?:M1|M2|M|A) : |\+ )`([^`]+)`/g)].map((match) => match[1]))
    assert.ok(patterns.length >= 45, `${patterns.length} motifs lus dans le doc`)
    for (const pattern of patterns) assert.ok(source.includes(pattern), `motif du doc absent du script : ${pattern}`)
  })
})

describe('score : mesures', () => {
  it('compte les blocs imbriqués dans une règle de style, pas ceux d\'une règle @', () => {
    assert.equal(walkCss('@media (width > 1px) { .a { color: red } } .b { color: blue }').nested, 0)
    assert.equal(walkCss('.a { &:hover { color: red } .b { color: blue } }').nested, 2)
    assert.equal(walkCss('.a { @media (width > 1px) { .b { color: red } } }').nested, 2)
  })

  it('saute les accolades et ::-webkit-scrollbar des chaînes CSS', () => {
    const css = '.a::before { content: "{" } .b::after { content: \'}\\\'{\' } .c::before { content: "::-webkit-scrollbar" }'
    assert.deepEqual(walkCss(css), { nested: 0, webkitScrollbar: 0, widthMedia: 0, pageWidthMedia: 0 })
  })

  it('ne compte pas ::-webkit-scrollbar dans un repli @supports not (scrollbar-color…)', () => {
    const css = '.a::-webkit-scrollbar { width: 4px }\n' +
      '@supports not (scrollbar-color: auto) { .b::-webkit-scrollbar-thumb { color: red } }'
    assert.equal(walkCss(css).webkitScrollbar, 1)
  })

  it('retire les commentaires CSS', () => {
    assert.equal(stripCssComments('a { /* color-scheme: dark; */ color: red }'), 'a {  color: red }')
  })

  it('lit les noms importés de react-native, X as Y compté pour X', () => {
    const text = "import { View, Image as RNImage, type TextStyle } from 'react-native'\n" +
      'import type {\n  FlatList,\n} from "react-native"\n' +
      "import { Image } from 'expo-image'"
    assert.deepEqual(reactNativeImports(text), ['View', 'Image', 'TextStyle', 'FlatList'])
  })

  it('lit un import par défaut ou en espace de noms de react-native et ses usages RN.X', () => {
    assert.deepEqual(reactNativeImports("import RN, { Image as Img } from 'react-native'\nconst a = RN.Animated"),
      ['Image', 'Animated'])
    assert.deepEqual(reactNativeImports('import * as ReactNative from "react-native"\n<ReactNative.Image />\nnotReactNative.FlatList'),
      ['Image'])
    assert.deepEqual(reactNativeImports("import RN from 'react-native'\nRN . FlatList\nRN.Animated.timing()"),
      ['FlatList', 'Animated'])
    assert.deepEqual(reactNativeImports("import RN from 'react-native-svg'\nRN.Image"), [])
  })

  it('ignore les commentaires entre les accolades d\'un import de react-native (A02, A03, A06, A07)', () => {
    const text = "import {\n  // x, y\n  Animated,\n  /* z, w */ Image, FlatList /* v */,\n  TouchableOpacity, // u\n} from 'react-native'"
    assert.deepEqual(reactNativeImports(text), ['Animated', 'Image', 'FlatList', 'TouchableOpacity'])
    const app = Object.fromEntries(measureApp({ texts: [text], deps: {}, strict: true }).map((point) => [point.id, point]))
    assert.equal(app.A02.values.A, 1)
    assert.equal(app.A03.values.A, 1)
    assert.equal(app.A06.values.A, 1)
    assert.equal(app.A07.values.A, 1)
  })

  it('lit la majeure et la mineure d\'une plage npm', () => {
    assert.deepEqual(versionOf('~58.0.26'), [58, 0])
    assert.deepEqual(versionOf('0.88.1'), [0, 88])
    assert.equal(versionOf(undefined), null)
  })

  it('applique les types présence, remplacement, majorité et interdit sur le site', () => {
    const corpus = {
      css: ['.a { color-scheme: dark; height: 100dvh; height: 100vh; height: 50vh } @media (width > 1px) {}'],
      ts: ['const x = 1', 'var y = 2'],
      tsx: ['<dialog open /> <div aria-modal="true" />'],
      html: [],
    }
    const byId = Object.fromEntries(measureSite(corpus).map((point) => [point.id, point]))
    assert.equal(byId.S01.state, 'adopted')
    assert.deepEqual(byId.S04.values, { M: 1, A: 2 })
    assert.equal(byId.S04.state, 'partial')
    assert.equal(byId.S14.state, 'partial')
    assert.equal(byId.S16.state, 'partial')
    assert.equal(byId.S17.state, 'absent')
    assert.equal(byId.S15.state, 'absent')
  })

  it('S07 et S15 : partiel avec un seul des deux motifs', () => {
    const site = (tsx, html) => Object.fromEntries(measureSite({ css: [], ts: tsx, tsx, html }).map((p) => [p.id, p]))
    assert.equal(site(['<input autoComplete="email" />'], []).S07.state, 'partial')
    assert.equal(site(['<input inputMode="numeric" />'], []).S07.state, 'partial')
    assert.equal(site(['<input autoComplete="email" inputMode="email" />'], []).S07.state, 'adopted')
    assert.equal(site([], ['<link rel="manifest" href="/m.json">']).S15.state, 'partial')
    assert.equal(site([], ['<meta name="theme-color" content="#000">']).S15.state, 'partial')
    assert.equal(site([], ['<link rel="manifest" href="/m.json"><meta name="theme-color" content="#000">']).S15.state, 'adopted')
  })

  it('S18 (M en css, A en ts), S19 (repli @supports) et panneaux maison de S24', () => {
    const site = (css, ts) => Object.fromEntries(measureSite({ css, ts, tsx: ts, html: [] }).map((p) => [p.id, p]))
    const lock = ["document.body.style.overflow = 'hidden'", 'if (document.body.style.overflow === "")']
    assert.deepEqual(site(['.a:has(.b) { color: red }'], lock).S18,
      { id: 'S18', name: ':has()', state: 'partial', values: { M: 1, A: 1 }, text: 'M=1 A=1' })
    assert.equal(site(['.a:has(.b) { color: red }'], [lock[1]]).S18.state, 'adopted')
    assert.equal(site([], lock).S18.state, 'absent')
    const fallback = '@supports not (scrollbar-color: auto) { .a::-webkit-scrollbar { width: 4px } }'
    assert.deepEqual(site(['.a { scrollbar-width: thin }', fallback], []).S19.values, { M: 2, A: 0 })
    assert.equal(site(['.a { scrollbar-width: thin }', fallback], []).S19.state, 'adopted')
    assert.equal(site(['.a { scrollbar-width: thin } .a::-webkit-scrollbar { width: 4px }'], []).S19.state, 'partial')
    const panels = ['<div role="dialog" aria-modal="true" />', "<div role='dialog' />", '<div role="dialog" />']
    const s24 = site([], panels).S24
    assert.equal(s24.state, 'absent')
    assert.deepEqual(s24.values, { M: 0, homemadePanels: 2 })
    assert.equal(site([], ['<div popover="auto" />']).S24.state, 'adopted')
  })

  it('mesure la pile, les imports et les scripts de WebView de l\'app', () => {
    const corpus = (deps, texts) => ({ texts, deps, strict: true })
    const byId = (result) => Object.fromEntries(result.map((point) => [point.id, point]))
    const old = byId(measureApp(corpus({ expo: '~57.0.0', react: '19.0.0', 'react-native': '0.85.0' },
      ["import { Animated, TouchableOpacity } from 'react-native'", 'var a = 1;'.repeat(10)])))
    assert.equal(old.A01.state, 'partial')
    assert.equal(old.A02.state, 'absent')
    assert.equal(old.A06.state, 'absent')
    assert.equal(old.A10.state, 'absent')
    const freshDeps = { expo: '~58.0.1', react: '19.3.0', 'react-native': '0.88.0', 'react-native-reanimated': '4.0.0' }
    const freshTexts = ["import { Pressable } from 'react-native'\nimport { FlashList } from '@shopify/flash-list'\n<Pressable />", 'var a = 1']
    const fresh = byId(measureApp(corpus(freshDeps, freshTexts)))
    assert.equal(fresh.A01.state, 'adopted')
    assert.equal(fresh.A02.state, 'adopted')
    assert.equal(fresh.A07.state, 'adopted')
    assert.equal(fresh.A10.state, 'partial')
  })

  it('A01 absent, A03 partiel (import en espace de noms), A07 partiel, A08 et A09', () => {
    const byId = (deps, texts, strict = true) =>
      Object.fromEntries(measureApp({ texts, deps, strict }).map((point) => [point.id, point]))
    assert.equal(byId({ expo: '~56.0.0', react: '19.0.0', 'react-native': '0.83.0' }, []).A01.state, 'absent')
    const texts = [
      "import { Image } from 'expo-image'\nimport * as RN from 'react-native'\n<RN.Image />",
      "import { FlatList } from 'react-native'\nimport { FlashList } from '@shopify/flash-list'",
      'function f(x: any) { return x as any }\nconst R = forwardRef(() => null)',
    ]
    const app = byId({}, texts, false)
    assert.deepEqual(app.A03.values, { M: 1, A: 1 })
    assert.equal(app.A03.state, 'partial')
    assert.deepEqual(app.A07.values, { M: 1, A: 1 })
    assert.equal(app.A07.state, 'partial')
    assert.deepEqual(app.A08.values, { A: 2 })
    assert.equal(app.A08.state, 'partial')
    assert.deepEqual(app.A09.values, { A: 1 })
    assert.equal(app.A09.state, 'partial')
    assert.equal(app.A05.state, 'absent')
    const clean = byId({}, ['const x: unknown = 1'])
    assert.equal(clean.A03.state, 'absent')
    assert.equal(clean.A07.state, 'absent')
    assert.equal(clean.A08.state, 'adopted')
    assert.equal(clean.A09.state, 'adopted')
  })
})

describe('S17 : blocs @media de largeur', () => {
  const page = new Set(['.app', '.tabbar', '.ta-bn-ligne', '.ta-bn-ligne:first-child', 'h1'])
  const count = (css) => {
    const { widthMedia, pageWidthMedia } = walkCss(css, page)
    return { widthMedia, pageWidthMedia }
  }
  const pageBlock = { widthMedia: 0, pageWidthMedia: 1 }
  const componentBlock = { widthMedia: 1, pageWidthMedia: 0 }

  it('classe un bloc page, composant ou mixte', () => {
    assert.deepEqual(count('@media (min-width: 1024px) { .app { display: grid } .tabbar { display: none } }'), pageBlock)
    assert.deepEqual(count('@media (min-width: 1024px) { .card { padding: 24px } }'), componentBlock)
    assert.deepEqual(count('@media (min-width: 1024px) { .app { display: grid } .card { padding: 24px } }'), componentBlock)
  })

  it('ne compte que les blocs @media dont l\'en-tête parle de largeur', () => {
    assert.deepEqual(count('@media (prefers-reduced-motion: reduce) { .card { animation: none } }'),
      { widthMedia: 0, pageWidthMedia: 0 })
    assert.deepEqual(count('@media (max-height: 560px) { .card { padding: 0 } }'), { widthMedia: 0, pageWidthMedia: 0 })
    assert.deepEqual(count('@media (max-width: 959px) and (min-height: 561px) { .card { padding: 0 } }'), componentBlock)
  })

  it('résout l\'imbrication : & vaut le parent ; sans &, parent, espace, enfant', () => {
    assert.deepEqual(count('@media (min-width: 900px) { .ta-bn-ligne { &:first-child { order: 1 } } }'), pageBlock)
    assert.equal(walkCss('@media (min-width: 900px) { .ta-bn-ligne { &:first-child { order: 1 } } }',
      new Set(['.ta-bn-ligne'])).widthMedia, 1)
    assert.deepEqual(count('@media (min-width: 900px) { .app { .card { padding: 0 } } }'), componentBlock)
    assert.deepEqual(count('.app { @media (min-width: 900px) { display: grid } }'), pageBlock)
    assert.deepEqual(count('.card { @media (min-width: 900px) { padding: 0 } }'), componentBlock)
  })

  it('coupe les listes aux virgules hors parenthèses et crochets, espaces réduits à un', () => {
    assert.deepEqual(splitSelectors('.app,\n  .tabbar'), ['.app', '.tabbar'])
    assert.deepEqual(splitSelectors(':is(.app, .tabbar) > a'), [':is(.app, .tabbar) > a'])
    assert.deepEqual(splitSelectors('.x[data-a="b,c"],  .y   .z'), ['.x[data-a="b,c"]', '.y .z'])
    assert.deepEqual(count('@media (min-width: 900px) { .app,\n  .tabbar { display: grid } }'), pageBlock)
    assert.deepEqual(count('@media (min-width: 900px) { :is(.app, .tabbar) { display: grid } }'), componentBlock)
  })

  it('compte un bloc vide, un bloc dans @supports et chaque bloc d\'un @media dans un @media', () => {
    assert.deepEqual(count('@media (min-width: 1px) {}'), componentBlock)
    assert.deepEqual(count('@supports (display: grid) { @media (min-width: 900px) { .app { display: grid } } }'), pageBlock)
    assert.deepEqual(count('@media (min-width: 640px) { @media (min-width: 900px) { .app { display: grid } } }'),
      { widthMedia: 0, pageWidthMedia: 2 })
    assert.deepEqual(count('@media (min-width: 640px) { .card { padding: 0 } @media (min-width: 900px) { .app { gap: 0 } } }'),
      { widthMedia: 1, pageWidthMedia: 1 })
  })

  it('ignore accolades et virgules des chaînes', () => {
    assert.deepEqual(count('@media (min-width: 900px) { .app::before { content: "{,}" } .tabbar { color: red } }'),
      { widthMedia: 1, pageWidthMedia: 0 })
    assert.deepEqual(count('@media (min-width: 900px) { h1 { content: "{,}" } .app { color: red } }'), pageBlock)
  })

  it('remplacement : absent sans @container, partiel avec un bloc composant, adopté avec des blocs page seuls', () => {
    const s17 = (css) => measureSite({ css: [css], ts: [], tsx: [], html: [] }).find((point) => point.id === 'S17')
    const card = '@media (min-width: 900px) { .card { padding: 0 } }'
    const shell = '@media (min-width: 1024px) { .app { display: grid } }'
    const query = '.zone { container: zone / inline-size } @container zone (width >= 704px) { .card { padding: 0 } }'
    assert.equal(s17(card).state, 'absent')
    assert.deepEqual(s17(`${query} ${card}`), {
      id: 'S17', name: 'Container queries', state: 'partial', values: { M: 1, A: 1, page: 0 },
      text: 'M=1 A=1 (blocs de page : 0)',
    })
    assert.equal(s17(`${query} ${shell}`).state, 'adopted')
    assert.deepEqual(s17(`${query} ${shell}`).values, { M: 1, A: 0, page: 1 })
  })

  it('liste S17_PAGE_SELECTORS triée, sans doublon ni espace en trop, identique à celle du doc', () => {
    assert.deepEqual(S17_PAGE_SELECTORS, [...new Set(S17_PAGE_SELECTORS)].sort())
    for (const selector of S17_PAGE_SELECTORS) assert.equal(selector, selector.trim().replace(/\s+/g, ' '))
    const lines = readFileSync(DOC, 'utf8').split('\n')
    const start = lines.findIndex((line) => line.startsWith('Sélecteurs « page » de S17'))
    assert.ok(start >= 0, 'paragraphe « Sélecteurs « page » de S17 » absent du doc')
    const first = lines.findIndex((line, i) => i > start && line.startsWith('- '))
    const end = lines.findIndex((line, i) => i > first && line !== '' && !/^(?:- | {2})/.test(line))
    const listed = lines.slice(start, end).join('\n')
    const fromDoc = [...listed.matchAll(/`([^`]+)`/g)].map((match) => match[1]).filter((name) => name !== 'S17_PAGE_SELECTORS')
    assert.deepEqual(fromDoc.sort(), [...S17_PAGE_SELECTORS])
  })
})
