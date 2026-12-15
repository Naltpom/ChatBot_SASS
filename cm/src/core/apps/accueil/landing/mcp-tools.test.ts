// FICHIER COPIÉ depuis shared/cm-core/apps/accueil/landing/mcp-tools.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { MCP_TOOL_APPS } from '../../../socle/mcp-access.ts'
import { MCP_TOOLS, MCP_TOOLS_TEXTS, mcpToolSections, mcpToolsOf } from './mcp-tools.ts'

test('instantané : noms uniques, préfixe de l’app, niveau connu, libellé court', () => {
  const names = MCP_TOOLS.map(x => x.name)
  assert.equal(new Set(names).size, names.length)
  for (const x of MCP_TOOLS) {
    if (x.app) assert.ok(x.name.startsWith(`${x.app}_`), `${x.name} : préfixe de l’app ${x.app}`)
    assert.ok(x.level === 'read' || x.level === 'write', x.name)
    assert.ok(x.label.trim() && x.label.length <= 100, `${x.name} : libellé vide ou trop long`)
    assert.ok(!x.label.includes(x.name), `${x.name} : le libellé ne répète pas le nom technique`)
  }
})

test('sections : chaque outil d’app une seule fois, Content puis Community, lecture puis actions', () => {
  const sections = mcpToolSections()
  assert.deepEqual(sections.map(s => s.app), [...MCP_TOOL_APPS])
  const listed = sections.flatMap(s => s.levels.flatMap(l => l.tools.map(x => x.name)))
  assert.deepEqual([...listed].sort(), MCP_TOOLS.filter(x => x.app).map(x => x.name).sort())
  for (const s of sections) {
    assert.deepEqual(s.levels.map(l => l.level), ['read', 'write'])
    for (const l of s.levels) assert.ok(l.tools.every(x => x.app === s.app && x.level === l.level))
  }
})

test('outils communs à part, toujours en lecture', () => {
  const common = mcpToolsOf(null)
  assert.ok(common.some(x => x.name === 'my_access'))
  assert.ok(common.every(x => x.level === 'read'))
})

test('un libellé par outil, à traduire', () => {
  assert.equal(MCP_TOOLS_TEXTS.length, MCP_TOOLS.length)
})
