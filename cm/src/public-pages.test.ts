import { test } from 'node:test'
import assert from 'node:assert/strict'
import { existsSync, readFileSync } from 'node:fs'
import { guidePages } from './apps/accueil/guides/guides.ts'
import { pathLang } from './lang-path.ts'
import { legalEnPath, legalPath, PLATFORM_LEGAL, platformLegalBySlug } from './legal/platform-legal.ts'
import {
  AUTH_PATHS, EN_PAGES, enAddress, FR_ONLY_PAGES, frAddress, isEnPublicPath, localHref, PAGE_PAIRS, publicEntries, queryLang,
  sitemapXml, switchTarget,
} from './public-pages.ts'

const SITE = 'https://cm.chapote.fr'
const guides = guidePages(file => existsSync(new URL(`./guides/articles/${file}`, import.meta.url)))
const entries = publicEntries(guides)
const publicFile = (name: string) => readFileSync(new URL(`../public/${name}`, import.meta.url), 'utf8')

test('paires : adresses uniques, version anglaise sous /en, française hors de /en, date AAAA-MM-JJ', () => {
  const all = PAGE_PAIRS.flatMap(p => [p.fr, p.en])
  assert.equal(new Set(all).size, all.length)
  for (const p of PAGE_PAIRS) {
    assert.equal(pathLang(p.en), 'en', p.en)
    assert.notEqual(pathLang(p.fr), 'en', p.fr)
    assert.match(p.updated, /^20\d\d-\d\d-\d\d$/, p.fr)
    assert.equal(enAddress(p.fr), p.en)
    assert.equal(frAddress(p.en), p.fr)
    assert.ok(isEnPublicPath(p.en), p.en)
  }
  assert.equal(enAddress('/fonctionnalites/'), EN_PAGES.features)
  assert.equal(enAddress('/mentions-legales'), null)
  assert.equal(frAddress('/en/inconnue'), null)
  assert.ok(!isEnPublicPath('/fonctionnalites'))
})

test('pages de réseau : adresse anglaise /en/legal/<réseau>-privacy, retrouvée par son slug anglais', () => {
  for (const p of PLATFORM_LEGAL) {
    assert.equal(legalEnPath(p.network), `/en/legal/${p.network}-privacy`)
    assert.equal(enAddress(legalPath(p.slug)), legalEnPath(p.network))
    assert.equal(platformLegalBySlug(`${p.network}-privacy`, 'en'), p)
    assert.equal(platformLegalBySlug(`${p.network}-privacy`), null)
  }
})

test('?lang= : seulement fr ou en, sur une page à version anglaise ou de connexion', () => {
  assert.equal(queryLang('/inscription', '?lang=en'), 'en')
  assert.equal(queryLang('/connexion', '?suite=%2Favis&lang=en'), 'en')
  assert.equal(queryLang('/privacy', '?lang=fr'), 'fr')
  assert.equal(queryLang('/', '?lang=fr'), 'fr')
  assert.equal(queryLang('/inscription', '?lang=de'), null)
  assert.equal(queryLang('/inscription', ''), null)
  assert.equal(queryLang('/planning', '?lang=en'), null)
  assert.equal(queryLang('/mentions-legales', '?lang=en'), null)
  for (const p of AUTH_PATHS) assert.equal(enAddress(p), null, `${p} : pas de version anglaise indexable`)
})

test('liens d’une page anglaise : adresses anglaises, ancre et paramètres gardés ; connexion et inscription en ?lang=en', () => {
  assert.equal(localHref('/', 'en', 'fr'), '/en')
  assert.equal(localHref('/privacy#retention-periods', 'en', 'fr'), '/en/privacy#retention-periods')
  assert.equal(localHref('/legal/tiktok-confidentialite', 'en', 'en'), '/en/legal/tiktok-privacy')
  assert.equal(localHref('/inscription', 'en', 'fr'), '/inscription?lang=en')
  assert.equal(localHref('/connexion?suite=%2Favis', 'en', 'fr'), '/connexion?suite=%2Favis&lang=en')
  assert.equal(localHref('/inscription', 'en', 'en'), '/inscription')
  assert.equal(localHref('/mentions-legales', 'en', 'fr'), '/mentions-legales')
  assert.equal(localHref('/en/guides', 'en', 'fr'), '/en/guides')
})

test('liens d’une page française : inchangés, sauf ?lang=fr pour qui a choisi le français malgré son réglage', () => {
  assert.equal(localHref('/fonctionnalites', 'fr', 'fr'), '/fonctionnalites')
  assert.equal(localHref('/inscription', 'fr', 'fr'), '/inscription')
  assert.equal(localHref('/fonctionnalites', 'fr', 'en'), '/fonctionnalites?lang=fr')
  assert.equal(localHref('/privacy#cookies', 'fr', 'en'), '/privacy?lang=fr#cookies')
  assert.equal(localHref('/planning', 'fr', 'en'), '/planning')
})

