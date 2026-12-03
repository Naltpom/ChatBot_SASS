// Threads et Pages Facebook dans la fiche d'une publication (nature, texte modifiable, lien, textes à copier) et noms
// des images du téléphone. Natures, réglages par réseau, problèmes, corps envoyé et récapitulatif de la nouvelle
// publication : règles communes avec le site, testées dans shared/cm-core/compose-*.test.ts et composer.test.ts.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { imageNameOf } from './compose.ts'
import { diffsOf, editableText, isVideoPost, kindLabel, linkOk, manualTexts } from './sheet.ts'

test('nom d’une image du téléphone', () => {
  assert.equal(imageNameOf('file:///x/IMG_1', null, 'image/png'), 'IMG_1.png')
  assert.equal(imageNameOf('file:///x/photo.jpeg', null, null), 'photo.jpeg')
  assert.equal(imageNameOf('content://x/123', 'plage.png'), 'plage.png')
})

test('fiche : nature, texte modifiable, lien, textes à copier', () => {
  assert.equal(kindLabel({ kind: 'video' }), null)
  assert.equal(kindLabel({}), null)
  assert.equal(kindLabel({ kind: 'text' }), 'Texte')
  assert.equal(kindLabel({ kind: 'carousel', item_count: 3 }), 'Carrousel · 3 éléments')
  assert.equal(isVideoPost({}), true)
  assert.equal(isVideoPost({ kind: 'image' }), false)
  assert.deepEqual(editableText({ platform: 'threads', options: {} }), { key: 'text', label: 'Texte Threads', max: 500 })
  assert.equal(editableText({ platform: 'facebook', options: {} })?.key, 'description')
  assert.equal(linkOk('threads', 'https://www.threads.com/@kiwi/post/DAbc12'), true)
  assert.equal(linkOk('threads', 'https://www.instagram.com/reel/DAbc12/'), false)
  assert.equal(linkOk('facebook', 'https://www.facebook.com/reel/123'), true)
  assert.equal(linkOk('facebook', 'https://www.tiktok.com/@a/video/1'), false)
  assert.deepEqual(manualTexts({ platform: 'threads', options: { text: 'Salut' } } as any, ''), [['Texte', 'Salut']])
  assert.deepEqual(manualTexts({ platform: 'facebook', options: { link: 'https://x.fr' } } as any, 'Commun'), [['Description', 'Commun'], ['Lien', 'https://x.fr']])
  const item: any = { kind: 'target', platform: 'threads', status: 'SCHEDULED', options: { text: 'Propre', reply_control: 'followers_only', topic_tag: 'piano' } }
  assert.deepEqual(diffsOf(item, 'Commun'), [['Texte', 'Propre'], ['Qui peut répondre', 'Vos abonnés'], ['Sujet', 'piano']])
  assert.deepEqual(diffsOf({ ...item, platform: 'facebook', options: { description: 'Commun', format: 'reel' } }, 'Commun'), [['Format', 'Reel']])
})
