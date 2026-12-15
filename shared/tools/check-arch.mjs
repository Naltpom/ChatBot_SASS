#!/usr/bin/env node
// Sens des imports du site et de l'app (docs/ARCHITECTURE.md §3) appliqué aux emplacements actuels (CONVENTIONS
// « État de la migration »), routes minces de l'app et commentaires.
// Les écarts existants sont dans arch-baseline.json, qui ne peut que diminuer : un écart nouveau fait échouer, un
// écart corrigé aussi tant que sa ligne reste. `--write-baseline` la réécrit, à n'utiliser que pour retirer des lignes.
// Un commentaire daté, nominatif, numéroté (US, PR) ou d'historique net fait échouer, dans tout le code ; les autres
// mots d'historique des lignes ajoutées (« avant », « ancien »…) ne font qu'avertir, car ils ont aussi un sens ordinaire.
import { execFileSync } from 'node:child_process'
import { existsSync, readFileSync, readdirSync, statSync, writeFileSync } from 'node:fs'
import { dirname, join, normalize, relative } from 'node:path'
import { fileURLToPath } from 'node:url'

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..', '..')
const BASELINE = join(ROOT, 'shared/tools/arch-baseline.json')
const SOURCES = ['shared/cm-core', 'cm/src', 'mobile/src']
const EXTENSIONS = ['.ts', '.tsx', '.mts', '.mjs', '.js']

const RULES = [
  { from: 'shared/cm-core/', allow: ['shared/cm-core/'], why: 'shared/cm-core n’importe que shared/cm-core' },
  { from: 'cm/src/core/', allow: ['cm/src/core/'], why: 'core/ n’importe que core/' },
  { from: 'mobile/src/core/', allow: ['mobile/src/core/'], why: 'core/ n’importe que core/' },
  { from: 'cm/src/ui/', deny: ['cm/src/lib/session', 'cm/src/apps/', 'cm/src/shell/'], why: 'ui/ ne connaît ni la session, ni les apps, ni la coque' },
  { from: 'cm/src/lib/', deny: ['cm/src/apps/', 'cm/src/shell/', 'cm/src/ui/'], why: 'lib/ ne connaît ni les écrans ni ui/' },
  { from: 'mobile/src/ui/', deny: ['mobile/src/lib/session.tsx', 'mobile/src/lib/api', 'mobile/src/lib/http', 'mobile/src/apps/', 'mobile/src/shell/', 'mobile/src/app/'], why: 'ui/ ne connaît ni la session ni le métier' },
  { from: 'mobile/src/lib/', deny: ['mobile/src/apps/', 'mobile/src/shell/', 'mobile/src/ui/', 'mobile/src/app/'], why: 'lib/ ne connaît ni les écrans ni ui/' },
  { from: 'mobile/src/apps/', deny: ['mobile/src/app/', 'mobile/src/shell/'], why: 'une app n’importe ni une route ni la coque' },
]

// Une app (ou zone) n'importe aucune autre app, sauf l'index d'une feature d'espace ; entre deux features d'une même
// app, seulement l'index de la feature.
const APP_FILE = /^(cm|mobile)\/src\/apps\/([^/]+)\/(?:([^/]+)\/)?/
const FEATURE_INDEX = /\/index\.tsx?$/
const appImportRefused = (file, target) => {
  const from = APP_FILE.exec(file)
  const to = APP_FILE.exec(target)
  if (!from || !to || from[1] !== to[1]) return false
  if (from[2] !== to[2]) return !(to[2] === 'espace' && to[3] && FEATURE_INDEX.test(target) && target.split('/').length === 6)
  return Boolean(from[3] && to[3] && from[3] !== to[3] && !(FEATURE_INDEX.test(target) && target.split('/').length === 6))
}
const APP_RULE = { from: 'cm/src/apps/, mobile/src/apps/', why: 'une app n’importe pas une autre app (sauf l’index d’une feature d’espace) ; une feature n’importe d’une autre feature que son index' }

