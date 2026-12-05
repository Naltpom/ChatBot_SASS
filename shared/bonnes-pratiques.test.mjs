import assert from 'node:assert/strict'
import { spawnSync, execFileSync } from 'node:child_process'
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, it } from 'node:test'
import {
  checkProject, compareSuppressions, formatRefusal, main, parseArgs, parseRenames, ratchetReport,
} from './bonnes-pratiques.mjs'

const SCRIPT = fileURLToPath(new URL('./bonnes-pratiques.mjs', import.meta.url))

const entry = (rules) => Object.fromEntries(Object.entries(rules).map(([rule, count]) => [rule, { count }]))

describe('compareSuppressions', () => {
  const base = { 'src/a.ts': entry({ 'no-var': 2 }) }

  it('refuse une entrée nouvelle (fichier ou règle)', () => {
    const current = { 'src/a.ts': entry({ 'no-var': 2, 'prefer-const': 1 }), 'src/b.ts': entry({ 'no-var': 1 }) }
    assert.deepEqual(compareSuppressions(base, current), [
      { file: 'src/a.ts', rule: 'prefer-const', baseCount: 0, currentCount: 1, renamedFrom: null },
      { file: 'src/b.ts', rule: 'no-var', baseCount: 0, currentCount: 1, renamedFrom: null },
    ])
  })

  it('refuse un compteur en hausse', () => {
    assert.deepEqual(compareSuppressions(base, { 'src/a.ts': entry({ 'no-var': 3 }) }), [
      { file: 'src/a.ts', rule: 'no-var', baseCount: 2, currentCount: 3, renamedFrom: null },
    ])
  })

  it('accepte une baisse ou une entrée retirée', () => {
    assert.deepEqual(compareSuppressions(base, { 'src/a.ts': entry({ 'no-var': 1 }) }), [])
    assert.deepEqual(compareSuppressions(base, {}), [])
  })

  it('accepte un renommage à total constant', () => {
    const renames = [{ from: 'src/a.ts', to: 'src/apps/a.ts' }]
    assert.deepEqual(compareSuppressions(base, { 'src/apps/a.ts': entry({ 'no-var': 2 }) }, renames), [])
  })

  it('refuse un renommage en hausse et cite le chemin d\'origine', () => {
    const renames = [{ from: 'src/a.ts', to: 'src/apps/a.ts' }]
    assert.deepEqual(compareSuppressions(base, { 'src/apps/a.ts': entry({ 'no-var': 3 }) }, renames), [
      { file: 'src/apps/a.ts', rule: 'no-var', baseCount: 2, currentCount: 3, renamedFrom: 'src/a.ts' },
    ])
  })

  it('refuse le chemin d\'origine gardé en plus du nouveau', () => {
    const renames = [{ from: 'src/a.ts', to: 'src/apps/a.ts' }]
    const current = { 'src/a.ts': entry({ 'no-var': 2 }), 'src/apps/a.ts': entry({ 'no-var': 2 }) }
    assert.equal(compareSuppressions(base, current, renames).length, 1)
  })
})

describe('checkProject', () => {
  it('accepte un fichier absent à la base', () => {
    const result = checkProject('cm', null, { 'src/a.ts': entry({ 'no-var': 5 }) }, [])
    assert.deepEqual(result, { project: 'cm', baseMissing: true, refusals: [] })
  })

  it('accepte un fichier présent à la base et absent de l\'arbre', () => {
    assert.deepEqual(checkProject('cm', { 'src/a.ts': entry({ 'no-var': 1 }) }, null, []).refusals, [])
  })
})

describe('parseRenames', () => {
  it('garde les renommages internes au projet, chemins relatifs au projet', () => {
    const output = [
      'R100', 'cm/src/a.ts', 'cm/src/apps/a.ts',
      'M', 'cm/eslint-suppressions.json',
      'R087', 'mobile/src/b.tsx', 'mobile/src/features/b.tsx',
      'C100', 'cm/src/c.ts', 'cm/src/d.ts',
      'R100', 'cm/src/e.ts', 'shared/e.ts',
      '',
    ].join('\0')
    assert.deepEqual(parseRenames(output, 'cm'), [{ from: 'src/a.ts', to: 'src/apps/a.ts' }])
    assert.deepEqual(parseRenames(output, 'mobile'), [{ from: 'src/b.tsx', to: 'src/features/b.tsx' }])
    assert.deepEqual(parseRenames('', 'cm'), [])
  })
})

