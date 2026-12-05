// Contrôles des bonnes pratiques de cm/ et mobile/ (docs/BONNES-PRATIQUES.md). Racine : git rev-parse --show-toplevel.
//   node shared/bonnes-pratiques.mjs cliquet --base <ref>
//     refuse toute suppression ESLint nouvelle ou en hausse par rapport à <ref> ; un fichier de suppressions absent de
//     <ref> ou absent de l'arbre : accepté. Code 1 si refus, 0 sinon.
//   node shared/bonnes-pratiques.mjs score [--json]
//     mesure les grilles du site (S01…S31) et de l'app (A01…A10), définies dans bonnes-pratiques-grilles.mjs, et le
//     stock gelé par règle ; code 0 quel que soit le score.
//   Code 2 : commande mal formée, référence ou commande git en échec, fichier JSON présent mais illisible.
import { execFileSync } from 'node:child_process'
import { existsSync, readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { STATE_LABELS, gridScore, measureApp, measureSite, stripCssComments } from './bonnes-pratiques-grilles.mjs'

export const PROJECTS = ['cm', 'mobile']
export const SUPPRESSIONS_FILE = 'eslint-suppressions.json'
export const MOVED_FILE_PROCEDURE = 'procédure « fichier déplacé » de docs/BONNES-PRATIQUES.md'

export class UsageError extends Error {}

export function parseArgs(argv) {
  const [command, ...rest] = argv
  const options = {}
  for (let i = 0; i < rest.length; i++) {
    const arg = rest[i]
    if (!arg.startsWith('--')) throw new UsageError(`argument inattendu : ${arg}`)
    const name = arg.slice(2)
    const next = rest[i + 1]
    if (next === undefined || next.startsWith('--')) options[name] = true
    else { options[name] = next; i++ }
  }
  return { command, options }
}

/**
 * Sortie de `git diff -M --name-status -z` : `<statut>\0<chemin>\0`, ou `R<score>\0<source>\0<cible>\0` pour un
 * renommage (C pour une copie). Chemins relatifs au projet ; un renommage qui sort du projet compte comme une
 * suppression, un renommage qui y entre ou une copie comme un ajout.
 */
export function parseNameStatus(nameStatus, project) {
  const prefix = `${project}/`
  const inProject = (path) => path?.startsWith(prefix) ?? false
  const local = (path) => path.slice(prefix.length)
  const tokens = nameStatus.split('\0')
  const changes = { renames: [], added: [], deleted: [] }
  for (let i = 0; i < tokens.length && tokens[i]; ) {
    const status = tokens[i]
    const twoPaths = status.startsWith('R') || status.startsWith('C')
    const from = tokens[i + 1]
    const to = twoPaths ? tokens[i + 2] : undefined
    i += twoPaths ? 3 : 2
    if (status.startsWith('R')) {
      if (inProject(from) && inProject(to)) changes.renames.push({ from: local(from), to: local(to) })
      else if (inProject(from)) changes.deleted.push(local(from))
      else if (inProject(to)) changes.added.push(local(to))
    } else if (status.startsWith('C')) {
      if (inProject(to)) changes.added.push(local(to))
    } else if (status === 'A' && inProject(from)) changes.added.push(local(from))
    else if (status === 'D' && inProject(from)) changes.deleted.push(local(from))
  }
  return changes
}

/**
 * Compteurs de la base reportés sur le nouveau chemin de chaque fichier renommé. Toutes les sources sont lues dans la
 * base d'origine : le résultat ne dépend pas de l'ordre des renommages (échange A ↔ B compris).
 */
export function applyRenames(base, renames) {
  const sources = new Set(renames.map(({ from }) => from))
  const moved = {}
  for (const [file, rules] of Object.entries(base)) {
    if (!sources.has(file)) moved[file] = structuredClone(rules)
  }
  const renamedFrom = {}
  const renamedTo = {}
  for (const { from, to } of renames) {
    renamedFrom[to] = from
    renamedTo[from] = to
    const rules = base[from]
    if (!rules) continue
    moved[to] ??= {}
    for (const [rule, { count }] of Object.entries(rules)) {
      moved[to][rule] = { count: (moved[to][rule]?.count ?? 0) + count }
    }
  }
  return { base: moved, renamedFrom, renamedTo }
}

const baseName = (path) => path.slice(path.lastIndexOf('/') + 1)

/** Clé d'appariement : nom de base, l'extension `.ts` ↔ `.tsx` près (`Liste.ts` et `Liste.tsx` ont la même clé). */
export function moveKey(path) {
  const name = baseName(path)
  const stem = /^(.*)\.tsx?$/.exec(name)?.[1]
  return stem === undefined ? name : `${stem}.ts(x)`
}

/**
 * Repli quand git ne reconnaît pas un déplacement (petit fichier déplacé puis retouché : suppression + ajout). Un
 * fichier ajouté n'est apparié à un fichier supprimé que si ce sont les seuls, chacun de son côté, à porter
 * cette clé (`index.tsx` ou `styles.css` en plusieurs exemplaires : pas de paire). La paire vaut renommage : l'ancien
 * chemin resté dans `current` est refusé comme entrée d'un fichier renommé et compte comme entièrement libéré, et la
 * hausse d'une règle du nouveau fichier est acceptée si l'ancien en avait au moins autant à la base.
 */
export function compensateMoves(refusals, base, current, added, deleted) {
  const byKey = (files) => {
    const groups = new Map()
    for (const file of new Set(files)) groups.set(moveKey(file), [...(groups.get(moveKey(file)) ?? []), file])
    return groups
  }
  const addedByKey = byKey(added)
  const deletedByKey = byKey(deleted)
  const pairs = {}
  const pairedFrom = {}
  for (const [key, [file, ...otherAdded]] of addedByKey) {
    const [from, ...otherDeleted] = deletedByKey.get(key) ?? []
    if (from !== undefined && otherAdded.length === 0 && otherDeleted.length === 0) {
      pairs[file] = from
      pairedFrom[from] = file
    }
  }
  const kept = []
  const compensated = []
  for (const refusal of refusals) {
    const { file, rule, baseCount, currentCount } = refusal
    if (pairedFrom[file] !== undefined) continue
    const from = pairs[file]
    if (from === undefined) {
      kept.push({ ...refusal, pairedWith: null })
      continue
    }
    const released = base[from]?.[rule]?.count ?? 0
    if (currentCount - baseCount <= released) {
      compensated.push({ from, to: file, rule, count: currentCount - baseCount })
    } else {
      kept.push({ ...refusal, pairedWith: { file: from, released } })
    }
  }
  for (const [from, to] of Object.entries(pairedFrom)) {
    for (const [rule, { count }] of Object.entries(current[from] ?? {})) {
      kept.push({
        file: from, rule, baseCount: 0, currentCount: count, renamedFrom: null, renamedTo: to, added: false,
        pairedWith: null,
      })
    }
  }
  const order = (a, b) => (a.file === b.file ? (a.rule < b.rule ? -1 : 1) : a.file < b.file ? -1 : 1)
  return { refusals: kept.sort(order), compensated }
}

/** Entrées de `current` absentes de `base` ou dont le compteur dépasse celui de la base. */
export function compareSuppressions(base, current, { renames = [], added = [], deleted = [] } = {}) {
  const { base: effective, renamedFrom, renamedTo } = applyRenames(base, renames)
  const addedFiles = new Set(added)
  const refusals = []
  for (const file of Object.keys(current).sort()) {
    for (const rule of Object.keys(current[file]).sort()) {
      const currentCount = current[file][rule].count
      const baseCount = effective[file]?.[rule]?.count ?? 0
      if (currentCount <= baseCount) continue
      refusals.push({
        file, rule, baseCount, currentCount,
        renamedFrom: renamedFrom[file] ?? null,
        renamedTo: renamedFrom[file] ? null : renamedTo[file] ?? null,
        added: addedFiles.has(file),
      })
    }
  }
  return compensateMoves(refusals, effective, current, added, deleted)
}

export function formatRefusal(project, refusal) {
  const { file, rule, baseCount, currentCount, renamedFrom, renamedTo, added, pairedWith } = refusal
  if (renamedTo) {
    return `${project}/${SUPPRESSIONS_FILE} : entrée d'un fichier renommé (${file} → ${renamedTo}), règle ${rule}, ` +
      `${currentCount} gelée(s) sous l'ancien chemin : appliquez la ${MOVED_FILE_PROCEDURE} (\`npm run lint:prune\` ` +
      'retire l\'ancien chemin).'
  }
  const kind = baseCount === 0 ? 'nouvelle entrée' : 'compteur en hausse'
  const origin = renamedFrom ? ` (renommé depuis ${renamedFrom})` : ''
  const paired = pairedWith
    ? ` Fichier ajouté apparié à ${pairedWith.file} (supprimé), qui en avait ${pairedWith.released} à la base : ` +
      'le déplacement a ajouté des violations, corrigez-les au lieu de les geler.'
    : ''
  const moved = added && !pairedWith
    ? ' Fichier ajouté sans paire unique de même nom avec un fichier supprimé qui compense. ' +
      `S'il a été déplacé, ${MOVED_FILE_PROCEDURE} (§8.5) : garder le fichier semblable à 50 % au moins ou seul de son ` +
      'nom de base, faire la réécriture dans une autre PR que le déplacement, ou corriger les violations au lieu de les geler.'
    : ''
  return `${project}/${SUPPRESSIONS_FILE} : ${kind} pour ${file}${origin}, règle ${rule} : ` +
    `${baseCount} à la base, ${currentCount} maintenant.${paired}${moved}`
}

/** `base` vaut null quand le fichier n'existe pas à la base, `current` quand il n'existe pas dans l'arbre : accepté. */
export function checkProject(project, base, current, changes = {}) {
  const result = { project, baseMissing: base === null, currentMissing: current === null, refusals: [], compensated: [] }
  if (base === null) return result
  return { ...result, ...compareSuppressions(base, current ?? {}, changes) }
}

export function ratchetReport(results, ref) {
  const lines = []
  let refused = 0
  let stale = 0
  for (const { project, baseMissing, currentMissing, refusals, compensated = [] } of results) {
    const file = `${project}/${SUPPRESSIONS_FILE}`
    if (baseMissing) lines.push(`${file} absent de ${ref} : accepté.`)
    else if (currentMissing) lines.push(`${file} absent de l'arbre : accepté.`)
    for (const { from, to, rule, count } of compensated) {
      lines.push(`${file} : ${to} apparié à ${from} (supprimé), règle ${rule}, ${count} suppression(s) reportée(s) : ` +
        'accepté.')
    }
    for (const refusal of refusals) lines.push(formatRefusal(project, refusal))
    refused += refusals.length
    stale += refusals.filter(({ renamedTo }) => renamedTo).length
  }
  if (refused) {
    const fix = refused > stale ? ' Corrigez la violation ajoutée au lieu de la geler (docs/BONNES-PRATIQUES.md).' : ''
    const prune = stale ? ' Lancez `npm run lint:prune` dans la partie concernée pour retirer l\'ancien chemin.' : ''
    lines.push(`Cliquet refusé : ${refused} refus par rapport à ${ref}.${fix}${prune}`)
  } else {
    lines.push(`Cliquet accepté : aucune suppression ESLint nouvelle ni en hausse par rapport à ${ref}.`)
  }
  return { text: lines.join('\n'), code: refused ? 1 : 0 }
}

function git(root, args) {
  return execFileSync('git', args, { cwd: root, encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] })
}

