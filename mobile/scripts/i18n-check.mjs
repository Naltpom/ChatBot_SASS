// Liste les textes passés à t('…') sans traduction anglaise et les problèmes des dictionnaires (doublons, clés qui
// répètent ou surchargent sans le dire le dictionnaire commun, clés du module commun absentes du commun, et, dans le
// dépôt complet, clés du dictionnaire commun citées ni par le site ni par l'app).
// Usage : node --experimental-strip-types scripts/i18n-check.mjs [fichiers…]   (sans argument : tout src/)
// Les règles sont communes au site et à l'app : src/core/i18n-check.ts (shared/cm-core/) ; ce script ne fait que
// lire les fichiers. Le même script sert aux deux projets (le contrôle des imports ne joue que là où src/lib/i18n.ts
// existe : l'app, qui importe ses dictionnaires un par un).
import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs'
import { basename, join } from 'node:path'
import { isCoreChecked, isCoreDict, report } from '../src/core/i18n-check.ts'

const root = new URL('../src/', import.meta.url).pathname
const walk = d => readdirSync(d).flatMap(f => { const p = join(d, f); return statSync(p).isDirectory() ? walk(p) : /\.(tsx?|mjs)$/.test(f) ? [p] : [] })
const dictDir = join(root, 'i18n/en'), coreDir = join(root, 'core'), index = join(root, 'lib/i18n.ts')
// Fichier du module commun (src/core/) : ses clés doivent être dans le dictionnaire commun.
const inCore = p => p.startsWith(coreDir + '/')
const read = file => ({ file, source: readFileSync(file, 'utf8'), core: inCore(file) && isCoreChecked(basename(file)) })
// Dictionnaire propre du projet, et dictionnaire commun (core/i18n-en*.ts, recopié de shared/cm-core/).
const dictFiles = readdirSync(dictDir)
const dicts = dictFiles.map(f => join(dictDir, f)).map(read)
const shared = (existsSync(coreDir) ? readdirSync(coreDir).filter(isCoreDict).map(f => join(coreDir, f)) : []).map(read)
const args = process.argv.slice(2)
// Ni les dictionnaires, ni le moteur, ni le dictionnaire commun et son test (aucun texte d'interface).
const files = (args.length ? args : walk(root).filter(p => !p.includes('/i18n/') && !p.endsWith('/i18n.ts')
  && !(inCore(p) && /^i18n-en/.test(basename(p))))).map(read)
const imports = existsSync(index) ? { indexSource: readFileSync(index, 'utf8'), dictFiles } : undefined
// Clés communes citées nulle part : il faut le code des deux projets (dépôt complet ; l'image Docker du site ne voit
// que cm/, le contrôle y est sauté). Code seulement : ni tests, ni dictionnaires.
const project = basename(join(root, '..')), sibling = join(root, '../..', project === 'cm' ? 'mobile' : 'cm', 'src')
const isCode = p => !/\.test\.tsx?$/.test(p) && !p.includes('/i18n/en/') && !/\/core\/i18n-en[^/]*\.ts$/.test(p)
const everywhere = !args.length && existsSync(join(sibling, 'core'))
  ? [...walk(root), ...walk(sibling)].filter(isCode).map(p => readFileSync(p, 'utf8')) : undefined
const { lines, count } = report({ dicts, shared, files, imports, everywhere })
for (const l of lines) console.log(l)
process.exit(count ? 1 : 0)
