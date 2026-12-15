import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { PLATFORM_IDS } from '../core/socle/platforms.ts'
import { META } from '../core/apps/accueil/landing/features.ts'
import EN from '../lib/i18n/en/legal-platforms.ts'
import {
  accessNotice, headingId, isLegalPath, legalEnPath, legalFiles, legalPath, PLATFORM_LEGAL, platformLegalBySlug, splitAfterSection,
} from './platform-legal.ts'
import { publicEntries } from '../public-pages.ts'

const read = (rel: string) => readFileSync(new URL(rel, import.meta.url), 'utf8')
const texts = PLATFORM_LEGAL.flatMap(p => {
  const f = legalFiles(p.network)
  return [{ page: p, file: f.fr, md: read(f.fr), lang: 'fr' }, { page: p, file: f.en, md: read(f.en), lang: 'en' }]
})
// Code postal français ou mention d'une voie : les pages de réseau ne donnent qu'un e-mail.
const POSTAL = /\b\d{5}\b|\b(?:rue|avenue|boulevard|chemin|impasse|allée)\b/i

test('chaque page a ses textes FR et EN non vides, avec un titre, une date et un lien /privacy', () => {
  for (const { file, md, lang } of texts) {
    assert.ok(md.trim().length > 500, file)
    assert.match(md, /^# \S/m, `${file} : titre H1`)
    const date = lang === 'fr' ? /^Dernière mise à jour : \d{1,2} \p{L}+ 20\d\d\.$/mu : /^Last updated: [A-Z][a-z]+ \d{1,2}, 20\d\d\.$/m
    assert.match(md, date, `${file} : date de mise à jour`)
    assert.match(md, /\]\(\/privacy[#)]/, `${file} : lien vers /privacy`)
  }
})

test('contact par e-mail, aucune adresse postale', () => {
  for (const { file, md } of texts) {
    assert.match(md, /\(mailto:[^)\s]+@chapote\.fr\)/, `${file} : e-mail de contact`)
    assert.doesNotMatch(md, POSTAL, `${file} : adresse postale`)
  }
})

test('une page par plateforme du registre, dans son ordre, puis Twitch', () => {
  assert.deepEqual(PLATFORM_LEGAL.map(p => p.network), [...PLATFORM_IDS, 'twitch'])
})

test('chaque page est dans le plan du site, en français et en anglais', () => {
  const paths = publicEntries([]).map(e => e.path)
  for (const p of PLATFORM_LEGAL) {
    assert.ok(paths.includes(legalPath(p.slug)), p.slug)
    assert.ok(paths.includes(legalEnPath(p.network)), p.slug)
  }
})

test('pages Meta : application « Chapote Publisher » et état de l’accès', () => {
  for (const { page, file, md } of texts) {
    if (!META.includes(page.network as typeof META[number])) continue
    assert.match(md, /Chapote Publisher/, file)
    assert.ok(accessNotice(page.network), page.slug)
  }
})

test('slugs uniques, de la forme <réseau>-confidentialite, réseau connu', () => {
  const slugs = PLATFORM_LEGAL.map(p => p.slug)
  assert.equal(new Set(slugs).size, slugs.length)
  assert.equal(new Set(PLATFORM_LEGAL.map(p => p.network)).size, PLATFORM_LEGAL.length)
  for (const p of PLATFORM_LEGAL) {
    assert.equal(p.slug, `${p.network}-confidentialite`)
    assert.ok((PLATFORM_IDS as readonly string[]).includes(p.network) || p.network === 'twitch', p.network)
    assert.equal(platformLegalBySlug(p.slug), p)
  }
  assert.equal(platformLegalBySlug('inconnue-confidentialite'), null)
  assert.equal(platformLegalBySlug(undefined), null)
})

test('titres, descriptions et états d’accès traduits en anglais', () => {
  for (const p of PLATFORM_LEGAL) {
    assert.ok(EN[p.title], p.title)
    assert.ok(EN[p.description], p.description)
    assert.ok(p.description.length <= 200, `${p.slug} : description courte`)
  }
  for (const access of ['standard', 'avance'] as const) {
    const n = accessNotice('instagram', access)
    assert.ok(n && EN[n], `${access} : ${n}`)
  }
  for (const audit of ['en_revue', 'accepte'] as const) {
    const n = accessNotice('tiktok', 'standard', audit)
    assert.ok(n && EN[n], `${audit} : ${n}`)
  }
})

test('état de l’accès : réseaux Meta et TikTok seulement, et différent une fois la validation passée', () => {
  for (const network of META) {
    assert.notEqual(accessNotice(network, 'standard'), accessNotice(network, 'avance'))
  }
  assert.notEqual(accessNotice('tiktok', 'standard', 'en_revue'), accessNotice('tiktok', 'standard', 'accepte'))
  for (const network of ['youtube', 'linkedin', 'podcast', 'twitch'] as const) assert.equal(accessNotice(network), null)
})

test('TikTok : brouillon ou privé tant que l’audit est en revue, sans date promise', () => {
  const pending = accessNotice('tiktok', 'standard', 'en_revue') ?? ''
  assert.match(pending, /brouillon/)
  assert.match(pending, /privé/)
  assert.match(pending, /aucune date/)
  assert.doesNotMatch(accessNotice('tiktok', 'standard', 'accepte') ?? '', /brouillon|privé/)
  assert.equal(accessNotice('tiktok', 'avance', 'en_revue'), pending)
  const md = read(legalFiles('tiktok').fr)
  assert.match(md, /brouillon/)
  assert.match(md, /privé/)
})

test('YouTube : services d’API de YouTube, conditions, règles de Google, révocation et utilisation limitée', () => {
  const urls = ['https://www.youtube.com/t/terms', 'https://policies.google.com/privacy',
    'https://myaccount.google.com/permissions', 'https://developers.google.com/terms/api-services-user-data-policy']
  const f = legalFiles('youtube')
  const fr = read(f.fr)
  const en = read(f.en)
  assert.match(fr, /Chapote CM utilise les services d'API de YouTube/)
  assert.match(fr, /utilisation limitée/)
  assert.match(en, /Chapote CM uses YouTube API Services/)
  assert.match(en, /Limited Use/)
  for (const url of urls) {
    assert.ok(fr.includes(`](${url})`), `FR : ${url}`)
    assert.ok(en.includes(`](${url})`), `EN : ${url}`)
  }
})

test('autorisations : chaque page de réseau cite les autorisations demandées par l’API', () => {
  const scopes: Partial<Record<string, string[]>> = {
    tiktok: ['user.info.basic', 'video.upload', 'video.publish'],
    youtube: ['https://www.googleapis.com/auth/youtube.upload', 'https://www.googleapis.com/auth/youtube.readonly',
      'https://www.googleapis.com/auth/youtube.force-ssl'],
    linkedin: ['openid', 'profile', 'w_member_social'],
    twitch: ['channel:manage:clips'],
  }
  for (const { page, file, md } of texts) {
    for (const scope of scopes[page.network] ?? []) assert.ok(md.includes(`\`${scope}\``), `${file} : ${scope}`)
  }
})

test('/privacy §8 (FR et EN) mène à chaque page de réseau du registre', () => {
  for (const file of ['privacy.md', 'privacy.en.md']) {
    const md = read(file)
    const s8 = md.slice(md.search(/^## 8\. /m), md.search(/^## 9\. /m))
    for (const p of PLATFORM_LEGAL) assert.ok(s8.includes(`](${legalPath(p.slug)})`), `${file} : ${p.slug}`)
  }
})

test('/terms §1 (FR et EN) cite LinkedIn', () => {
  for (const file of ['terms.md', 'terms.en.md']) {
    const md = read(file)
    assert.match(md.slice(md.search(/^## 1\. /m), md.search(/^## 2\. /m)), /LinkedIn/, file)
  }
})

test('adresses : toute page sous /legal/ est publique, le reste non', () => {
  assert.equal(legalPath('instagram-confidentialite'), '/legal/instagram-confidentialite')
  assert.equal(isLegalPath('/legal/instagram-confidentialite'), true)
  assert.equal(isLegalPath('/legal/inconnue'), true)
  assert.equal(isLegalPath('/en/legal/tiktok-privacy'), true)
  assert.equal(isLegalPath('/legalite'), false)
  assert.equal(isLegalPath('/privacy'), false)
})

test('ancres des titres : numéro retiré, sans accents ni ponctuation', () => {
  assert.equal(headingId('6. Retirer l\'accès'), 'retirer-l-acces')
  assert.equal(headingId('2. Autorisations demandées'), 'autorisations-demandees')
  assert.equal(headingId('9. Conditions et politique d\'Instagram'), 'conditions-et-politique-d-instagram')
})

test('section coupée à sa fin : sous-titres gardés, suite à part, rien si le titre manque', () => {
  const md = '# Titre\n\n## 9. Vos droits\n\nDroits.\n\n## 10. Cookies\n\nTexte.\n\n### PostHog\n\nMesure.\n\n## 11. Contact\n\nFin.'
  assert.deepEqual(splitAfterSection(md, 'cookies'), [
    '# Titre\n\n## 9. Vos droits\n\nDroits.\n\n## 10. Cookies\n\nTexte.\n\n### PostHog\n\nMesure.\n',
    '## 11. Contact\n\nFin.',
  ])
  assert.deepEqual(splitAfterSection('## 10. Cookies\n\nTexte.', 'cookies'), ['## 10. Cookies\n\nTexte.', ''])
  assert.equal(splitAfterSection('## 3. Cookies de mesure\n\nTexte.', 'cookies'), null)
  assert.equal(splitAfterSection('### Cookies\n\nTexte.', 'cookies'), null)
})
