import { test } from 'node:test'
import assert from 'node:assert/strict'
import { appPathFor, appRoute, clipNotifPath } from './web-route.ts'

test('pages du site vers les écrans de l’app, paramètres compris', () => {
  assert.equal(appRoute('https://cm.chapote.fr/partage'), '/people')
  assert.equal(appRoute('https://cm.chapote.fr/partage?invitation=12'), '/people?invitation=12')
  assert.equal(appRoute('https://cm.chapote.fr/partage?groupe=3&vue=groupes'), '/people?group=3&view=groupes')
  assert.equal(appPathFor('/partage?personne=a%40b.fr'), '/people?person=a%40b.fr')
  assert.equal(appPathFor('/comptes?compte=tiktok:12'), '/account-sheet/tiktok:12')
  assert.equal(appPathFor('/accounts?reconnect=youtube:4#youtube'), '/accounts?reconnect=youtube%3A4')
  assert.equal(appPathFor('/comptes?compte=bad'), '/accounts')
  assert.equal(appPathFor('/comptes?compte=threads:12'), '/account-sheet/threads:12')
  assert.equal(appPathFor('/reglages/notifications?compte=facebook:7'), '/settings/notifications?account=facebook%3A7')
  assert.equal(appPathFor('/reglages/notifications?compte=instagram:9'), '/settings/notifications?account=instagram%3A9')
  assert.equal(appPathFor('/reglages/securite#appareils'), '/settings/security?bloc=appareils')
  assert.equal(appPathFor('/reglages/securite'), '/settings/security')
  assert.equal(appPathFor('/reglages/stockage'), '/storage')
  assert.equal(appPathFor('/quoi-de-neuf'), '/whats-new')
  assert.equal(appPathFor('/videos/7'), '/video/7')
  assert.equal(appRoute('https://cm.chapote.fr'), '/')
  assert.equal(appRoute('https://cm.chapote.fr/?x=1'), '/')
  assert.equal(appRoute('https://cm.chapote.fr/promo'), null)
  assert.equal(appRoute('https://chapote.fr/partage'), null)
})

test('pages Proto Cut du site vers les écrans Clip de l’app', () => {
  const id = '20261204-141530-a1b2c3'
  assert.equal(appPathFor('/admin/proto-cut'), '/clip')
  assert.equal(appPathFor('/admin/proto-cut/'), '/clip')
  assert.equal(appPathFor('/admin/proto-cut?onglet=projets'), '/clip?onglet=projets')
  assert.equal(appPathFor('/admin/proto-cut?onglet=reglages'), '/clip?onglet=reglages')
  assert.equal(appPathFor('/admin/proto-cut?onglet=inconnu'), '/clip')
  assert.equal(appPathFor('/admin/proto-cut/12'), '/clip/12')
  assert.equal(appPathFor(`/admin/proto-cut/${id}`), `/clip/${id}`)
  assert.equal(appPathFor(`/admin/proto-cut/${id}?onglet=projets`), `/clip/${id}`)
  assert.equal(appPathFor('/admin/proto-cut/a_b'), null)
  assert.equal(appPathFor('/admin/proto-cut/12/clips'), null)
  assert.equal(appRoute(`https://cm.chapote.fr/admin/proto-cut/${id}`), `/clip/${id}`)
  assert.equal(appRoute('https://cm.chapote.fr/admin/proto-cut/12'), '/clip/12')
})

test('pages Podcasts du site : Mes réseaux, fiche de l’émission, Stats', () => {
  assert.equal(appPathFor('/podcasts'), '/accounts')
  assert.equal(appPathFor('/podcasts/'), '/accounts')
  assert.equal(appPathFor('/podcasts/12'), '/account-sheet/podcast:12')
  assert.equal(appPathFor('/podcasts/12?episode=34'), '/account-sheet/podcast:12')
  assert.equal(appPathFor('/stats/podcasts'), '/stats')
  assert.equal(appPathFor('/podcasts/abc'), null)
  assert.equal(appPathFor('/podcasts/12345678901'), null)
  assert.equal(appPathFor('/podcasts/12/episodes'), null)
  assert.equal(appPathFor('/comptes?compte=podcast:12'), '/account-sheet/podcast:12')
  assert.equal(appRoute('https://cm.chapote.fr/podcasts/12?episode=34'), '/account-sheet/podcast:12')
})

test('notification Clip Maker : projet, lien, sinon la liste', () => {
  const id = '20261204-141530-a1b2c3'
  assert.equal(clipNotifPath({ job_id: id }), `/clip/${id}`)
  assert.equal(clipNotifPath({ job_id: 12 }), '/clip/12')
  assert.equal(clipNotifPath({ job_id: 0 }), '/clip')
  assert.equal(clipNotifPath({ job_id: 1.5 }), '/clip')
  assert.equal(clipNotifPath({ job_id: '../x' }), '/clip')
  assert.equal(clipNotifPath({ job_id: '' }), '/clip')
  assert.equal(clipNotifPath({ link: `/admin/proto-cut/${id}` }), `/clip/${id}`)
  assert.equal(clipNotifPath({ job_id: '../x', link: '/admin/proto-cut/7' }), '/clip/7')
  assert.equal(clipNotifPath({ link: '/partage' }), '/clip')
  assert.equal(clipNotifPath({ link: 42 }), '/clip')
  assert.equal(clipNotifPath({}), '/clip')
})
