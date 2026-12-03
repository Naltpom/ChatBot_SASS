// FICHIER COPIÉ depuis shared/cm-core/i18n-check.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { dictEntries, dictKeys, dictProblems, isCoreChecked, isCoreDict, projectKeys, report, spreadsShared, tCalls, unloadedDicts, unusedSharedKeys } from './i18n-check.ts'

// Sources d'exemple fabriquées par morceaux : écrites d'un bloc, leurs appels seraient lus comme de vrais textes de
// l'interface par `npm run i18n:check`, qui parcourt aussi src/core/.
const T = 't'
const call = (q: string, s: string) => `${T}(${q}${s}${q})`
const DICT = `const EN = {\n  'Bonjour': 'Hello',\n  "Aujourd'hui": 'Today',\n  'Il l\\'a dit': 'He said it',\n  \`{n} vues\`: '{n} views',\n}\n`

test('dictKeys : entrées en début de ligne, guillemets simples, doubles ou obliques, échappements retirés', () => {
  assert.deepEqual([...dictKeys(DICT)], ['Bonjour', "Aujourd'hui", "Il l'a dit", '{n} vues'])
  assert.equal(dictKeys('const x = { a: 1 }').size, 0)
})

test('tCalls : premier argument littéral, ${…} repéré', () => {
  const src = `${call("'", 'Bonjour')} + ${call('"', "Aujourd'hui")} + ${call('`', 'a ${b}')} + format(x) + ${T}(variable)`
  assert.deepEqual(tCalls(src), [
    { key: 'Bonjour', template: false }, { key: "Aujourd'hui", template: false }, { key: 'a ${b}', template: true },
  ])
  assert.deepEqual(tCalls(`${call("'", "Il l\\'a dit")}`), [{ key: "Il l'a dit", template: false }])
  assert.deepEqual(tCalls(`ast(${"'"}x')`), [])                   // pas un appel de t (mot plus long)
})

test('report : manques et ${…}, bilan inchangé', () => {
  const files = [
    { file: 'src/a.tsx', source: `${call("'", 'Bonjour')} ${call("'", 'Inconnu')}` },
    { file: 'src/b.ts', source: call('`', 'x ${y}') },
  ]
  const r = report({ dicts: [{ file: 'en/common.ts', source: DICT }], files })
  assert.equal(r.count, 2)
  assert.deepEqual(r.lines, [
    'src/a.tsx: Inconnu',
    'src/b.ts: t() avec ${…} : utilisez {nom} et des valeurs → x ${y}',
    '2 texte(s) sans traduction.',
  ])
  const ok = report({ dicts: [{ file: 'en/common.ts', source: DICT }], files: [files[0]].map(f => ({ ...f, source: call("'", 'Bonjour') })) })
  assert.deepEqual(ok, { lines: ['Toutes les traductions sont là.'], count: 0 })
})

test('report : dictionnaire propre + dictionnaire commun', () => {
  const r = report({
    dicts: [{ file: 'en/a.ts', source: DICT }],
    shared: [{ file: 'core/i18n-en-x.ts', source: "const EN = {\n  'Inconnu': 'Unknown',\n}\n" }],
    files: [{ file: 'src/a.tsx', source: `${call("'", 'Inconnu')} ${call("'", 'Bonjour')}` }],
  })
  assert.deepEqual(r, { lines: ['Toutes les traductions sont là.'], count: 0 })
})

test('imports de l’app : chaque dictionnaire importé ET étalé dans EN', () => {
  const index = [
    "import common from '../i18n/en/common'",
    "import planningMenu from '../i18n/en/planning-menu.ts'",
    "import stats from '../i18n/en/stats'",
    'const EN = { ...common, ...planningMenu }',
  ].join('\n')
  assert.deepEqual(unloadedDicts(index, ['common.ts', 'planning-menu.ts', 'stats.ts', 'meta.ts']), ['stats.ts', 'meta.ts'])
  const r = report({ dicts: [{ file: 'en/common.ts', source: DICT }], files: [], imports: { indexSource: index, dictFiles: ['common.ts', 'stats.ts'] } })
  assert.equal(r.count, 1)
  assert.deepEqual(r.lines, [
    'src/i18n/en/stats.ts : jamais chargé (lib/i18n.ts doit l\'importer et l\'étaler dans EN).',
    'Tous les textes ont leur clé.',
    '1 dictionnaire(s) jamais chargé(s).',
  ])
})

