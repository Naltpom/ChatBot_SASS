// FICHIER COPIÉ depuis shared/cm-core/api-library.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Appels de la bibliothèque (dossiers reliés, vidéos, brouillons automatiques, propositions, identités Google) :
// chemins, méthodes et corps EXACTS d'avant la mise en commun (transport factice).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { CallInit, Transport } from './api-base.ts'
import { libraryCalls, type Recipe } from './api-library.ts'

function fake() {
  const sent: [string, string, string | undefined][] = []
  const t: Transport = {
    call: async <T>(path: string, init?: CallInit) => { sent.push([init?.method ?? 'GET', path, init?.body]); return {} as T },
    callPage: async <T>(path: string) => { sent.push(['PAGE', path, undefined]); return { items: [] as T[], next: null } },
  }
  return { api: libraryCalls(t), sent }
}

test('dossiers reliés et vidéos', async () => {
  const { api, sent } = fake()
  await api.getRobot()
  await api.getSources(-2)
  await api.addSource(null, 'https://drive.google.com/x', 3)
  await api.patchSource(-2, 7, { clear_group: true })
  await api.scanSource(null, 7)
  await api.removeSource(-2, 7)
  await api.getFolders(null, 7, '')
  await api.getFolders(-2, 7, 'A/B')
  await api.getAssetsPage(-2, { source_id: 7, state: 'new', q: 'clair', cursor: null, folder: '/' })
  await api.getAssetsPage(null, { sort: 'name', order: 'asc', limit: 50, cursor: 'c2' })
  await api.getAsset(-2, 11)
  await api.patchAsset(null, 11, { title: 'T' })
  assert.deepEqual(sent, [
    ['GET', '/api/cm/library/robot', undefined],
    ['GET', '/api/cm/sources?org_id=-2', undefined],
    ['POST', '/api/cm/sources', '{"org_id":null,"url":"https://drive.google.com/x","group_id":3}'],
    ['PATCH', '/api/cm/sources/7?org_id=-2', '{"clear_group":true}'],
    ['POST', '/api/cm/sources/7/scan', undefined],
    ['DELETE', '/api/cm/sources/7?org_id=-2', undefined],
    ['GET', '/api/cm/sources/7/folders', undefined],
    ['GET', '/api/cm/sources/7/folders?org_id=-2&path=A%2FB', undefined],
    ['PAGE', '/api/cm/assets?org_id=-2&source_id=7&state=new&q=clair&folder=%2F', undefined],
    ['PAGE', '/api/cm/assets?sort=name&order=asc&limit=50&cursor=c2', undefined],
    ['GET', '/api/cm/assets/11?org_id=-2', undefined],
    ['PATCH', '/api/cm/assets/11', '{"title":"T"}'],
  ])
})

test('brouillons automatiques, propositions, identités Google', async () => {
  const { api, sent } = fake()
  const recipe = { version: 1 } as Recipe
  await api.analyzeSource(-2, 7)
  await api.previewRecipe(null, 7, recipe)
  await api.saveRecipe(-2, 7, recipe, true, false)
  await api.getProposalsPage({ org: null, group: 3 })
  await api.getProposalsPage(null, 'c1')
  await api.getProposalCount({ org: null, group: null, scope: 'all' })
  await api.getProposal(-2, 4)
  await api.archiveProposals(null)
  await api.archiveProposals(-2, 7)
  await api.dismissProposal(-2, 4)
  await api.launchProposal(4, 'sig')
  await api.getIdentities()
  await api.addIdentity('jwt')
  await api.removeIdentity(2)
  assert.deepEqual(sent, [
    ['POST', '/api/cm/sources/7/analyze?org_id=-2', undefined],
    ['POST', '/api/cm/sources/7/recipe/preview', '{"recipe":{"version":1}}'],
    ['PUT', '/api/cm/sources/7/recipe?org_id=-2', '{"recipe":{"version":1},"auto_drafts":true,"backlog":false}'],
    ['PAGE', '/api/cm/proposals?group_id=3&limit=30', undefined],
    ['PAGE', '/api/cm/proposals?limit=30&cursor=c1', undefined],
    ['GET', '/api/cm/proposals/count?scope=all', undefined],
    ['GET', '/api/cm/proposals/4?org_id=-2', undefined],
    ['POST', '/api/cm/proposals/archive', '{"source_id":null}'],
    ['POST', '/api/cm/proposals/archive?org_id=-2', '{"source_id":7}'],
    ['POST', '/api/cm/proposals/4/dismiss?org_id=-2', undefined],
    ['POST', '/api/cm/proposals/4/launch', '{"s":"sig"}'],
    ['GET', '/api/cm/google-identities', undefined],
    ['POST', '/api/cm/google-identities', '{"credential":"jwt"}'],
    ['DELETE', '/api/cm/google-identities/2', undefined],
  ])
})
