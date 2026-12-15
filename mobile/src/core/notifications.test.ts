// FICHIER COPIÉ depuis shared/cm-core/notifications.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { anyNotRead, notifLinks, notifUnread } from './notifications.ts'

const one = (url: unknown, label: unknown = 'Voir') => notifLinks({ links: [{ label, url }] })

test('lien https → externe, chemin /… → interne', () => {
  assert.deepEqual(one('https://www.instagram.com/p/abc/'), [{ label: 'Voir', url: 'https://www.instagram.com/p/abc/', external: true }])
  assert.deepEqual(one('/commentaires?vue=keyword'), [{ label: 'Voir', url: '/commentaires?vue=keyword', external: false }])
  assert.deepEqual(one('/'), [{ label: 'Voir', url: '/', external: false }])
})

test('adresses refusées : autre site, autre protocole, chemin relatif, pas une chaîne', () => {
  for (const url of [
    '//evil.example', '/\\evil.example', 'http://example.com', 'javascript:alert(1)', 'JavaScript:alert(1)', 'mailto:a@b.c',
    'commentaires', './commentaires', 'https://', 'https:///x', '', '   ', '/a b', 42, null, undefined, { url: '/x' },
  ]) assert.deepEqual(one(url), [], String(url))
})

test('2 liens au plus, libellé vide ou absent ignoré', () => {
  const links = notifLinks({
    links: [
      { label: '', url: '/a' },
      { label: '   ', url: '/b' },
      { url: '/c' },
      { label: 'Un', url: '/un' },
      { label: 'Deux', url: 'javascript:void(0)' },
      { label: 'Trois', url: 'https://example.com' },
      { label: 'Quatre', url: '/quatre' },
    ],
  })
  assert.deepEqual(links.map(l => l.label), ['Un', 'Trois'])
})

test('data sans liste de liens → []', () => {
  for (const data of [null, undefined, 'x', 3, [], {}, { links: null }, { links: 'https://example.com' }, { links: { label: 'a', url: '/a' } }]) {
    assert.deepEqual(notifLinks(data), [], JSON.stringify(data))
  }
  assert.deepEqual(notifLinks({ links: [null, 1, 'x'] }), [])
})

test('point « non lue » : ni lue, ni fermée, ni coupée par les réglages', () => {
  assert.equal(notifUnread({ read: false }), true)
  assert.equal(notifUnread({ read: false, state: 'open', muted: false }), true)
  assert.equal(notifUnread({ read: true }), false)
  assert.equal(notifUnread({ read: false, state: 'resolved' }), false)
  assert.equal(notifUnread({ read: false, state: 'expired' }), false)
  assert.equal(notifUnread({ read: false, muted: true }), false)
})

test('« Tout marquer comme lu » tant qu’une ligne n’est pas lue, même coupée ou fermée', () => {
  assert.equal(anyNotRead(null), false)
  assert.equal(anyNotRead([]), false)
  assert.equal(anyNotRead([{ read: true }]), false)
  assert.equal(anyNotRead([{ read: true }, { read: false, muted: true }]), true)
  assert.equal(anyNotRead([{ read: false, state: 'expired' }]), true)
})
