import { test } from 'node:test'
import assert from 'node:assert/strict'
import { byCategory, filterAccounts, importantOf, listTools, offCount, parseAccountKey, sectionsByGroup, toggleOff } from './notif-logic.ts'

const type = (key: string, category: string, level = 'info') => ({
  key, label: key, description: '', category, level, platforms: null, account_scoped: true, email_offered: false, always: [], channels: {},
}) as never
const acc = (key: string, name: string, mode = 'default', off: string[] = [], types = ['failed', 'comments']) => {
  const [platform, id] = key.split(':')
  return { key, platform, id: Number(id), name, avatar_url: null, org_id: null, needs_reconnect: false, mode, off, types } as never
}

test('outils de liste au nombre de comptes : 5 rien, 6 pastilles, 15 recherche, 50 sections', () => {
  assert.deepEqual(listTools(5), { chips: false, search: false, groups: false })
  assert.deepEqual(listTools(6), { chips: true, search: false, groups: false })
  assert.deepEqual(listTools(15), { chips: true, search: true, groups: false })
  assert.deepEqual(listTools(50), { chips: true, search: true, groups: true })
})

test('rubriques dans leur ordre, sans rubrique vide', () => {
  const cats = [{ key: 'important', label: 'Important' }, { key: 'communaute', label: 'Communauté' }, { key: 'securite', label: 'Sécurité' }]
  const out = byCategory([type('new_login', 'securite'), type('failed', 'important'), type('reconnect', 'important')], cats)
  assert.deepEqual(out.map(c => [c.key, c.types.map((x: { key: string }) => x.key)]), [['important', ['failed', 'reconnect']], ['securite', ['new_login']]])
})

test('« Seulement l’important » : types critiques ou importants que le compte peut produire', () => {
  const types = [type('failed', 'important', 'important'), type('reconnect', 'important', 'critique'), type('comments', 'communaute'),
    type('tiktok_inbox', 'publications', 'important')]
  assert.deepEqual(importantOf(acc('instagram:9', 'x', 'default', [], ['failed', 'reconnect', 'comments']), types).map((x: { key: string }) => x.key), ['failed', 'reconnect'])
})

test('Personnalisé : types coupés comptés, cochés et décochés', () => {
  assert.equal(offCount({ mode: 'custom', off: ['comments', 'gone'], types: ['failed', 'comments'] }), 1)
  assert.equal(offCount({ mode: 'none', off: [], types: ['failed'] }), 0)
  assert.deepEqual(toggleOff(['published'], 'comments', false), ['comments', 'published'])
  assert.deepEqual(toggleOff(['comments', 'published'], 'comments', true), ['published'])
})

test('?compte= : seulement une clé valide', () => {
  assert.equal(parseAccountKey('instagram:9'), 'instagram:9')
  assert.equal(parseAccountKey(' youtube:012 '), 'youtube:12')
  assert.equal(parseAccountKey('facebook:9'), 'facebook:9')
  assert.equal(parseAccountKey('threads:3'), 'threads:3')
  assert.equal(parseAccountKey('twitter:9'), null)
  assert.equal(parseAccountKey('instagram:abc'), null)
  assert.equal(parseAccountKey(null), null)
})

test('filtre des comptes : plateforme, réglés à part, recherche sans accents', () => {
  const list = [acc('tiktok:1', 'Élodie'), acc('instagram:2', 'Marc', 'none'), acc('tiktok:3', 'Hélène', 'custom', ['comments'])]
  const keys = (f: Parameters<typeof filterAccounts>[1]) => filterAccounts(list, f).map((a: { key: string }) => a.key)
  assert.deepEqual(keys({ platform: 'tiktok', special: false, q: '' }), ['tiktok:1', 'tiktok:3'])
  assert.deepEqual(keys({ platform: null, special: true, q: '' }), ['instagram:2', 'tiktok:3'])
  assert.deepEqual(keys({ platform: null, special: false, q: 'elo' }), ['tiktok:1'])
})

test('sections par groupe : par nom, compte dans chacun de ses groupes, « sans groupe » à la fin', () => {
  const list = [acc('tiktok:1', 'a'), acc('tiktok:2', 'b'), acc('youtube:3', 'c')]
  const groups = [{ id: 7, name: 'Zoé', accounts: [{ platform: 'tiktok', id: 1 }] },
    { id: 5, name: 'Alice', accounts: [{ platform: 'tiktok', id: 1 }, { platform: 'tiktok', id: 2 }] },
    { id: 9, name: 'Vide', accounts: [{ platform: 'instagram', id: 99 }] }]
  const out = sectionsByGroup(list, groups)
  assert.deepEqual(out.map(s => [s.id, s.accounts.map((a: { key: string }) => a.key)]), [[5, ['tiktok:1', 'tiktok:2']], [7, ['tiktok:1']], [null, ['youtube:3']]])
})
