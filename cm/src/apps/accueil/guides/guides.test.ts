import { test } from 'node:test'
import assert from 'node:assert/strict'
import { existsSync, readdirSync, readFileSync } from 'node:fs'
import {
  DESCRIPTION_MAX, GUIDE_SECTIONS, GUIDES, guideFaq, guideFile, guideHeadline, guideJsonLd, guidePages, isGuidePath,
  pageAlternates, pageBySlug, pathPage, plainText, relatedPages, sectionPath, servedIndexes, TITLE_MAX, type Guide,
} from './guides.ts'
import { publicEntries, sitemapXml } from '../../../public-pages.ts'

const SITE = 'https://cm.chapote.fr'
const articles = new URL('./articles/', import.meta.url)
const has = (file: string) => existsSync(new URL(file, articles))
const read = (file: string) => readFileSync(new URL(file, articles), 'utf8')
const pages = guidePages(has)
const indexes = servedIndexes(pages)

const texts = (g: Guide) => [g, ...(g.en ? [g.en] : [])]

test('registre : slugs uniques et en minuscules, pages liées connues, date AAAA-MM-JJ', () => {
  const fr = GUIDES.map(g => g.slug)
  assert.equal(new Set(fr).size, fr.length, 'slugs français uniques entre guides et alternatives')
  for (const kind of ['guide', 'alternative'] as const) {
    const en = GUIDES.filter(g => g.kind === kind && g.en).map(g => g.en?.slug)
    assert.equal(new Set(en).size, en.length, `slugs anglais uniques (${kind})`)
  }
  for (const g of GUIDES) {
    for (const x of texts(g)) assert.match(x.slug, /^[a-z0-9]+(?:-[a-z0-9]+)*$/, x.slug)
    assert.match(g.updated, /^20\d\d-\d\d-\d\d$/, g.slug)
    if (g.en?.updated) assert.match(g.en.updated, /^20\d\d-\d\d-\d\d$/, g.slug)
    for (const r of g.related) {
      assert.ok(fr.includes(r), `${g.slug} : page liée inconnue ${r}`)
      assert.notEqual(r, g.slug, `${g.slug} : liée à elle-même`)
    }
  }
})

test('titres et descriptions dans les limites des moteurs de recherche', () => {
  for (const g of GUIDES) {
    for (const x of texts(g)) {
      assert.ok(x.title.length <= TITLE_MAX, `${x.slug} : titre de ${x.title.length} caractères`)
      assert.ok(x.description.length <= DESCRIPTION_MAX, `${x.slug} : description de ${x.description.length} caractères`)
    }
  }
  for (const kind of ['guide', 'alternative'] as const) {
    for (const s of Object.values(GUIDE_SECTIONS[kind])) {
      assert.ok(s.title.length <= TITLE_MAX, s.title)
      assert.ok(s.description.length <= DESCRIPTION_MAX, s.description)
    }
  }
})

test('chaque entrée du registre a son texte français (sinon elle n’est ni servie ni dans le sitemap)', () => {
  const missing = GUIDES.filter(g => !has(guideFile(g, 'fr'))).map(g => guideFile(g, 'fr'))
  assert.deepEqual(missing, [], `textes manquants dans src/guides/articles/ : ${missing.join(', ')}`)
})

test('chaque fichier de articles/ correspond à une entrée du registre', () => {
  const known = new Set(GUIDES.flatMap(g => [guideFile(g, 'fr'), ...(g.en ? [guideFile(g, 'en')] : [])]))
  const files = existsSync(articles) ? readdirSync(articles).filter(f => f.endsWith('.md')) : []
  for (const f of files) assert.ok(known.has(f), `${f} : aucune entrée du registre (ou version anglaise sans \`en\`)`)
})

