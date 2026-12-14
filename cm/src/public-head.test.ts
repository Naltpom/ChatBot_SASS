import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync } from 'node:fs'
import { FAQ } from './landing/faq.ts'
import { DESCRIPTION_MAX, TITLE_MAX } from './guides/guides.ts'
import { PLATFORM_LEGAL } from './legal/platform-legal.ts'
import { HOME_CATEGORY, HOME_FEATURES, homeJsonLd, OG_IMAGE_ALT, PAGE_HEADS, SITE } from './public-head.ts'
import { FR_ONLY_PAGES, PAGE_PAIRS } from './public-pages.ts'

// Textes passés à t() par variable : `npm run i18n:check` ne les voit pas. Dictionnaire réuni comme au chargement.
const dir = new URL('./lib/i18n/en/', import.meta.url)
const files = readdirSync(dir).filter(f => f.endsWith('.ts')).sort()
const EN: Record<string, string> = Object.assign({}, ...await Promise.all(files.map(async f => (await import(new URL(f, dir).href)).default)))

const frOnly = new Set(FR_ONLY_PAGES.map(p => p.path))
const legal = new Set(PLATFORM_LEGAL.map(p => `/legal/${p.slug}`))

test('une page d’en-tête par page française hors registre, et rien d’autre', () => {
  const expected = [...PAGE_PAIRS.map(p => p.fr).filter(p => !legal.has(p)), ...frOnly].sort()
  assert.deepEqual(Object.keys(PAGE_HEADS).sort(), expected)
})

test('version anglaise : chaque titre, description et texte de l’accueil traduit', () => {
  const texts = [
    ...Object.entries(PAGE_HEADS).filter(([path]) => !frOnly.has(path)).flatMap(([, h]) => [h.title, h.description]),
    ...HOME_FEATURES, OG_IMAGE_ALT, HOME_CATEGORY,
  ]
  assert.deepEqual(texts.filter(s => !EN[s]), [])
})

test('titres et descriptions anglais dans les limites des moteurs de recherche, requête avant la marque', () => {
  const heads = [
    ...Object.entries(PAGE_HEADS).filter(([path]) => !frOnly.has(path)).map(([path, h]) => [path, EN[h.title], EN[h.description]]),
    ...PLATFORM_LEGAL.map(p => [p.slug, `${EN[p.title]} · Chapote CM`, EN[p.description]]),
  ]
  for (const [path, title, description] of heads) {
    assert.ok(title.length <= TITLE_MAX, `${path} : titre de ${title.length} caractères`)
    assert.ok(description.length <= DESCRIPTION_MAX, `${path} : description de ${description.length} caractères`)
  }
  assert.equal(EN[PAGE_HEADS['/'].title], 'Chapote CM · Free social media scheduler for all your networks')
})

test('accueil : données structurées dans la langue de la page, FAQ déclarée telle que donnée', () => {
  const tr = (s: string) => EN[s] ?? s
  const faqEn = FAQ.map(([q, a]) => [tr(q), tr(a)] as const)
  const fr = homeJsonLd(SITE, 'fr', s => s, FAQ)
  const en = homeJsonLd(SITE, 'en', tr, faqEn)
  const node = (ld: typeof fr, type: string) => ld['@graph'].find(n => n['@type'] === type) as Record<string, unknown>
  assert.deepEqual(fr['@graph'].map(n => n['@type']), ['WebSite', 'Organization', 'SoftwareApplication', 'FAQPage'])
  assert.equal(node(fr, 'WebSite')['@id'], `${SITE}/#website`)
  assert.equal(node(fr, 'WebSite').inLanguage, 'fr-FR')
  assert.equal(node(fr, 'SoftwareApplication').description, PAGE_HEADS['/'].description)
  assert.equal(node(en, 'WebSite').inLanguage, 'en')
  assert.equal(node(en, 'WebSite').url, `${SITE}/en`)
  assert.equal(node(en, 'FAQPage').inLanguage, 'en')
  assert.equal(node(en, 'SoftwareApplication')['@id'], node(fr, 'SoftwareApplication')['@id'])
  assert.deepEqual(node(en, 'SoftwareApplication').featureList, HOME_FEATURES.map(tr))
  const questions = (node(en, 'FAQPage').mainEntity as { name: string; acceptedAnswer: { text: string } }[]).map(q => [q.name, q.acceptedAnswer.text])
  assert.deepEqual(questions, faqEn)
})
