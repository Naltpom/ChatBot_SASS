// FICHIER COPIÉ depuis shared/cm-core/api-paths.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  absoluteUrl, accountsAllPath, assetStreamPath, coverPath, erasePath, groupAvatarPath, mediaUrl, partPath, postThumbnailPath,
  postVideoPath, storagePath, withOrg,
} from './api-paths.ts'

test('adresses des comptes et du Drive', () => {
  assert.equal(accountsAllPath(), '/api/cm/accounts?scope=all&disconnected=1')
  assert.equal(storagePath(null), '/api/cm/drive/storages')
  assert.equal(storagePath(-3), '/api/cm/drive/storages?org_id=-3')
  assert.equal(erasePath({ platform: 'tiktok', id: 7, org_id: -3 }, '/code', 'future'), '/api/cm/accounts/tiktok/7/erase/code?org_id=-3&posts=future')
  assert.equal(erasePath({ platform: 'youtube', id: 2 }), '/api/cm/accounts/youtube/2/erase')
})

test('médias d’une publication et de la bibliothèque', () => {
  assert.equal(postThumbnailPath(12), '/api/cm/posts/12/thumbnail')
  assert.equal(postVideoPath(12), '/api/cm/posts/12/video')
  assert.equal(assetStreamPath({ id: 5 }), '/api/cm/assets/5/stream')
  assert.equal(assetStreamPath({ id: 5, stream: null }), '/api/cm/assets/5/stream')
  assert.equal(assetStreamPath({ id: 5, stream: '/s/5' }), '/s/5')
})

test('withOrg : ajoute le tiroir s’il manque, jamais deux fois', () => {
  assert.equal(withOrg('/api/x', null), '/api/x')
  assert.equal(withOrg('/api/x', undefined), '/api/x')
  assert.equal(withOrg('/api/x', 7), '/api/x?org_id=7')
  assert.equal(withOrg('/api/x?a=1', -3), '/api/x?a=1&org_id=-3')
  assert.equal(withOrg('/api/x?org_id=2', 7), '/api/x?org_id=2')
  assert.equal(withOrg('/api/x?a=1&org_id=2', 7), '/api/x?a=1&org_id=2')
})

test('absoluteUrl : l’hôte de l’API devant un chemin, adresse absolue gardée', () => {
  assert.equal(absoluteUrl('https://cm.chapote.fr', '/api/cm/assets/3/stream'), 'https://cm.chapote.fr/api/cm/assets/3/stream')
  assert.equal(absoluteUrl('https://cm.chapote.fr/', 'api/x'), 'https://cm.chapote.fr/api/x')
  assert.equal(absoluteUrl('https://cm.chapote.fr/', 'https://x.y/z'), 'https://x.y/z')
  assert.equal(absoluteUrl('https://cm.chapote.fr', 'http://x.y/z'), 'http://x.y/z')
})

test('mediaUrl joins the API host, keeps absolute URLs, adds the space', () => {
  assert.equal(mediaUrl('https://cm.chapote.fr', '/api/cm/assets/3/stream'), 'https://cm.chapote.fr/api/cm/assets/3/stream')
  assert.equal(mediaUrl('https://cm.chapote.fr/', '/api/x', 7), 'https://cm.chapote.fr/api/x?org_id=7')
  assert.equal(mediaUrl('https://cm.chapote.fr', '/api/x?a=1', 7), 'https://cm.chapote.fr/api/x?a=1&org_id=7')
  assert.equal(mediaUrl('https://cm.chapote.fr', '/api/x?org_id=2', 7), 'https://cm.chapote.fr/api/x?org_id=2')
  assert.equal(mediaUrl('https://cm.chapote.fr', 'https://cdn.example/x.jpg'), 'https://cdn.example/x.jpg')
  assert.equal(mediaUrl('https://cm.chapote.fr', null), null)
  assert.equal(mediaUrl('https://cm.chapote.fr', ''), null)
})

test('envois : morceaux, élément de carrousel, couverture, photo de groupe', () => {
  assert.equal(partPath(9, 0), '/api/cm/posts/9/parts/0')
  assert.equal(partPath(9, 3, null), '/api/cm/posts/9/parts/3')
  assert.equal(partPath(9, 3, 0), '/api/cm/posts/9/items/0/parts/3')
  assert.equal(partPath(9, 1, 2), '/api/cm/posts/9/items/2/parts/1')
  assert.equal(coverPath(9), '/api/cm/posts/9/cover')
  assert.equal(groupAvatarPath(4), '/api/cm/groups/4/avatar')
})