test('chaque texte commence par un titre « # » unique', () => {
  for (const p of pages) {
    const file = guideFile(p.guide, p.lang)
    const md = read(file)
    assert.match(md, /^# \S/, `${file} : première ligne`)
    const outsideCode = md.replaceAll(/^```[\s\S]*?^```/gm, '')
    assert.equal(outsideCode.match(/^# /gm)?.length, 1, `${file} : un seul H1`)
    assert.ok(guideHeadline(md), file)
  }
})

test('liens internes vers un guide ou une alternative : une adresse du registre', () => {
  const paths = new Set(GUIDES.flatMap(g => (['fr', 'en'] as const).flatMap(lang => {
    const x = lang === 'fr' ? g : g.en
    return x ? [`${sectionPath(g.kind, lang)}/${x.slug}`] : []
  })))
  const roots = (['guide', 'alternative'] as const).flatMap(k => [sectionPath(k, 'fr'), sectionPath(k, 'en')])
  for (const p of pages) {
    const file = guideFile(p.guide, p.lang)
    for (const [, href] of read(file).matchAll(/\]\((\/[^)\s#]*)/g)) {
      if (!isGuidePath(href) || roots.includes(href)) continue
      assert.ok(paths.has(href), `${file} : lien ${href} hors registre`)
    }
  }
})

test('sitemap : chaque page et index servis, avec leur date et leurs versions, et rien d’autre sous ces adresses', () => {
  const sitemap = sitemapXml(SITE, publicEntries(pages))
  assert.match(sitemap, /xmlns:xhtml="http:\/\/www\.w3\.org\/1999\/xhtml"/)
  const blocks = new Map([...sitemap.matchAll(/<url>([\s\S]*?)<\/url>/g)].map(([, b]) => [/<loc>([^<]+)<\/loc>/.exec(b)?.[1] ?? '', b]))
  const altsOf = (b: string) => [...b.matchAll(/<xhtml:link rel="alternate" hreflang="([^"]+)" href="([^"]+)" \/>/g)]
    .map(([, hreflang, href]) => ({ hreflang, path: href.slice(SITE.length) }))
  const expected = [
    ...indexes.map(x => ({ path: x.path, updated: x.updated, alternates: x.alternates })),
    ...pages.map(p => ({ path: p.path, updated: p.updated, alternates: pageAlternates(p) })),
  ]
  for (const e of expected) {
    const b = blocks.get(`${SITE}${e.path}`)
    assert.ok(b, `${e.path} absent du sitemap`)
    assert.ok(b.includes(`<lastmod>${e.updated}</lastmod>`), `${e.path} : lastmod ${e.updated}`)
    assert.deepEqual(altsOf(b), e.alternates, `${e.path} : versions`)
  }
  const served = new Set(expected.map(e => `${SITE}${e.path}`))
  for (const loc of blocks.keys()) {
    if (isGuidePath(loc.slice(SITE.length))) assert.ok(served.has(loc), `${loc} : dans le sitemap sans page servie`)
  }
  for (const [loc, b] of blocks) {
    for (const a of altsOf(b)) {
      const target = blocks.get(`${SITE}${a.path}`)
      assert.ok(target, `${loc} : version ${a.path} absente`)
      assert.deepEqual(altsOf(target), altsOf(b), `${loc} ↔ ${a.path} : versions non réciproques`)
    }
  }
})

test('robots.txt ouvre les guides et les alternatives dans les deux langues', () => {
  const robots = readFileSync(new URL('../../../../public/robots.txt', import.meta.url), 'utf8')
  for (const root of ['/guides', '/alternatives', '/en/guides', '/en/alternatives']) assert.match(robots, new RegExp(`^Allow: ${root}$`, 'm'))
})

test('pages servies : chemins, autre langue réciproque, recherche par slug et pages liées de la même langue', () => {
  const g: Guide = {
    kind: 'guide', slug: 'a', title: 'A', description: 'a', updated: '2026-01-02', related: ['b', 'c'],
    en: { slug: 'a-en', title: 'A en', description: 'a en' },
  }
  const b: Guide = { kind: 'alternative', slug: 'b', title: 'B', description: 'b', updated: '2026-01-03', related: [], en: { slug: 'b', title: 'B', description: 'b', updated: '2026-01-04' } }
  const c: Guide = { kind: 'guide', slug: 'c', title: 'C', description: 'c', updated: '2026-01-01', related: [] }
  const files = new Set(['a.md', 'a.en.md', 'alternative-b.md', 'alternative-b.en.md', 'c.md'])
  const list = guidePages(f => files.has(f), [g, b, c])
  assert.deepEqual(list.map(p => [p.path, p.other]), [
    ['/guides/a', '/en/guides/a-en'], ['/alternatives/b', '/en/alternatives/b'], ['/guides/c', null],
    ['/en/guides/a-en', '/guides/a'], ['/en/alternatives/b', '/alternatives/b'],
  ])
  assert.equal(list.find(p => p.path === '/en/alternatives/b')?.updated, '2026-01-04')
  const aEn = pageBySlug(list, 'guide', 'en', 'a-en')
  assert.ok(aEn)
  assert.equal(pageBySlug(list, 'guide', 'fr', 'a-en'), null)
  assert.equal(pageBySlug(list, 'alternative', 'fr', 'a'), null)
  assert.deepEqual(relatedPages(list, aEn).map(p => p.path), ['/en/alternatives/b'])
  assert.deepEqual(pageAlternates(aEn), [
    { hreflang: 'fr', path: '/guides/a' }, { hreflang: 'en', path: '/en/guides/a-en' }, { hreflang: 'x-default', path: '/guides/a' },
  ])
  const onlyFr = guidePages(f => f === 'c.md', [g, b, c])
  assert.deepEqual(onlyFr.map(p => p.path), ['/guides/c'])
  assert.deepEqual(pageAlternates(onlyFr[0]), [])
  assert.deepEqual(servedIndexes(onlyFr).map(x => [x.path, x.updated, x.alternates.length]), [['/guides', '2026-01-01', 0]])
  assert.deepEqual(servedIndexes(list).map(x => x.path), ['/guides', '/en/guides', '/alternatives', '/en/alternatives'])
})

test('adresses des guides : publiques et à titre propre, en français et en anglais', () => {
  for (const p of ['/guides', '/guides/x', '/alternatives', '/alternatives/x', '/en/guides', '/en/alternatives/x']) assert.ok(isGuidePath(p), p)
  for (const p of ['/', '/guidesx', '/en', '/en/fonctionnalites', '/legal/x']) assert.ok(!isGuidePath(p), p)
})

test('texte lu : liens, emphase et code sans balisage', () => {
  assert.equal(plainText('Voir [la page](/x) et **ceci**, *cela* ou `code`.'), 'Voir la page et ceci, cela ou code.')
  assert.equal(plainText('un _mot_ et snake_case_name'), 'un mot et snake_case_name')
})

const SAMPLE = `# Titre **fort**

Intro.

## Questions fréquentes

### Est-ce **gratuit** ?

Oui, [pendant la bêta](/inscription).

Deuxième paragraphe.

### Sans réponse ?

### Et LinkedIn ?

- profil personnel ;
- sans statistiques.

## Suite

### Pas une question
Texte.`

test('questions fréquentes : une par H3 de la section, réponse en texte lu, rien après la section', () => {
  assert.deepEqual(guideFaq(SAMPLE), [
    ['Est-ce gratuit ?', 'Oui, pendant la bêta. Deuxième paragraphe.'],
    ['Et LinkedIn ?', 'profil personnel ; sans statistiques.'],
  ])
  assert.deepEqual(guideFaq(SAMPLE.replace('Questions fréquentes', 'Frequently asked questions')).length, 2)
  assert.deepEqual(guideFaq('# T\n\n## Autre\n\n### Q ?\n\nR.'), [])
  assert.equal(guideHeadline(SAMPLE), 'Titre fort')
})

test('chaque texte avec une section de questions fréquentes en déclare au moins une', () => {
  for (const p of pages) {
    const file = guideFile(p.guide, p.lang)
    const md = read(file)
    if (/^## (?:Questions fréquentes|Frequently asked questions|FAQ)\s*$/m.test(md)) assert.ok(guideFaq(md).length > 0, file)
  }
})

test('JSON-LD : Article de l’organisation Chapote, fil d’Ariane, FAQPage seulement si le texte en a', () => {
  const g: Guide = { kind: 'guide', slug: 'a', title: 'Titre A', description: 'Desc', updated: '2026-01-02', related: [], en: { slug: 'a-en', title: 'Title A', description: 'D' } }
  const [fr, en] = guidePages(() => true, [g])
  const types = (ld: { '@graph': { '@type': string }[] }) => ld['@graph'].map(n => n['@type'])
  const ld = guideJsonLd(SITE, fr, SAMPLE, { home: 'Accueil', section: 'Guides' })
  assert.deepEqual(types(ld), ['Organization', 'Article', 'BreadcrumbList', 'FAQPage'])
  const article = ld['@graph'][1] as Record<string, unknown>
  assert.equal(article.headline, 'Titre fort')
  assert.equal(article.dateModified, '2026-01-02')
  assert.equal(article.inLanguage, 'fr-FR')
  assert.equal(article.mainEntityOfPage, `${SITE}/guides/a`)
  assert.deepEqual(article.publisher, { '@id': 'https://chapote.fr/#organization' })
  const crumbs = (ld['@graph'][2] as { itemListElement: { name: string; item: string }[] }).itemListElement
  assert.deepEqual(crumbs.map(c => [c.name, c.item]), [['Accueil', `${SITE}/`], ['Guides', `${SITE}/guides`], ['Titre fort', `${SITE}/guides/a`]])
  const ldEn = guideJsonLd(SITE, en, '# T\n\nText.', { home: 'Home', section: 'Guides' })
  assert.deepEqual(types(ldEn), ['Organization', 'Article', 'BreadcrumbList'])
  assert.equal((ldEn['@graph'][1] as Record<string, unknown>).inLanguage, 'en-US')
})

test('pathPage : la page servie à une adresse, barre finale comprise', () => {
  const page = pages[0]
  assert.equal(pathPage(pages, page.path), page)
  assert.equal(pathPage(pages, `${page.path}/`), page)
  assert.equal(pathPage(pages, `${sectionPath(page.guide.kind, page.lang)}/inconnue`), null)
  assert.equal(pathPage(pages, '/privacy'), null)
})