function gitSucceeds(root, args) {
  try { git(root, args); return true } catch { return false }
}

export function repoRoot(cwd = process.cwd()) {
  return git(cwd, ['rev-parse', '--show-toplevel']).trim()
}

/** JSONC (tsconfig) → JSON : commentaires `//` et `/* *\/` et virgules finales retirés hors des chaînes. */
export function stripJsonc(text) {
  let out = ''
  for (let i = 0; i < text.length; i++) {
    const ch = text[i]
    if (ch === '"') {
      let end = i + 1
      while (end < text.length && text[end] !== '"') end += text[end] === '\\' ? 2 : 1
      out += text.slice(i, end + 1)
      i = end
    } else if (ch === '/' && text[i + 1] === '/') {
      while (i < text.length && text[i] !== '\n') i++
      out += '\n'
    } else if (ch === '/' && text[i + 1] === '*') {
      const end = text.indexOf('*/', i + 2)
      i = end === -1 ? text.length : end + 1
      out += ' '
    } else {
      out += ch
    }
  }
  return out.replace(/,(\s*[}\]])|("(?:[^"\\]|\\.)*")/g, (match, closing, string) => string ?? closing)
}

function parseJson(text, where, { jsonc = false } = {}) {
  try { return JSON.parse(jsonc ? stripJsonc(text) : text) } catch (error) {
    throw new UsageError(`${where} : JSON illisible (${error.message})`)
  }
}

