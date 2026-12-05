import assert from 'node:assert/strict'
import { spawnSync, execFileSync } from 'node:child_process'
import { mkdirSync, mkdtempSync, realpathSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, it } from 'node:test'
import {
  UsageError, aggregateStock, appCorpus, applyRenames, checkProject, compareSuppressions, formatRefusal, main,
  moveKey, parseArgs, parseNameStatus, ratchetReport, stripJsonc,
} from './bonnes-pratiques.mjs'
import { measureApp } from './bonnes-pratiques-grilles.mjs'

const SCRIPT = fileURLToPath(new URL('./bonnes-pratiques.mjs', import.meta.url))

const entry = (rules) => Object.fromEntries(Object.entries(rules).map(([rule, count]) => [rule, { count }]))
const refusal = (fields) => ({ renamedFrom: null, renamedTo: null, added: false, pairedWith: null, ...fields })

describe('compareSuppressions', () => {
  const base = { 'src/a.ts': entry({ 'no-var': 2 }) }

  it('refuse une entrée nouvelle (fichier ou règle)', () => {
    const current = { 'src/a.ts': entry({ 'no-var': 2, 'prefer-const': 1 }), 'src/b.ts': entry({ 'no-var': 1 }) }
    assert.deepEqual(compareSuppressions(base, current).refusals, [
      refusal({ file: 'src/a.ts', rule: 'prefer-const', baseCount: 0, currentCount: 1 }),
      refusal({ file: 'src/b.ts', rule: 'no-var', baseCount: 0, currentCount: 1 }),
    ])
  })

  it('refuse un compteur en hausse', () => {
    assert.deepEqual(compareSuppressions(base, { 'src/a.ts': entry({ 'no-var': 3 }) }).refusals, [
      refusal({ file: 'src/a.ts', rule: 'no-var', baseCount: 2, currentCount: 3 }),
    ])
  })

  it('accepte une baisse ou une entrée retirée', () => {
    assert.deepEqual(compareSuppressions(base, { 'src/a.ts': entry({ 'no-var': 1 }) }).refusals, [])
    assert.deepEqual(compareSuppressions(base, {}).refusals, [])
  })

  it('accepte un renommage à total constant', () => {
    const renames = [{ from: 'src/a.ts', to: 'src/apps/a.ts' }]
    assert.deepEqual(compareSuppressions(base, { 'src/apps/a.ts': entry({ 'no-var': 2 }) }, { renames }).refusals, [])
  })

  it('refuse un renommage en hausse et cite le chemin d\'origine', () => {
    const renames = [{ from: 'src/a.ts', to: 'src/apps/a.ts' }]
    assert.deepEqual(compareSuppressions(base, { 'src/apps/a.ts': entry({ 'no-var': 3 }) }, { renames }).refusals, [
      refusal({ file: 'src/apps/a.ts', rule: 'no-var', baseCount: 2, currentCount: 3, renamedFrom: 'src/a.ts' }),
    ])
  })

  it('refuse le chemin d\'origine gardé en plus du nouveau, comme entrée d\'un fichier renommé', () => {
    const renames = [{ from: 'src/a.ts', to: 'src/apps/a.ts' }]
    const current = { 'src/a.ts': entry({ 'no-var': 2 }), 'src/apps/a.ts': entry({ 'no-var': 2 }) }
    assert.deepEqual(compareSuppressions(base, current, { renames }).refusals, [
      refusal({ file: 'src/a.ts', rule: 'no-var', baseCount: 0, currentCount: 2, renamedTo: 'src/apps/a.ts' }),
    ])
  })

  it('accepte un échange A ↔ B quel que soit l\'ordre des renommages', () => {
    const swapBase = { 'src/a.ts': entry({ 'no-var': 1 }), 'src/b.ts': entry({ 'prefer-const': 2 }) }
    const swapped = { 'src/b.ts': entry({ 'no-var': 1 }), 'src/a.ts': entry({ 'prefer-const': 2 }) }
    const forward = [{ from: 'src/a.ts', to: 'src/b.ts' }, { from: 'src/b.ts', to: 'src/a.ts' }]
    const backward = [...forward].reverse()
    assert.deepEqual(applyRenames(swapBase, forward).base, swapped)
    assert.deepEqual(applyRenames(swapBase, backward).base, swapped)
    assert.deepEqual(compareSuppressions(swapBase, swapped, { renames: forward }).refusals, [])
    assert.deepEqual(compareSuppressions(swapBase, swapped, { renames: backward }).refusals, [])
  })
})