const HISTORY = /\b\d{1,2}\/\d{1,2}\/20\d\d\b|\b20\d\d-\d\d|\bNathan\b|\bUS ?#|\bPR-|\bavant\b|\bdepuis le\b|désormais|\banciens?\b|\banciennes?\b|remplacé/i
const STRICT = /\b\d{1,2}\/\d{1,2}\/20\d\d\b|\b20\d\d-\d\d-\d\d\b|\bNathan\b|\bUS ?#?\d+|\buser story( cm)? ?#?\d+|\bPR[- ]?#?\d+|désormais|anciennement|remplacé par|depuis le \d/i
const COMMENT = /\/\/|\/\*|^\s*\*|\{\/\*|(^|\s)#\s|"""/

function files(dir, extensions = EXTENSIONS) {
  const out = []
  for (const name of readdirSync(join(ROOT, dir))) {
    if (name === 'node_modules') continue
    const rel = `${dir}/${name}`
    if (statSync(join(ROOT, rel)).isDirectory()) out.push(...files(rel, extensions))
    else if (extensions.some(e => name.endsWith(e))) out.push(rel)
  }
  return out
}

function resolve(file, spec) {
  if (!spec.startsWith('.')) return null
  const base = normalize(join(dirname(file), spec)).replaceAll('\\', '/')
  for (const candidate of [base, ...EXTENSIONS.map(e => base + e), ...EXTENSIONS.map(e => `${base}/index${e}`)])
    if (existsSync(join(ROOT, candidate)) && statSync(join(ROOT, candidate)).isFile()) return candidate
  return base
}

const IMPORT = /(?:^|\s)(?:import|export)\s[^'"]*?from\s*['"]([^'"]+)['"]|(?:^|\s)import\s*\(?\s*['"]([^'"]+)['"]/gm

export function scan() {
  const imports = []
  const thickRoutes = []
  for (const dir of SOURCES) for (const file of files(dir)) {
    const src = readFileSync(join(ROOT, file), 'utf8')
    for (const m of src.matchAll(IMPORT)) {
      const target = resolve(file, m[1] ?? m[2])
      if (!target) continue
      for (const rule of RULES) {
        if (!file.startsWith(rule.from)) continue
        const bad = rule.allow ? !rule.allow.some(p => target.startsWith(p)) : rule.deny.some(p => target.startsWith(p))
        if (bad) imports.push(`${file} -> ${target}`)
      }
      if (appImportRefused(file, target)) imports.push(`${file} -> ${target}`)
    }
    if (file.startsWith('mobile/src/app/') && src.split('\n').filter(l => l.trim()).length > 5) thickRoutes.push(file)
  }
  return { imports: [...new Set(imports)].sort(), thickRoutes: thickRoutes.sort() }
}

/** Partie commentaire d'une ligne : après `#` (Python), après `//` hors adresse web, ou la ligne d'un bloc `/* … *\/`. */
function commentPart(line, python) {
  if (python) {
    const m = line.match(/(^|\s)#\s?(.*)$/)
    return m ? m[2] : ''
  }
  if (/^\s*(\/\*|\*)/.test(line)) return line
  const m = line.match(/(^|[^:])\/\/(.*)$/) ?? line.match(/\/\*(.*)$/) ?? line.match(/\{\/\*(.*)$/)
  return m ? m[m.length - 1] : ''
}

function strictComments() {
  const out = []
  const dirs = [...SOURCES, 'api/src']
  for (const dir of dirs) for (const file of files(dir, dir === 'api/src' ? ['.py'] : EXTENSIONS)) {
    if (file.startsWith('cm/src/core/') || file.startsWith('mobile/src/core/')) continue
    let docstring = false
    readFileSync(join(ROOT, file), 'utf8').split('\n').forEach((line, i) => {
      const quotes = file.endsWith('.py') ? (line.match(/"""/g) ?? []).length : 0
      const opens = !docstring && /^\s*[rRuU]?"""/.test(line)
      const text = docstring || opens ? line : commentPart(line, file.endsWith('.py'))
      if (quotes % 2 && (docstring || opens)) docstring = !docstring
      if (text && STRICT.test(text)) out.push(`${file}:${i + 1} : ${line.trim()}`)
    })
  }
  return out
}

function addedCommentWarnings(base) {
  let diff
  try {
    diff = execFileSync('git', ['diff', '--unified=0', base, 'HEAD', '--', ...SOURCES, 'api/src', ':!cm/src/core', ':!mobile/src/core'], { cwd: ROOT, encoding: 'utf8', maxBuffer: 1 << 28, stdio: ['ignore', 'pipe', 'ignore'] })
  } catch {
    return [`commentaires non vérifiés : base ${base} introuvable`]
  }
  const out = []
  let file = ''
  for (const line of diff.split('\n')) {
    if (line.startsWith('+++ ')) file = line.slice(6)
    else if (line.startsWith('+') && COMMENT.test(line.slice(1)) && HISTORY.test(line)) out.push(`${file} : ${line.slice(1).trim()}`)
  }
  return out
}

function main() {
  const args = process.argv.slice(2)
  const actual = scan()
  if (args.includes('--write-baseline')) {
    writeFileSync(BASELINE, `${JSON.stringify(actual, null, 2)}\n`)
    return
  }
  const baseline = JSON.parse(readFileSync(BASELINE, 'utf8'))
  let failed = false
  for (const [kind, title] of [['imports', 'import interdit'], ['thickRoutes', 'route de l’app qui n’est pas un simple réexport']]) {
    const added = actual[kind].filter(k => !baseline[kind].includes(k))
    const fixed = baseline[kind].filter(k => !actual[kind].includes(k))
    if (added.length) { failed = true; console.error(`✗ ${title} (nouveau, à corriger) :\n  ${added.join('\n  ')}`) }
    if (fixed.length) { failed = true; console.error(`✗ ${title} corrigé : retire sa ligne de ${relative(ROOT, BASELINE)} :\n  ${fixed.join('\n  ')}`) }
  }
  const strict = strictComments()
  if (strict.length) {
    failed = true
    console.error(`✗ commentaire daté, nominatif, numéroté ou d'historique (CLAUDE.md « Commentaires ») :\n  ${strict.join('\n  ')}`)
  }
  if (failed) for (const rule of [...RULES, APP_RULE]) console.error(`  règle : ${rule.from} : ${rule.why}`)
  const baseIndex = args.indexOf('--base')
  const warnings = addedCommentWarnings(baseIndex >= 0 ? args[baseIndex + 1] : 'origin/master')
  for (const w of warnings) console.warn(`⚠ commentaire d’historique ou de référence (CLAUDE.md « Commentaires ») : ${w}`)
  if (failed) process.exit(1)
  console.log(`Architecture conforme à la baseline (${actual.imports.length} imports et ${actual.thickRoutes.length} routes en écart connus).`)
}

if (process.argv[1] === fileURLToPath(import.meta.url)) main()