function readBase(root, ref, project) {
  const spec = `${ref}:${project}/${SUPPRESSIONS_FILE}`
  if (!gitSucceeds(root, ['cat-file', '-e', spec])) return null
  return parseJson(git(root, ['show', spec]), spec)
}

/** Fichier JSON de l'arbre, relatif à la racine ; null s'il est absent, UsageError s'il est illisible. */
function readJsonFile(root, path, options) {
  const full = join(root, path)
  if (!existsSync(full)) return null
  return parseJson(readFileSync(full, 'utf8'), path, options)
}

function readCurrent(root, project) {
  return readJsonFile(root, `${project}/${SUPPRESSIONS_FILE}`)
}

export function runRatchet(options, root = repoRoot()) {
  const ref = options.base
  if (typeof ref !== 'string') throw new UsageError('cliquet : --base <ref> est obligatoire')
  if (!gitSucceeds(root, ['rev-parse', '--verify', '--quiet', `${ref}^{commit}`])) {
    throw new UsageError(`cliquet : référence git introuvable : ${ref}`)
  }
  // Comparaison avec l'arbre de travail : un déplacement fait par git mv compte dès qu'il est indexé, sans commit.
  // renameLimit=0 : sans plafond ; avec le plafond par défaut (1000), git abandonne la détection des renommages et rend
  // des suppressions et des ajouts.
  const nameStatus = git(root, ['-c', 'diff.renameLimit=0', 'diff', '-M', '--name-status', '-z', ref, '--', ...PROJECTS])
  const results = PROJECTS.map((project) =>
    checkProject(project, readBase(root, ref, project), readCurrent(root, project), parseNameStatus(nameStatus, project)))
  return ratchetReport(results, ref)
}

