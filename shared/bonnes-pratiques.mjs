// Contrôles des bonnes pratiques de cm/ et mobile/ (docs/BONNES-PRATIQUES.md).
//   node shared/bonnes-pratiques.mjs cliquet --base <ref>
//     refuse toute suppression ESLint nouvelle ou en hausse par rapport à <ref> ; code 1 si refus, 0 sinon,
//     2 si la commande est mal formée ou si git échoue.
import { execFileSync } from 'node:child_process'
import { existsSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

export const PROJECTS = ['cm', 'mobile']
export const SUPPRESSIONS_FILE = 'eslint-suppressions.json'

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
 * renommage (C pour une copie). Rend les renommages internes au projet, chemins relatifs au projet.
 */
export function parseRenames(nameStatus, project) {
  const prefix = `${project}/`
  const tokens = nameStatus.split('\0')
  const renames = []
  for (let i = 0; i < tokens.length && tokens[i]; ) {
    const status = tokens[i]
    const twoPaths = status.startsWith('R') || status.startsWith('C')
    const from = tokens[i + 1]
    const to = twoPaths ? tokens[i + 2] : undefined
    i += twoPaths ? 3 : 2
    if (!status.startsWith('R') || !from?.startsWith(prefix) || !to?.startsWith(prefix)) continue
    renames.push({ from: from.slice(prefix.length), to: to.slice(prefix.length) })
  }
  return renames
}

/** Compteurs de la base reportés sur le nouveau chemin de chaque fichier renommé. */
export function applyRenames(base, renames) {
  const moved = structuredClone(base)
  const renamedFrom = {}
  for (const { from, to } of renames) {
    const rules = moved[from]
    if (!rules) continue
    delete moved[from]
    moved[to] ??= {}
    for (const [rule, { count }] of Object.entries(rules)) {
      moved[to][rule] = { count: (moved[to][rule]?.count ?? 0) + count }
    }
    renamedFrom[to] = from
  }
  return { base: moved, renamedFrom }
}

/** Entrées de `current` absentes de `base` ou dont le compteur dépasse celui de la base. */
export function compareSuppressions(base, current, renames = []) {
  const { base: effective, renamedFrom } = applyRenames(base, renames)
  const refusals = []
  for (const file of Object.keys(current).sort()) {
    for (const rule of Object.keys(current[file]).sort()) {
      const currentCount = current[file][rule].count
      const baseCount = effective[file]?.[rule]?.count ?? 0
      if (currentCount <= baseCount) continue
      refusals.push({ file, rule, baseCount, currentCount, renamedFrom: renamedFrom[file] ?? null })
    }
  }
  return refusals
}

export function formatRefusal(project, refusal) {
  const { file, rule, baseCount, currentCount, renamedFrom } = refusal
  const kind = baseCount === 0 ? 'nouvelle entrée' : 'compteur en hausse'
  const origin = renamedFrom ? ` (renommé depuis ${renamedFrom})` : ''
  return `${project}/${SUPPRESSIONS_FILE} : ${kind} pour ${file}${origin}, règle ${rule} : ` +
    `${baseCount} à la base, ${currentCount} maintenant.`
}

/** `base` vaut null quand le fichier n'existe pas à la base : rien à comparer, accepté. */
export function checkProject(project, base, current, renames) {
  if (base === null) return { project, baseMissing: true, refusals: [] }
  return { project, baseMissing: false, refusals: compareSuppressions(base, current ?? {}, renames) }
}

export function ratchetReport(results, ref) {
  const lines = []
  let refused = 0
  for (const { project, baseMissing, refusals } of results) {
    if (baseMissing) lines.push(`${project}/${SUPPRESSIONS_FILE} absent de ${ref} : accepté.`)
    for (const refusal of refusals) lines.push(formatRefusal(project, refusal))
    refused += refusals.length
  }
  if (refused) {
    lines.push(`Cliquet refusé : ${refused} suppression(s) ESLint nouvelle(s) ou en hausse par rapport à ${ref}. ` +
      'Corrigez la violation ajoutée au lieu de la geler (docs/BONNES-PRATIQUES.md).')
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

function parseJson(text, where) {
  try { return JSON.parse(text) } catch (error) { throw new UsageError(`${where} : JSON illisible (${error.message})`) }
}

function readBase(root, ref, project) {
  const spec = `${ref}:${project}/${SUPPRESSIONS_FILE}`
  if (!gitSucceeds(root, ['cat-file', '-e', spec])) return null
  return parseJson(git(root, ['show', spec]), spec)
}

function readCurrent(root, project) {
  const path = join(root, project, SUPPRESSIONS_FILE)
  if (!existsSync(path)) return null
  return parseJson(readFileSync(path, 'utf8'), `${project}/${SUPPRESSIONS_FILE}`)
}

export function runRatchet(options, root = repoRoot()) {
  const ref = options.base
  if (typeof ref !== 'string') throw new UsageError('cliquet : --base <ref> est obligatoire')
  if (!gitSucceeds(root, ['rev-parse', '--verify', '--quiet', `${ref}^{commit}`])) {
    throw new UsageError(`cliquet : référence git introuvable : ${ref}`)
  }
  // Comparaison avec l'arbre de travail : un déplacement fait par git mv compte dès qu'il est indexé, sans commit.
  const nameStatus = git(root, ['diff', '-M', '--name-status', '-z', ref, '--', ...PROJECTS])
  const results = PROJECTS.map(project =>
    checkProject(project, readBase(root, ref, project), readCurrent(root, project), parseRenames(nameStatus, project)))
  return ratchetReport(results, ref)
}

const COMMANDS = { cliquet: runRatchet }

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