describe('repli : fichier supprimé et fichier ajouté', () => {
  const base = { 'src/small.ts': entry({ 'no-var': 1 }), 'src/other.ts': entry({ 'no-var': 1 }) }
  const changes = { added: ['src/apps/small.ts'], deleted: ['src/small.ts'] }
  const pairedWith = { file: 'src/small.ts', released: 1 }

  it('apparie par nom de base, l\'extension .ts ↔ .tsx près', () => {
    assert.equal(moveKey('src/small.ts'), moveKey('src/apps/small.ts'))
    assert.equal(moveKey('src/Liste.ts'), moveKey('src/apps/Liste.tsx'))
    assert.notEqual(moveKey('src/legacy/OldWidget.tsx'), moveKey('src/features/NewThing.tsx'))
    assert.notEqual(moveKey('src/a.css'), moveKey('src/b/a.ts'))
    assert.equal(moveKey('src/a/styles.css'), 'styles.css')
  })

  it('accepte une paire de même nom de base à compteurs égaux et la signale', () => {
    const current = { 'src/apps/small.ts': entry({ 'no-var': 1 }), 'src/other.ts': entry({ 'no-var': 1 }) }
    assert.deepEqual(compareSuppressions(base, current, changes), {
      refusals: [], compensated: [{ from: 'src/small.ts', to: 'src/apps/small.ts', rule: 'no-var', count: 1 }],
    })
  })

  it('accepte une paire .ts ↔ .tsx', () => {
    const tsx = { added: ['src/apps/small.tsx'], deleted: ['src/small.ts'] }
    assert.deepEqual(compareSuppressions(base, { 'src/apps/small.tsx': entry({ 'no-var': 1 }) }, tsx).refusals, [])
  })

  it('refuse quand deux fichiers supprimés portent le nom de base du fichier ajouté', () => {
    const twoBase = { 'src/a/index.tsx': entry({ 'no-var': 1 }), 'src/b/index.tsx': entry({ 'no-var': 1 }) }
    const two = { added: ['src/c/index.tsx'], deleted: ['src/a/index.tsx', 'src/b/index.tsx'] }
    const result = compareSuppressions(twoBase, { 'src/c/index.tsx': entry({ 'no-var': 1 }) }, two)
    assert.deepEqual(result, {
      refusals: [refusal({ file: 'src/c/index.tsx', rule: 'no-var', baseCount: 0, currentCount: 1, added: true })],
      compensated: [],
    })
    assert.match(formatRefusal('cm', result.refusals[0]), /procédure « fichier déplacé » .*§8\.5/)
    const mixed = { added: ['src/z/item.ts'], deleted: ['src/x/item.tsx', 'src/y/item.ts'] }
    const mixedBase = { 'src/x/item.tsx': entry({ 'no-var': 1 }), 'src/y/item.ts': entry({ 'no-var': 1 }) }
    assert.equal(compareSuppressions(mixedBase, { 'src/z/item.ts': entry({ 'no-var': 1 }) }, mixed).refusals.length, 1)
  })

  it('refuse une hausse au-delà de ce que libère le fichier supprimé de la paire, avec un message propre à la paire', () => {
    const result = compareSuppressions(base, { 'src/apps/small.ts': entry({ 'no-var': 2 }) }, changes)
    assert.deepEqual(result.refusals,
      [refusal({ file: 'src/apps/small.ts', rule: 'no-var', baseCount: 0, currentCount: 2, added: true, pairedWith })])
    assert.deepEqual(result.compensated, [])
    assert.match(formatRefusal('cm', result.refusals[0]),
      /2 maintenant\. Fichier ajouté apparié à src\/small\.ts \(supprimé\), qui en avait 1 à la base : le déplacement a ajouté/)
  })

  it('compare règle par règle dans la paire', () => {
    const pairBase = { 'src/small.ts': entry({ 'no-var': 2, 'prefer-const': 1 }) }
    const current = { 'src/apps/small.ts': entry({ 'no-var': 1, 'prefer-const': 2 }) }
    assert.deepEqual(compareSuppressions(pairBase, current, changes), {
      refusals: [refusal({ file: 'src/apps/small.ts', rule: 'prefer-const', baseCount: 0, currentCount: 2, added: true, pairedWith })],
      compensated: [{ from: 'src/small.ts', to: 'src/apps/small.ts', rule: 'no-var', count: 1 }],
    })
  })

  it('refuse un fichier ajouté de nom de base différent, avec renvoi à la procédure « fichier déplacé »', () => {
    const oldBase = { 'src/legacy/OldWidget.tsx': entry({ '@typescript-eslint/no-explicit-any': 3 }) }
    const current = { 'src/features/NewThing.tsx': entry({ '@typescript-eslint/no-explicit-any': 3 }) }
    const unrelated = { added: ['src/features/NewThing.tsx'], deleted: ['src/legacy/OldWidget.tsx'] }
    const result = compareSuppressions(oldBase, current, unrelated)
    assert.deepEqual(result.compensated, [])
    assert.equal(result.refusals.length, 1)
    assert.equal(formatRefusal('cm', result.refusals[0]),
      'cm/eslint-suppressions.json : nouvelle entrée pour src/features/NewThing.tsx, règle ' +
        '@typescript-eslint/no-explicit-any : 0 à la base, 3 maintenant. Fichier ajouté sans paire unique de même nom ' +
        'avec un fichier supprimé qui compense. S\'il a été déplacé, procédure « fichier déplacé » de ' +
        'docs/BONNES-PRATIQUES.md (§8.5) : garder le fichier semblable à 50 % au moins ou seul de son nom de base, faire la ' +
        'réécriture dans une autre PR que le déplacement, ou corriger les violations au lieu de les geler.')
  })

  it('ne finance pas deux fichiers ajoutés avec un seul fichier supprimé', () => {
    const listBase = { 'src/a/list.ts': entry({ 'no-var': 2 }) }
    const current = { 'src/b/list.ts': entry({ 'no-var': 1 }), 'src/c/list.ts': entry({ 'no-var': 1 }) }
    const twice = { added: ['src/c/list.ts', 'src/b/list.ts'], deleted: ['src/a/list.ts'] }
    assert.deepEqual(compareSuppressions(listBase, current, twice), {
      refusals: [
        refusal({ file: 'src/b/list.ts', rule: 'no-var', baseCount: 0, currentCount: 1, added: true }),
        refusal({ file: 'src/c/list.ts', rule: 'no-var', baseCount: 0, currentCount: 1, added: true }),
      ],
      compensated: [],
    })
    const oneClean = { 'src/b/list.ts': entry({ 'no-var': 2 }) }
    assert.equal(compareSuppressions(listBase, oneClean, twice).refusals.length, 1)
    const split = { 'src/b/list.ts': entry({ 'no-var': 1 }), 'src/other.ts': entry({ 'no-var': 1 }) }
    const unrelated = { added: ['src/b/list.ts', 'src/other.ts'], deleted: ['src/a/list.ts'] }
    assert.deepEqual(compareSuppressions(listBase, split, unrelated).refusals,
      [refusal({ file: 'src/other.ts', rule: 'no-var', baseCount: 0, currentCount: 1, added: true })])
  })

  it('ne compense ni une autre règle ni un fichier modifié', () => {
    const otherRule = compareSuppressions(base, { 'src/apps/small.ts': entry({ 'prefer-const': 1 }) }, changes)
    assert.equal(otherRule.refusals.length, 1)
    const modified = compareSuppressions(base, { 'src/other.ts': entry({ 'no-var': 2 }) }, changes)
    assert.deepEqual(modified.refusals, [refusal({ file: 'src/other.ts', rule: 'no-var', baseCount: 1, currentCount: 2 })])
  })

  it('refuse l\'ancien chemin resté dans la paire comme entrée d\'un fichier renommé, sans refuser le nouveau', () => {
    const stale = (rule, currentCount) => refusal({ file: 'src/small.ts', rule, baseCount: 0, currentCount, renamedTo: 'src/apps/small.ts' })
    const current = { 'src/small.ts': entry({ 'no-var': 1 }), 'src/apps/small.ts': entry({ 'no-var': 1 }) }
    const result = compareSuppressions(base, current, changes)
    assert.deepEqual(result, {
      refusals: [stale('no-var', 1)], compensated: [{ from: 'src/small.ts', to: 'src/apps/small.ts', rule: 'no-var', count: 1 }],
    })
    assert.match(formatRefusal('cm', result.refusals[0]), /\(src\/small\.ts → src\/apps\/small\.ts\).*`npm run lint:prune` retire/)
    const raised = { ...current, 'src/small.ts': entry({ 'no-var': 2, 'prefer-const': 1 }) }
    assert.deepEqual(compareSuppressions(base, raised, changes).refusals, [stale('no-var', 2), stale('prefer-const', 1)])
    assert.deepEqual(compareSuppressions(base, { 'src/small.ts': entry({ 'no-var': 1 }) }, changes).refusals, [stale('no-var', 1)])
  })
})