function sourceFiles(dir, extensions, skip) {
  if (!existsSync(dir)) return []
  const files = []
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name)
    if (entry.isDirectory()) {
      if (path !== skip) files.push(...sourceFiles(path, extensions, skip))
    } else if (extensions.some((extension) => entry.name.endsWith(extension))) {
      files.push(path)
    }
  }
  return files.sort()
}

const readText = (path) => readFileSync(path, 'utf8')
const readOptional = (path) => (existsSync(path) ? readText(path) : null)

/** Textes du site : `cm/src/**` hors `cm/src/core/`, CSS sans commentaires, et `cm/index.html`. */
export function siteCorpus(root) {
  const src = join(root, 'cm', 'src')
  const files = sourceFiles(src, ['.css', '.ts', '.tsx'], join(src, 'core'))
  const css = files.filter((file) => file.endsWith('.css')).map((file) => stripCssComments(readText(file)))
  const tsx = files.filter((file) => file.endsWith('.tsx')).map(readText)
  const ts = [...files.filter((file) => file.endsWith('.ts')).map(readText), ...tsx]
  const html = readOptional(join(root, 'cm', 'index.html'))
  return { css, ts, tsx, html: html === null ? [] : [html] }
}

/** Textes de l'app : `mobile/src/**` hors `mobile/src/core/`, dépendances et `strict` du tsconfig (JSONC). */
export function appCorpus(root) {
  const src = join(root, 'mobile', 'src')
  const texts = sourceFiles(src, ['.ts', '.tsx'], join(src, 'core')).map(readText)
  const pkg = readJsonFile(root, 'mobile/package.json') ?? {}
  const tsconfig = readJsonFile(root, 'mobile/tsconfig.json', { jsonc: true })
  return {
    texts,
    deps: { ...pkg.dependencies, ...pkg.devDependencies },
    strict: tsconfig?.compilerOptions?.strict === true,
  }
}

