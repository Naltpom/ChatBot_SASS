import { test } from 'node:test'
import assert from 'node:assert/strict'
import { mcpAccessStateText, mcpGlobalStateText, mcpNoteChanged } from './mcp-logic.ts'
import { adminFeaturePath, adminUserFeaturePath } from '../../../core/socle/mcp-access.ts'

test('interrupteur global : jamais réglé = coupé, sinon état et date', () => {
  assert.deepEqual(mcpGlobalStateText({ enabled: false, updated_at: null }), { text: 'Jamais allumé : coupé', date: null })
  assert.deepEqual(mcpGlobalStateText({ enabled: true, updated_at: 'x' }), { text: 'Allumé le {date}', date: 'x' })
  assert.deepEqual(mcpGlobalStateText({ enabled: false, updated_at: 'x' }), { text: 'Coupé le {date}', date: 'x' })
})

test('« MCP disponible » : jamais réglé, allumé ou éteint avec la date', () => {
  assert.deepEqual(mcpAccessStateText(undefined), { text: 'Jamais allumé', date: null })
  assert.deepEqual(mcpAccessStateText({ enabled: false, updated_at: null }), { text: 'Jamais allumé', date: null })
  assert.deepEqual(mcpAccessStateText({ enabled: true, updated_at: 'x' }), { text: 'Allumé le {date}', date: 'x' })
  assert.deepEqual(mcpAccessStateText({ enabled: false, updated_at: 'x' }), { text: 'Éteint le {date}', date: 'x' })
})

test('note de l’interrupteur global modifiée : espaces autour ignorés, coupée comme à l’envoi', () => {
  assert.equal(mcpNoteChanged({ note: null }, '  '), false)
  assert.equal(mcpNoteChanged({ note: 'a' }, ' a '), false)
  assert.equal(mcpNoteChanged({ note: 'a' }, ''), true)
  assert.equal(mcpNoteChanged({ note: 'x'.repeat(300) }, 'x'.repeat(400)), false)
})

test('un réglage MCP vise le canal mcp, jamais celui de l’app', () => {
  assert.equal(adminUserFeaturePath(7, 'flags', 'mcp'), '/api/cm/admin/users/7/features/flags?channel=mcp')
  assert.equal(adminFeaturePath('platform_tiktok', 'mcp'), '/api/cm/admin/features/platform_tiktok?channel=mcp')
  assert.equal(adminUserFeaturePath(7, 'flags'), '/api/cm/admin/users/7/features/flags')
})
