import { test } from 'node:test'
import assert from 'node:assert/strict'
import { enPath, hreflangLinks, OG_LOCALE, pathLang } from './lang-path.ts'

test('langue de l’adresse : anglais sous /en, français sur les racines à version anglaise, sinon le réglage', () => {
  assert.equal(pathLang('/en'), 'en')
  assert.equal(pathLang('/en/'), 'en')
  assert.equal(pathLang('/en/guides/schedule-tiktok-videos'), 'en')
  assert.equal(pathLang('/guides'), 'fr')
  assert.equal(pathLang('/guides/programmer-video-tiktok'), 'fr')
  assert.equal(pathLang('/alternatives/metricool/'), 'fr')
  assert.equal(pathLang('/'), null)
  assert.equal(pathLang('/planning'), null)
  assert.equal(pathLang('/english'), null)
  assert.equal(pathLang('/guidesx'), null)
  assert.equal(pathLang('/fonctionnalites', ['/fonctionnalites']), 'fr')
})

test('adresse anglaise d’une page française au même chemin', () => {
  assert.equal(enPath('/'), '/en')
  assert.equal(enPath('/fonctionnalites'), '/en/fonctionnalites')
})

test('hreflang : les deux versions et x-default sur la française, rien sans version anglaise', () => {
  assert.deepEqual(hreflangLinks('/guides/a', '/en/guides/b'), [
    { hreflang: 'fr', path: '/guides/a' }, { hreflang: 'en', path: '/en/guides/b' }, { hreflang: 'x-default', path: '/guides/a' },
  ])
  assert.deepEqual(hreflangLinks('/guides/a', null), [])
  assert.deepEqual(OG_LOCALE, { fr: 'fr_FR', en: 'en_US' })
})