test('sélecteur de langue : l’autre langue que celle affichée, rien sans autre version', () => {
  assert.deepEqual(switchTarget('/', 'fr', 'fr'), { path: '/en', lang: 'en' })
  assert.deepEqual(switchTarget('/en', 'en', 'fr'), { path: '/', lang: 'fr' })
  assert.deepEqual(switchTarget('/en/features', 'en', 'en'), { path: '/fonctionnalites?lang=fr', lang: 'fr' })
  assert.deepEqual(switchTarget('/fonctionnalites', 'en', 'en'), { path: '/fonctionnalites?lang=fr', lang: 'fr' })
  assert.deepEqual(switchTarget('/legal/youtube-confidentialite', 'fr', 'fr'), { path: '/en/legal/youtube-privacy', lang: 'en' })
  assert.equal(switchTarget('/mentions-legales', 'fr', 'fr'), null)
  assert.equal(switchTarget('/inscription', 'en', 'fr'), null)
  assert.equal(switchTarget('/planning', 'fr', 'fr'), null)
})

test('plan du site : pages uniques, langue de l’adresse, date, versions présentes et réciproques', () => {
  const byPath = new Map(entries.map(e => [e.path, e]))
  assert.equal(byPath.size, entries.length, 'adresses uniques')
  for (const e of entries) {
    assert.equal(e.lang, pathLang(e.path) ?? 'fr', e.path)
    assert.match(e.updated, /^20\d\d-\d\d-\d\d$/, e.path)
    for (const a of e.alternates) {
      const target = byPath.get(a.path)
      assert.ok(target, `${e.path} : version ${a.path} absente`)
      assert.deepEqual(target.alternates, e.alternates, `${e.path} ↔ ${a.path} : versions non réciproques`)
    }
    if (e.alternates.length) {
      assert.deepEqual(e.alternates.map(a => a.hreflang), ['fr', 'en', 'x-default'], e.path)
      assert.ok(e.alternates.some(a => a.path === e.path), `${e.path} : se cite elle-même`)
    }
  }
  for (const p of PAGE_PAIRS) {
    assert.ok(byPath.has(p.fr) && byPath.has(p.en), p.fr)
    assert.ok((byPath.get(p.en)?.updated ?? '') >= p.updated, `${p.en} : pas plus ancienne que la française`)
  }
  for (const p of FR_ONLY_PAGES) assert.deepEqual(byPath.get(p.path)?.alternates, [], p.path)
  for (const g of guides) assert.ok(byPath.has(g.path), g.path)
})

test('plan du site : dates fixées dans le code, jamais après aujourd’hui (une date qui suit le build est ignorée)', () => {
  const today = new Date().toISOString().slice(0, 10)
  for (const e of entries) assert.ok(e.updated <= today, `${e.path} : lastmod ${e.updated} après le ${today}`)
  assert.deepEqual(publicEntries(guides).map(e => e.updated), entries.map(e => e.updated), 'mêmes dates à chaque calcul')
})

test('plan du site : XML avec chaque adresse, sa date et ses versions', () => {
  const xml = sitemapXml(SITE, entries)
  assert.match(xml, /^<\?xml version="1\.0" encoding="UTF-8"\?>\n<urlset xmlns="http:\/\/www\.sitemaps\.org\/schemas\/sitemap\/0\.9" xmlns:xhtml="http:\/\/www\.w3\.org\/1999\/xhtml">/)
  const blocks = [...xml.matchAll(/<url>([\s\S]*?)<\/url>/g)].map(([, b]) => b)
  assert.equal(blocks.length, entries.length)
  entries.forEach((e, i) => {
    assert.ok(blocks[i].includes(`<loc>${SITE}${e.path}</loc><lastmod>${e.updated}</lastmod>`), e.path)
    const links = [...blocks[i].matchAll(/<xhtml:link rel="alternate" hreflang="([^"]+)" href="([^"]+)" \/>/g)].map(([, h, href]) => ({ hreflang: h, path: href.slice(SITE.length) }))
    assert.deepEqual(links, e.alternates, e.path)
  })
  assert.ok(xml.includes(`<loc>${SITE}/</loc>`))
})

test('robots.txt ouvre les pages anglaises et la connexion ; llms.txt cite leurs adresses', () => {
  const robots = publicFile('robots.txt')
  for (const rule of ['/en$', '/en/']) assert.match(robots, new RegExp(`^Allow: ${rule.replace('$', '\\$')}$`, 'm'))
  // Connexion et inscription : servies en noindex (dist/app.html) ; bloquées ici, Google ne lirait pas ce noindex.
  const disallowed = [...robots.matchAll(/^Disallow: (\S+)$/gm)].map(([, p]) => p)
  for (const p of AUTH_PATHS) assert.ok(!disallowed.some(d => p.startsWith(d.replace(/\*.*$/, ''))), `${p} bloquée par robots.txt`)
  const llms = publicFile('llms.txt')
  for (const p of PAGE_PAIRS) assert.ok(llms.includes(`(${SITE}${p.en})`), `llms.txt : ${p.en}`)
})