describe('checkProject', () => {
  it('accepte un fichier absent à la base', () => {
    const result = checkProject('cm', null, { 'src/a.ts': entry({ 'no-var': 5 }) })
    assert.deepEqual(result, { project: 'cm', baseMissing: true, currentMissing: false, refusals: [], compensated: [] })
  })

  it('accepte un fichier présent à la base et absent de l\'arbre', () => {
    const result = checkProject('cm', { 'src/a.ts': entry({ 'no-var': 1 }) }, null)
    assert.equal(result.currentMissing, true)
    assert.deepEqual(result.refusals, [])
  })
})

describe('parseNameStatus', () => {
  const output = [
    'R100', 'cm/src/a.ts', 'cm/src/apps/a.ts',
    'M', 'cm/eslint-suppressions.json',
    'R087', 'mobile/src/b.tsx', 'mobile/src/features/b.tsx',
    'C100', 'cm/src/c.ts', 'cm/src/d.ts',
    'R100', 'cm/src/e.ts', 'shared/e.ts',
    'R100', 'shared/f.ts', 'cm/src/f.ts',
    'A', 'cm/src/g.ts',
    'D', 'cm/src/h.ts',
    '',
  ].join('\0')

  it('garde les renommages internes au projet, chemins relatifs au projet', () => {
    assert.deepEqual(parseNameStatus(output, 'cm').renames, [{ from: 'src/a.ts', to: 'src/apps/a.ts' }])
    assert.deepEqual(parseNameStatus(output, 'mobile').renames, [{ from: 'src/b.tsx', to: 'src/features/b.tsx' }])
    assert.deepEqual(parseNameStatus('', 'cm').renames, [])
  })

  it('range copies et renommages hors projet parmi les ajouts et suppressions', () => {
    const { added, deleted } = parseNameStatus(output, 'cm')
    assert.deepEqual(added, ['src/d.ts', 'src/f.ts', 'src/g.ts'])
    assert.deepEqual(deleted, ['src/e.ts', 'src/h.ts'])
  })
})