/** Stock d'un fichier de suppressions : total, fichiers et compteur par règle (du plus grand au plus petit). */
export function aggregateStock(suppressions) {
  if (suppressions === null) return { present: false, total: 0, files: 0, rules: [] }
  const byRule = {}
  for (const rules of Object.values(suppressions)) {
    for (const [rule, { count }] of Object.entries(rules)) byRule[rule] = (byRule[rule] ?? 0) + count
  }
  const rules = Object.entries(byRule)
    .map(([rule, count]) => ({ rule, count }))
    .sort((x, y) => y.count - x.count || x.rule.localeCompare(y.rule))
  const total = rules.reduce((sum, { count }) => sum + count, 0)
  return { present: true, total, files: Object.keys(suppressions).length, rules }
}

const GRIDS = [
  { id: 'site', title: 'Grille du site (cm/)', measure: (root) => measureSite(siteCorpus(root)) },
  { id: 'app', title: "Grille de l'app (mobile/)", measure: (root) => measureApp(appCorpus(root)) },
]
const STOCK_TITLES = { cm: 'site (cm/)', mobile: 'app (mobile/)' }

export function computeScore(root) {
  const grids = GRIDS.map(({ id, title, measure }) => {
    const points = measure(root)
    return { id, title, ...gridScore(points.map(({ state }) => state)), points }
  })
  const stock = Object.fromEntries(PROJECTS.map((project) => [project, aggregateStock(readCurrent(root, project))]))
  return { grids, stock }
}

export function formatScore({ grids, stock }) {
  const lines = []
  for (const grid of grids) {
    lines.push(`${grid.title} : ${grid.score} % — ${grid.adopted} adopté(s), ${grid.partial} partiel(s), ` +
      `${grid.absent} absent(s) sur ${grid.total}`)
    const width = Math.max(5, ...grid.points.map(({ name }) => name.length))
    lines.push(`  id   ${'point'.padEnd(width)}  état     mesure`)
    for (const point of grid.points) {
      lines.push(`  ${point.id}  ${point.name.padEnd(width)}  ${STATE_LABELS[point.state].padEnd(7)}  ${point.text}`)
    }
    lines.push('')
  }
  lines.push(`Stock gelé (${SUPPRESSIONS_FILE})`)
  for (const project of PROJECTS) {
    const { present, total, files, rules } = stock[project]
    if (!present) { lines.push(`  ${STOCK_TITLES[project]} : pas de fichier de suppressions`); continue }
    lines.push(`  ${STOCK_TITLES[project]} : ${total} suppression(s) dans ${files} fichier(s)`)
    const width = Math.max(0, ...rules.map(({ rule }) => rule.length))
    for (const { rule, count } of rules) lines.push(`    ${rule.padEnd(width)}  ${count}`)
  }
  return lines.join('\n')
}

export function runScore(options, root = repoRoot()) {
  const unknown = Object.keys(options).filter((name) => name !== 'json')
  if (unknown.length) throw new UsageError(`score : option inconnue : --${unknown[0]} ; attendu : [--json]`)
  if (options.json !== undefined && options.json !== true) throw new UsageError('score : --json ne prend pas de valeur')
  const result = computeScore(root)
  return { text: options.json ? JSON.stringify({ root, ...result }, null, 2) : formatScore(result), code: 0 }
}

const COMMANDS = { cliquet: runRatchet, score: runScore }

export function main(argv) {
  try {
    const { command, options } = parseArgs(argv)
    const run = COMMANDS[command]
    if (!run) throw new UsageError(`sous-commande inconnue : ${command ?? '(aucune)'} ; attendu : ${Object.keys(COMMANDS).join(', ')}`)
    const { text, code } = run(options)
    console.log(text)
    return code
  } catch (error) {
    console.error(error instanceof UsageError ? error.message : `erreur : ${error.stderr?.trim() || error.message}`)
    return 2
  }
}

if (process.argv[1] === fileURLToPath(import.meta.url)) process.exitCode = main(process.argv.slice(2))
