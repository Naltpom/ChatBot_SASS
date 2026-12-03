// FICHIER COPIÉ depuis shared/cm-core/api-sharing.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Appels du partage : chemins, méthodes et corps EXACTS d'avant la mise en commun (transport factice), et lecture du
// jeton d'un lien d'invitation (repris de l'app).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { CallInit, Transport } from './api-base.ts'
import { groupShareCalls, invitationCalls, inviteToken, sharingCalls } from './api-sharing.ts'

function fake(reply: unknown = {}) {
  const sent: [string, string, string | undefined][] = []
  const t: Transport = {
    call: async <T>(path: string, init?: CallInit) => { sent.push([init?.method ?? 'GET', path, init?.body]); return reply as T },
    callPage: async <T>(path: string) => { sent.push(['PAGE', path, undefined]); return { items: [] as T[], next: null } },
  }
  return { api: { ...invitationCalls(t), ...groupShareCalls(t), ...sharingCalls(t) }, sent }
}

test('partage : personnes, partagé avec moi, quitter, donner accès', async () => {
  const { api, sent } = fake()
  await api.getSharingPeople()
  await api.setPersonRole('a+b@x.fr', 'editor')
  await api.setPersonRole('a@x.fr', 'viewer', [3, 4], false)
  await api.resendPerson('a@x.fr')
  await api.removeEverywhere('a@x.fr')
  await api.getSharedWithMe()
  await api.leaveShare(-3)
  await api.leaveShare(-3, 0)
  await api.giveAccess({ email: 'a@x.fr', role: 'admin', accounts: [], group_id: 5 })
  assert.deepEqual(sent, [
    ['GET', '/api/cm/sharing/people', undefined],
    ['PATCH', '/api/cm/sharing/people/a%2Bb%40x.fr', '{"role":"editor"}'],
    ['PATCH', '/api/cm/sharing/people/a%40x.fr', '{"role":"viewer","group_ids":[3,4],"keywords":false}'],
    ['POST', '/api/cm/sharing/people/a%40x.fr/resend', undefined],
    ['DELETE', '/api/cm/sharing/people/a%40x.fr', undefined],
    ['GET', '/api/cm/sharing/shared-with-me', undefined],
    ['POST', '/api/cm/sharing/leave', '{"org_id":-3}'],
    ['POST', '/api/cm/sharing/leave', '{"org_id":-3,"group_id":0}'],
    ['POST', '/api/cm/sharing/give', '{"email":"a@x.fr","role":"admin","accounts":[],"group_id":5}'],
  ])
})

test('partages d’un groupe, liens et invitations : un seul nom par appel, sans org_id pour le lien', async () => {
  const { api, sent } = fake()
  await api.getGroupShares(4)
  await api.addGroupShare(4, 'a@x.fr', 'viewer')
  await api.addGroupShare(4, 'a@x.fr', 'editor', true)
  await api.removeGroupShare(4, 9)
  await api.resendGroupShare(4, 9)
  await api.createInviteLink(4, 'editor')
  await api.revokeInviteLinks(4)
  await api.previewInviteLink('abc/def')
  await api.acceptInviteLink('abc')
  await api.getInvitations()
  await api.acceptInvitation(7)
  await api.declineInvitation(7)
  await api.requestEmailVerification()
  await api.saveDisplayName('Nathan')
  await api.accountAccess('tiktok', 2, null)
  await api.accountAccess('instagram', 2, -3)
  assert.deepEqual(sent, [
    ['GET', '/api/cm/groups/4/shares', undefined],
    ['POST', '/api/cm/groups/4/shares', '{"email":"a@x.fr","role":"viewer"}'],
    ['POST', '/api/cm/groups/4/shares', '{"email":"a@x.fr","role":"editor","keywords":true}'],
    ['DELETE', '/api/cm/groups/4/shares/9', undefined],
    ['POST', '/api/cm/groups/4/shares/9/resend', undefined],
    ['POST', '/api/cm/groups/4/invite-link', '{"role":"editor"}'],
    ['DELETE', '/api/cm/groups/4/invite-link', undefined],
    ['GET', '/api/cm/invite-links/abc%2Fdef', undefined],
    ['POST', '/api/cm/invite-links/abc/accept', undefined],
    ['GET', '/api/cm/invitations', undefined],
    ['POST', '/api/cm/invitations/7/accept', undefined],
    ['POST', '/api/cm/invitations/7/decline', undefined],
    ['POST', '/api/auth/verify-email/request', undefined],
    ['PATCH', '/api/cm/profile', '{"display_name":"Nathan"}'],
    ['GET', '/api/cm/shares/tiktok/2', undefined],
    ['GET', '/api/cm/shares/instagram/2?org_id=-3', undefined],
  ])
})

test('nom affiché : celui du profil, sinon vide', async () => {
  assert.equal(await fake({ display_name: 'Nathan' }).api.getDisplayName(), 'Nathan')
  assert.equal(await fake({ display_name: null }).api.getDisplayName(), '')
  const { api, sent } = fake({})
  await api.getDisplayName()
  assert.deepEqual(sent, [['GET', '/api/cm/profile', undefined]])
})

test('jeton d’un lien d’invitation collé', () => {
  const tok = 'AbCdEfGhIjKlMnOp_-12'
  assert.equal(inviteToken(`https://cm.chapote.fr/api/cm/join?t=${tok}`), tok)
  assert.equal(inviteToken(`chapotecm://join?x=1&t=${tok}`), tok)
  assert.equal(inviteToken(`  ${tok}  `), tok)
  assert.equal(inviteToken('court'), null)
  assert.equal(inviteToken('https://cm.chapote.fr/partage'), null)
})