describe('messages', () => {
  it('cite fichier, règle, compteur de base et compteur actuel', () => {
    assert.equal(
      formatRefusal('cm', refusal({ file: 'src/a.ts', rule: 'no-var', baseCount: 2, currentCount: 3 })),
      'cm/eslint-suppressions.json : compteur en hausse pour src/a.ts, règle no-var : 2 à la base, 3 maintenant.',
    )
    assert.equal(
      formatRefusal('mobile', refusal({ file: 'src/b.tsx', rule: 'prefer-const', baseCount: 0, currentCount: 1 })),
      'mobile/eslint-suppressions.json : nouvelle entrée pour src/b.tsx, règle prefer-const : 0 à la base, 1 maintenant.',
    )
    assert.match(
      formatRefusal('cm', refusal({ file: 'src/x/a.ts', rule: 'no-var', baseCount: 1, currentCount: 2, renamedFrom: 'src/a.ts' })),
      /pour src\/x\/a\.ts \(renommé depuis src\/a\.ts\), règle no-var/,
    )
  })

  it('renvoie à la procédure « fichier déplacé » pour l\'ancien chemin d\'un fichier renommé', () => {
    assert.equal(
      formatRefusal('cm', refusal({ file: 'src/a.ts', rule: 'no-var', baseCount: 0, currentCount: 2, renamedTo: 'src/x/a.ts' })),
      'cm/eslint-suppressions.json : entrée d\'un fichier renommé (src/a.ts → src/x/a.ts), règle no-var, 2 gelée(s) ' +
        'sous l\'ancien chemin : appliquez la procédure « fichier déplacé » de docs/BONNES-PRATIQUES.md ' +
        '(`npm run lint:prune` retire l\'ancien chemin).',
    )
  })

  it('rend le code 1 avec un refus, 0 sinon', () => {
    const one = refusal({ file: 'src/a.ts', rule: 'no-var', baseCount: 0, currentCount: 1 })
    const report = (...refusals) => ratchetReport([{ project: 'cm', baseMissing: false, refusals }], 'origin/master')
    assert.equal(report(one).code, 1)
    assert.match(report(one).text, /\nCliquet refusé : 1 refus par rapport à origin\/master\. Corrigez [^\n]*\.md\)\.$/)
    assert.match(report(one, { ...one, renamedTo: 'x' }).text, /: 2 refus [^\n]* Corrigez [^\n]* Lancez `npm run lint:prune`/)
    const accepted = ratchetReport([
      { project: 'cm', baseMissing: false, currentMissing: true, refusals: [] },
      { project: 'mobile', baseMissing: true, refusals: [] },
    ], 'origin/master')
    assert.equal(accepted.code, 0)
    assert.match(accepted.text, /cm\/eslint-suppressions\.json absent de l'arbre : accepté\./)
    assert.match(accepted.text, /mobile\/eslint-suppressions\.json absent de origin\/master : accepté\./)
  })
})