test('imports de l’app : le dictionnaire commun étalé dans EN (`...EN_SHARED`)', () => {
  const shared = [{ file: 'core/i18n-en-x.ts', source: "const EN = {\n  'Fermer': 'Close',\n}\n" }]
  const index = (en: string) => ["import { EN_SHARED } from '../core/i18n-en.ts'", "import common from '../i18n/en/common'", en].join('\n')
  const off = report({ dicts: [], shared, files: [], imports: { indexSource: index('const EN = { ...common }'), dictFiles: ['common.ts'] } })
  assert.deepEqual(off, { count: 1, lines: [
    'lib/i18n.ts : le dictionnaire commun (EN_SHARED, core/i18n-en.ts) n\'est pas étalé dans EN.',
    'Tous les textes ont leur clé.',
  ] })
  const on = report({ dicts: [], shared, files: [], imports: { indexSource: index('const EN = { ...EN_SHARED, ...common }'), dictFiles: ['common.ts'] } })
  assert.deepEqual(on, { count: 0, lines: ['Toutes les traductions sont là.'] })
  // Cité dans un commentaire seulement (comme dans core/i18n-en.ts) : pas étalé.
  assert.equal(spreadsShared(index('// chaque projet fait `{ ...EN_SHARED, ...propres }`\nconst EN = { ...common }')), false)
  assert.equal(spreadsShared(index('/* { ...EN_SHARED } */ const EN = { ...common }')), false)
  // « en/*.ts » dans un commentaire d'une ligne n'ouvre pas de commentaire de bloc (cas de mobile/src/lib/i18n.ts).
  assert.equal(spreadsShared(index('// src/i18n/en/*.ts\nconst EN = { ...EN_SHARED, ...common }\n// fin */')), true)
  assert.equal(spreadsShared(index('const EN = { ...EN_SHARED, ...common } // le propre passe sur le commun')), true)
})

test('projectKeys : dictionnaire propre plus le commun de core/ (ni ses tests ni le reste de core/)', () => {
  const files: Record<string, string> = {
    'en/a.ts': "const EN = {\n  'Propre': 'Own',\n}\n",
    'core/i18n-en-x.ts': "const EN = {\n  'Commun': 'Shared',\n}\n",
    'core/i18n-en.test.ts': "const EN = {\n  'Test': 'Test',\n}\n",
    'core/text.ts': "const X = {\n  'Autre': 'Other',\n}\n",
  }
  // Dossier donné avec ou sans « / » final (chemin de fichier ou URL(...).pathname).
  const io = { list: (d: string) => Object.keys(files).filter(f => f.startsWith(d.replace(/\/?$/, '/'))).map(f => f.split('/')[1]), read: (p: string) => files[p] }
  assert.deepEqual([...projectKeys(io, 'en', 'core/')].sort(), ['Commun', 'Propre'])
})

test('isCoreDict : dictionnaire commun de core/, ni ses tests ni le reste', () => {
  assert.deepEqual(['i18n-en.ts', 'i18n-en-stats.ts', 'i18n-en.test.ts', 'i18n.ts', 'i18n-check.ts', 'text.ts'].filter(isCoreDict),
    ['i18n-en.ts', 'i18n-en-stats.ts'])
})

test('dictEntries : traduction, ligne, valeur à la ligne suivante, déclaration « propre »', () => {
  const src = "const EN = {\n  'a': 'A', // propre : libellé plus court\n  'b':\n    'B',\n  \"c'd\": 'x\\'y',\n}\n"
  assert.deepEqual(dictEntries(src), [
    { key: 'a', value: 'A', line: 2, own: 'libellé plus court' },
    { key: 'b', value: 'B', line: 3, own: null },
    { key: "c'd", value: "x'y", line: 5, own: null },
  ])
  assert.deepEqual(dictEntries("const EN = {\n  'a': 'A', // propre :\n}").map(e => e.own), [null])   // raison obligatoire
})

const SHARED = [{ file: 'core/i18n-en-a.ts', source: "const EN = {\n  'Effacer': 'Erase',\n  'Fermer': 'Close',\n}\n" }]

