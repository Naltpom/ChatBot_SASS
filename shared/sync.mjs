// Module commun du site (cm/) et de l'app (mobile/) : shared/cm-core/ est la SEULE source ; ce script le recopie dans
// cm/src/core/ et mobile/src/core/ (chaque projet se construit seul : l'image Docker du site ne voit que cm/).
//   node shared/sync.mjs           recopie
//   node shared/sync.mjs --check   vérifie que les copies sont à jour (CI : cm-web et mobile)
import { existsSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

const root = new URL('..', import.meta.url).pathname
const src = join(root, 'shared/cm-core')
const dests = [join(root, 'cm/src/core'), join(root, 'mobile/src/core')]
const check = process.argv.includes('--check')
const head = f => `// FICHIER COPIÉ depuis shared/cm-core/${f} : ne le modifiez pas ici (node shared/sync.mjs).\n`
const files = readdirSync(src).filter(f => f.endsWith('.ts')).sort()
let bad = 0
for (const d of dests) {
  if (!check) mkdirSync(d, { recursive: true })
  const want = new Map(files.map(f => [f, head(f) + readFileSync(join(src, f), 'utf8')]))
  const have = existsSync(d) ? readdirSync(d).filter(f => f.endsWith('.ts')) : []
  for (const [f, text] of want) {
    const p = join(d, f)
    const cur = existsSync(p) ? readFileSync(p, 'utf8') : null
    if (cur === text) continue
    if (check) { console.log(`pas à jour : ${p.replace(root, '')}`); bad++ } else writeFileSync(p, text)
  }
  for (const f of have) {
    if (want.has(f)) continue
    if (check) { console.log(`en trop : ${join(d, f).replace(root, '')}`); bad++ } else rmSync(join(d, f))
  }
}
if (check) {
  console.log(bad ? `${bad} copie(s) de shared/cm-core à refaire : node shared/sync.mjs` : 'Copies de shared/cm-core à jour.')
  process.exit(bad ? 1 : 0)
}
console.log(`shared/cm-core recopié dans ${dests.length} projets (${files.length} fichiers).`)