describe('ligne de commande', () => {
  it('lit la sous-commande et ses options', () => {
    assert.deepEqual(parseArgs(['cliquet', '--base', 'origin/master']), { command: 'cliquet', options: { base: 'origin/master' } })
    assert.deepEqual(parseArgs(['score', '--json']), { command: 'score', options: { json: true } })
  })

  it('rend 2 pour une sous-commande inconnue, sans --base, ou une option de score inconnue', (t) => {
    t.mock.method(console, 'error', () => {})
    assert.equal(main(['inconnue']), 2)
    assert.equal(main(['cliquet']), 2)
    assert.equal(main(['score', '--tableau']), 2)
    assert.equal(main(['score', '--json', 'oui']), 2)
  })
})

describe('score : stock', () => {
  it('agrège le stock par règle, du plus grand au plus petit', () => {
    const stock = aggregateStock({
      'src/a.ts': entry({ 'no-var': 2, 'prefer-const': 1 }),
      'src/b.ts': entry({ 'prefer-const': 4 }),
    })
    assert.deepEqual(stock, {
      present: true, total: 7, files: 2,
      rules: [{ rule: 'prefer-const', count: 5 }, { rule: 'no-var', count: 2 }],
    })
    assert.deepEqual(aggregateStock(null), { present: false, total: 0, files: 0, rules: [] })
  })
})