describe('messages', () => {
  it('cite fichier, règle, compteur de base et compteur actuel', () => {
    assert.equal(
      formatRefusal('cm', { file: 'src/a.ts', rule: 'no-var', baseCount: 2, currentCount: 3, renamedFrom: null }),
      'cm/eslint-suppressions.json : compteur en hausse pour src/a.ts, règle no-var : 2 à la base, 3 maintenant.',
    )
    assert.equal(
      formatRefusal('mobile', { file: 'src/b.tsx', rule: 'prefer-const', baseCount: 0, currentCount: 1, renamedFrom: null }),
      'mobile/eslint-suppressions.json : nouvelle entrée pour src/b.tsx, règle prefer-const : 0 à la base, 1 maintenant.',
    )
    assert.match(
      formatRefusal('cm', { file: 'src/x/a.ts', rule: 'no-var', baseCount: 1, currentCount: 2, renamedFrom: 'src/a.ts' }),
      /pour src\/x\/a\.ts \(renommé depuis src\/a\.ts\), règle no-var/,
    )
  })

  it('rend le code 1 avec un refus, 0 sinon', () => {
    const refusal = { file: 'src/a.ts', rule: 'no-var', baseCount: 0, currentCount: 1, renamedFrom: null }
    const refused = ratchetReport([{ project: 'cm', baseMissing: false, refusals: [refusal] }], 'origin/master')
    assert.equal(refused.code, 1)
    assert.match(refused.text, /Cliquet refusé : 1 suppression/)
    const accepted = ratchetReport([{ project: 'mobile', baseMissing: true, refusals: [] }], 'origin/master')
    assert.equal(accepted.code, 0)
    assert.match(accepted.text, /mobile\/eslint-suppressions\.json absent de origin\/master : accepté\./)
  })
})

describe('ligne de commande', () => {
  it('lit la sous-commande et ses options', () => {
    assert.deepEqual(parseArgs(['cliquet', '--base', 'origin/master']), { command: 'cliquet', options: { base: 'origin/master' } })
    assert.deepEqual(parseArgs(['score', '--json']), { command: 'score', options: { json: true } })
  })

  it('rend 2 pour une sous-commande inconnue ou sans --base', (t) => {
    t.mock.method(console, 'error', () => {})
    assert.equal(main(['inconnue']), 2)
    assert.equal(main(['cliquet']), 2)
  })
})

describe('cliquet dans un dépôt git', () => {
  const run = (cwd) => spawnSync(process.execPath, [SCRIPT, 'cliquet', '--base', 'base'], { cwd, encoding: 'utf8' })
  const GIT_CONFIG = ['user.name=test', 'user.email=test@example.invalid', 'commit.gpgsign=false', 'tag.gpgsign=false']
  const git = (cwd, ...args) => execFileSync('git', [...GIT_CONFIG.flatMap(c => ['-c', c]), ...args], { cwd })
  const write = (cwd, path, value) => writeFileSync(join(cwd, path), typeof value === 'string' ? value : JSON.stringify(value, null, 2))

  it('accepte base absente, baisse et git mv constant ; refuse hausse et nouvelle entrée', (t) => {
    const repo = mkdtempSync(join(tmpdir(), 'cliquet-'))
    t.after(() => rmSync(repo, { recursive: true, force: true }))
    git(repo, 'init', '-q')
    mkdirSync(join(repo, 'cm/src'), { recursive: true })
    write(repo, 'cm/src/a.ts', 'export const a = 1\n'.repeat(20))
    git(repo, 'add', '.')
    git(repo, 'commit', '-q', '-m', 'sans suppressions')
    git(repo, 'tag', 'base')

    write(repo, 'cm/eslint-suppressions.json', { 'src/a.ts': entry({ 'no-var': 2 }) })
    let result = run(repo)
    assert.equal(result.status, 0, result.stdout + result.stderr)
    assert.match(result.stdout, /cm\/eslint-suppressions\.json absent de base : accepté\./)

    git(repo, 'add', '.')
    git(repo, 'commit', '-q', '-m', 'suppressions')
    git(repo, 'tag', '-f', 'base')

    write(repo, 'cm/eslint-suppressions.json', { 'src/a.ts': entry({ 'no-var': 3, 'prefer-const': 1 }) })
    result = run(repo)
    assert.equal(result.status, 1)
    assert.match(result.stdout, /compteur en hausse pour src\/a\.ts, règle no-var : 2 à la base, 3 maintenant\./)
    assert.match(result.stdout, /nouvelle entrée pour src\/a\.ts, règle prefer-const : 0 à la base, 1 maintenant\./)

    write(repo, 'cm/eslint-suppressions.json', { 'src/a.ts': entry({ 'no-var': 1 }) })
    assert.equal(run(repo).status, 0)

    mkdirSync(join(repo, 'cm/src/apps'))
    git(repo, 'mv', 'cm/src/a.ts', 'cm/src/apps/a.ts')
    write(repo, 'cm/eslint-suppressions.json', { 'src/apps/a.ts': entry({ 'no-var': 2 }) })
    result = run(repo)
    assert.equal(result.status, 0, result.stdout + result.stderr)

    write(repo, 'cm/eslint-suppressions.json', { 'src/apps/a.ts': entry({ 'no-var': 3 }) })
    result = run(repo)
    assert.equal(result.status, 1)
    assert.match(result.stdout, /pour src\/apps\/a\.ts \(renommé depuis src\/a\.ts\), règle no-var : 2 à la base, 3 maintenant\./)
  })
})