test('dictProblems : doublon propre (même sur deux fichiers), répétition et surcharge non déclarée du commun', () => {
  const dicts = [
    { file: 'en/a.ts', source: "const EN = {\n  'Gris': 'Grey',\n  'Fermer': 'Close',\n}\n" },
    { file: 'en/b.ts', source: "const EN = {\n  'Gris': 'Gray',\n  'Effacer': 'Clear',\n}\n" },
  ]
  assert.deepEqual(dictProblems(dicts, SHARED), [
    'en/a.ts:3: même traduction que le dictionnaire commun, à retirer d\'ici → Fermer',
    'en/b.ts:2: clé en double (déjà dans en/a.ts:2) → Gris',
    'en/b.ts:3: surcharge du dictionnaire commun (« Erase ») sans « // propre : <raison> » → Effacer',
  ])
  // surcharge déclarée : acceptée ; clé propre absente du commun : rien à dire
  const own = [{ file: 'en/a.ts', source: "const EN = {\n  'Effacer': 'Clear', // propre : vide le champ de recherche\n  'Gris': 'Gray',\n}\n" }]
  assert.deepEqual(dictProblems(own, SHARED), [])
})

test('dictProblems : une clé dans deux fichiers communs', () => {
  const shared = [...SHARED, { file: 'core/i18n-en-b.ts', source: "const EN = {\n  'Fermer': 'Shut',\n}\n" }]
  assert.deepEqual(dictProblems([], shared), ['core/i18n-en-b.ts:2: clé en double dans le dictionnaire commun (déjà dans core/i18n-en-a.ts:3) → Fermer'])
})

test('report : un t du module commun exige le dictionnaire commun ; problèmes des dictionnaires comptés', () => {
  const dicts = [{ file: 'en/a.ts', source: "const EN = {\n  'Propre': 'Own',\n  'Fermer': 'Close',\n}\n" }]
  const files = [
    { file: 'src/core/x.ts', source: `${call("'", 'Propre')} ${call("'", 'Effacer')}`, core: true },
    { file: 'src/page.tsx', source: call("'", 'Propre') },
  ]
  const r = report({ dicts, shared: SHARED, files })
  assert.deepEqual(r.lines, [
    'src/core/x.ts: module commun, clé absente du dictionnaire commun (core/i18n-en*.ts) → Propre',
    'en/a.ts:3: même traduction que le dictionnaire commun, à retirer d\'ici → Fermer',
    'Tous les textes ont leur clé.',
    '1 texte(s) du module commun absent(s) du dictionnaire commun.',
    '1 problème(s) dans les dictionnaires (doublons, traductions répétées, surcharges non déclarées).',
  ])
  assert.equal(r.count, 2)
  // clé absente partout : un seul message, celui du texte sans traduction
  const r2 = report({ dicts: [], shared: SHARED, files: [{ file: 'src/core/x.ts', source: call("'", 'Inconnu'), core: true }] })
  assert.deepEqual(r2.lines, ['src/core/x.ts: Inconnu', '1 texte(s) sans traduction.'])
})

test('isCoreChecked : tout le module sauf le dictionnaire commun, son test et le contrôle', () => {
  assert.deepEqual(['stats.ts', 'format.test.ts', 'i18n.ts', 'i18n-en.ts', 'i18n-en-stats.ts', 'i18n-en.test.ts', 'i18n-check.ts',
    'i18n-check.test.ts', 'notes.md'].filter(isCoreChecked), ['stats.ts', 'format.test.ts', 'i18n.ts'])
})

test('unusedSharedKeys : clé commune citée nulle part signalée, guillemets et échappements reconnus, « // serveur » gardée', () => {
  const shared = [{ file: 'core/i18n-en-commun.ts', source: `const EN = {\n  'Bonjour': 'Hello',\n  "Aujourd'hui": 'Today',\n  'Oublié': 'Forgotten',\n  'Venu du serveur': 'From the server', // serveur : message d'erreur traduit par t(message)\n}\n` }]
  const site = `const a = ${call("'", 'Bonjour')}`
  const app = `const LABEL = { x: 'Aujourd\\'hui' }`
  assert.deepEqual(unusedSharedKeys(shared, [site, app]), ["core/i18n-en-commun.ts:4: clé commune affichée nulle part (ni le site, ni l'app), à retirer → Oublié"])
  assert.equal(unusedSharedKeys(shared, [site]).length, 2)          // « Aujourd'hui » n'est cité que par l'app
  // report : contrôle actif seulement avec le code des deux projets (`everywhere`), compté comme un problème.
  const files = [{ file: 'src/a.tsx', source: site }]
  assert.equal(report({ dicts: [], shared, files }).count, 0)
  const r = report({ dicts: [], shared, files, everywhere: [site, app] })
  assert.equal(r.count, 1)
  assert.equal(r.lines.at(-1), '1 clé(s) du dictionnaire commun affichée(s) nulle part.')
})