describe('score : lecture de mobile/package.json et mobile/tsconfig.json', () => {
  const project = (t, files) => {
    const root = mkdtempSync(join(tmpdir(), 'corpus-'))
    t.after(() => rmSync(root, { recursive: true, force: true }))
    for (const [path, value] of Object.entries(files)) write(root, path, value)
    return root
  }
  const a05 = (root) => measureApp(appCorpus(root)).find(({ id }) => id === 'A05').state

  it('retire commentaires et virgules finales hors des chaînes', () => {
    const text = '{\n  // commentaire\n  "a": "x // y /* z */",\n  /* bloc */ "b": [1, 2,],\n  "c": ",]",\n}'
    assert.deepEqual(JSON.parse(stripJsonc(text)), { a: 'x // y /* z */', b: [1, 2], c: ',]' })
  })

  it('lit un tsconfig en JSONC (commentaire, virgule finale, chemin "@/*")', (t) => {
    const tsconfig = '{\n  // options\n  "compilerOptions": {\n    "strict": true, /* exigé */\n' +
      '    "paths": { "@/*": ["./src/*"] },\n  },\n}\n'
    assert.equal(a05(project(t, { 'mobile/tsconfig.json': tsconfig })), 'adopted')
  })

  it('A05 absent sans strict ou sans tsconfig', (t) => {
    assert.equal(a05(project(t, { 'mobile/tsconfig.json': { compilerOptions: { strict: false } } })), 'absent')
    assert.equal(a05(project(t, { 'mobile/tsconfig.json': { compilerOptions: {} } })), 'absent')
    assert.equal(a05(project(t, {})), 'absent')
  })

  it('refuse un package.json ou un tsconfig présent mais illisible', (t) => {
    assert.throws(() => appCorpus(project(t, { 'mobile/package.json': '{ "dependencies": ' })),
      (error) => error instanceof UsageError && /^mobile\/package\.json : JSON illisible/.test(error.message))
    assert.throws(() => appCorpus(project(t, { 'mobile/package.json': '{ "a": 1, } // JSONC refusé' })), UsageError)
    assert.throws(() => appCorpus(project(t, { 'mobile/tsconfig.json': '{ "compilerOptions": { "strict": true }' })),
      (error) => error instanceof UsageError && /^mobile\/tsconfig\.json : JSON illisible/.test(error.message))
  })
})

// Dépôts temporaires isolés de l'environnement git de la machine (dépôt englobant, configuration globale).
const GIT_ENV = { ...process.env, GIT_CONFIG_GLOBAL: '/dev/null', GIT_CONFIG_NOSYSTEM: '1' }
for (const name of ['GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE']) delete GIT_ENV[name]
const GIT_CONFIG = ['user.name=test', 'user.email=test@example.invalid', 'commit.gpgsign=false', 'tag.gpgsign=false']
const git = (cwd, ...args) => execFileSync('git', [...GIT_CONFIG.flatMap((c) => ['-c', c]), ...args], { cwd, env: GIT_ENV })
const write = (cwd, path, value) => {
  mkdirSync(dirname(join(cwd, path)), { recursive: true })
  writeFileSync(join(cwd, path), typeof value === 'string' ? value : JSON.stringify(value, null, 2))
}
const script = (cwd, ...args) => spawnSync(process.execPath, [SCRIPT, ...args], { cwd, encoding: 'utf8', env: GIT_ENV })
const tempRepo = (t, name) => {
  const repo = mkdtempSync(join(tmpdir(), name))
  t.after(() => rmSync(repo, { recursive: true, force: true }))
  git(repo, 'init', '-q')
  return repo
}
const commit = (repo, message) => {
  git(repo, 'add', '-A')
  git(repo, 'commit', '-q', '-m', message)
  git(repo, 'tag', '-f', 'base')
}

describe('cliquet dans un dépôt git', () => {
  const run = (cwd, ref = 'base') => script(cwd, 'cliquet', '--base', ref)

  it('accepte base absente, baisse et git mv constant ; refuse hausse, nouvelle entrée et ancien chemin gardé', (t) => {
    const repo = tempRepo(t, 'cliquet-')
    write(repo, 'cm/src/a.ts', 'export const a = 1\n'.repeat(20))
    commit(repo, 'sans suppressions')

    write(repo, 'cm/eslint-suppressions.json', { 'src/a.ts': entry({ 'no-var': 2 }) })
    let result = run(repo)
    assert.equal(result.status, 0, result.stdout + result.stderr)
    assert.match(result.stdout, /cm\/eslint-suppressions\.json absent de base : accepté\./)

    commit(repo, 'suppressions')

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

    write(repo, 'cm/eslint-suppressions.json', { 'src/a.ts': entry({ 'no-var': 2 }), 'src/apps/a.ts': entry({ 'no-var': 2 }) })
    result = run(repo)
    assert.equal(result.status, 1)
    assert.match(result.stdout, /renommé \(src\/a\.ts → src\/apps\/a\.ts\), règle no-var, 2 gelée\(s\) sous l'ancien chemin : appliquez/)
    assert.doesNotMatch(result.stdout, /nouvelle entrée/)
  })

  it('accepte un petit fichier déplacé et retouché que git ne reconnaît pas comme renommé', (t) => {
    const repo = tempRepo(t, 'cliquet-')
    write(repo, 'cm/src/small.ts', 'var a = 1\n')
    write(repo, 'cm/eslint-suppressions.json', { 'src/small.ts': entry({ 'no-var': 1 }) })
    commit(repo, 'petit fichier')

    git(repo, 'rm', '-q', 'cm/src/small.ts')
    write(repo, 'cm/src/apps/small.ts', 'export function f() { var b = 2; return b }\n')
    git(repo, 'add', 'cm/src/apps/small.ts')
    write(repo, 'cm/eslint-suppressions.json', { 'src/apps/small.ts': entry({ 'no-var': 1 }) })
    const status = git(repo, '-c', 'diff.renameLimit=0', 'diff', '-M', '--name-status', 'base', '--', 'cm/src').toString()
    assert.match(status, /^D\tcm\/src\/small\.ts$/m)
    assert.match(status, /^A\tcm\/src\/apps\/small\.ts$/m)

    let result = run(repo)
    assert.equal(result.status, 0, result.stdout + result.stderr)
    assert.match(result.stdout,
      /src\/apps\/small\.ts apparié à src\/small\.ts \(supprimé\), règle no-var, 1 suppression\(s\) reportée\(s\) : accepté\./)

    write(repo, 'cm/eslint-suppressions.json', { 'src/apps/small.ts': entry({ 'no-var': 2 }) })
    result = run(repo)
    assert.equal(result.status, 1)
    assert.match(result.stdout, /nouvelle entrée pour src\/apps\/small\.ts, règle no-var : 0 à la base, 2 maintenant\./)
    assert.match(result.stdout, /Fichier ajouté apparié à src\/small\.ts \(supprimé\), qui en avait 1 à la base/)

    write(repo, 'cm/eslint-suppressions.json', { 'src/small.ts': entry({ 'no-var': 1 }), 'src/apps/small.ts': entry({ 'no-var': 1 }) })
    assert.match(run(repo).stdout, /\(src\/small\.ts → src\/apps\/small\.ts\).*lint:prune.*\n.*\n.*1 refus par rapport à base\. Lancez [^\n]*\n?$/)

    git(repo, 'mv', 'cm/src/apps/small.ts', 'cm/src/apps/autre.ts')
    write(repo, 'cm/eslint-suppressions.json', { 'src/apps/autre.ts': entry({ 'no-var': 1 }) })
    result = run(repo)
    assert.equal(result.status, 1)
    assert.match(result.stdout, /nouvelle entrée pour src\/apps\/autre\.ts, règle no-var : 0 à la base, 1 maintenant\. Fichier ajouté sans paire/)
  })

  it('accepte un fichier de suppressions supprimé de l\'arbre', (t) => {
    const repo = tempRepo(t, 'cliquet-')
    write(repo, 'cm/src/a.ts', 'var a = 1\n')
    write(repo, 'cm/eslint-suppressions.json', { 'src/a.ts': entry({ 'no-var': 1 }) })
    commit(repo, 'suppressions')
    git(repo, 'rm', '-q', 'cm/eslint-suppressions.json')
    const result = run(repo)
    assert.equal(result.status, 0, result.stdout + result.stderr)
    assert.match(result.stdout, /cm\/eslint-suppressions\.json absent de l'arbre : accepté\./)
  })

  it('rend 2 pour une référence inconnue ou un fichier de suppressions illisible', (t) => {
    const repo = tempRepo(t, 'cliquet-')
    write(repo, 'cm/eslint-suppressions.json', {})
    commit(repo, 'vide')
    let result = run(repo, 'pas-de-ref')
    assert.equal(result.status, 2)
    assert.match(result.stderr, /référence git introuvable : pas-de-ref/)
    write(repo, 'cm/eslint-suppressions.json', '{ pas du JSON')
    result = run(repo)
    assert.equal(result.status, 2)
    assert.match(result.stderr, /cm\/eslint-suppressions\.json : JSON illisible/)
  })
})

describe('score dans un dépôt git', () => {
  it('mesure depuis la racine du dépôt, rend un JSON valide avec le stock agrégé, code 0', (t) => {
    const repo = tempRepo(t, 'score-')
    write(repo, 'cm/src/app.css', '/* color-scheme: dark; */ :root { accent-color: red }')
    write(repo, 'cm/src/core/copie.css', ':root { color-scheme: dark }')
    write(repo, 'cm/src/page.tsx', 'export const P = () => <img loading="lazy" />')
    write(repo, 'cm/eslint-suppressions.json', {
      'src/a.ts': entry({ 'no-var': 2, 'prefer-const': 1 }), 'src/b.ts': entry({ 'no-var': 3 }),
    })
    write(repo, 'mobile/package.json', { dependencies: { expo: '~58.0.0', react: '19.3.0', 'react-native': '0.88.0' } })
    write(repo, 'mobile/src/screen.tsx', "import { Pressable } from 'react-native'\nexport const S = () => <Pressable />")
    commit(repo, 'projet')

    const result = script(join(repo, 'mobile', 'src'), 'score', '--json')
    assert.equal(result.status, 0, result.stderr)
    const report = JSON.parse(result.stdout)
    assert.equal(report.root, realpathSync(repo))
    assert.deepEqual(report.grids.map(({ id, total }) => [id, total]), [['site', 31], ['app', 10]])
    const site = Object.fromEntries(report.grids[0].points.map((point) => [point.id, point]))
    assert.equal(site.S01.state, 'absent')
    assert.equal(site.S06.state, 'adopted')
    assert.equal(site.S12.state, 'adopted')
    const app = Object.fromEntries(report.grids[1].points.map((point) => [point.id, point]))
    assert.equal(app.A01.state, 'adopted')
    assert.equal(app.A02.state, 'adopted')
    assert.deepEqual(report.stock.cm, {
      present: true, total: 6, files: 2, rules: [{ rule: 'no-var', count: 5 }, { rule: 'prefer-const', count: 1 }],
    })
    assert.equal(report.stock.mobile.present, false)

    const text = script(repo, 'score')
    assert.equal(text.status, 0, text.stderr)
    assert.match(text.stdout, /Grille du site \(cm\/\) : \d+ % — \d+ adopté\(s\)/)
    assert.match(text.stdout, /S06 {2}Images différées +adopté {3}M=1/)
    assert.match(text.stdout, /site \(cm\/\) : 6 suppression\(s\) dans 2 fichier\(s\)\n {4}no-var +5\n {4}prefer-const +1/)
    assert.match(text.stdout, /app \(mobile\/\) : pas de fichier de suppressions/)
  })

  it('rend 2 pour un mobile/package.json illisible', (t) => {
    const repo = tempRepo(t, 'score-')
    write(repo, 'mobile/package.json', '{ "dependencies": ')
    const result = script(repo, 'score')
    assert.equal(result.status, 2)
    assert.match(result.stderr, /mobile\/package\.json : JSON illisible/)
    assert.equal(result.stdout, '')
  })
})
