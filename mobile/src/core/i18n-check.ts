// FICHIER COPIÉ depuis shared/cm-core/i18n-check.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Cœur de `npm run i18n:check`, commun au site (cm/scripts/i18n-check.mjs) et à l'app (mobile/scripts/i18n-check.mjs).
// Ne modifiez que shared/cm-core/ : `node shared/sync.mjs` recopie ce fichier dans cm/src/core/ et mobile/src/core/.
// Fonctions pures sur du texte (aucun accès aux fichiers) : chaque script lit ses fichiers et les passe ici, ce qui
// laisse les tests vérifier les règles sur des sources d'exemple.
//
// Ce qui est contrôlé :
// - chaque appel littéral de t (texte entre guillemets) a sa clé dans le dictionnaire anglais du projet
//   (dictionnaire propre src/i18n/en/*.ts, plus le dictionnaire commun src/core/i18n-en*.ts) ;
// - un t avec ${…} est refusé : sa clé change à chaque appel, il faut {nom} et des valeurs ;
// - un t du module commun (src/core/) a sa clé dans le dictionnaire COMMUN : sinon l'autre projet, qui recopie le
//   même fichier, l'afficherait en français ;
// - les dictionnaires propres n'ont qu'une entrée par clé (réparti sur deux fichiers, un doublon passe inaperçu de
//   TypeScript et le dernier chargé gagne en silence), ne répètent pas une clé commune avec la même traduction, et ne
//   la surchargent qu'en le déclarant sur la ligne de la valeur : `// propre : <raison>` (le propre gagne sur le
//   commun : une surcharge oubliée ferait diverger le site et l'app sans que personne l'ait voulu) ;
// - le dictionnaire commun n'a qu'une entrée par clé, tous fichiers i18n-en*.ts confondus ;
// - côté app (imports donnés) : chaque fichier src/i18n/en/*.ts est importé ET étalé dans EN par lib/i18n.ts. L'app
//   importe ses dictionnaires un par un : stats.ts, oublié, passait le contrôle des clés sans jamais s'afficher.
//   Le dictionnaire commun aussi (`...EN_SHARED`).
// - quand le script voit les deux projets (dépôt complet) : chaque clé du dictionnaire commun est citée dans le code
//   du site, de l'app ou du module commun (texte entre guillemets, hors tests et dictionnaires). Une clé citée nulle
//   part ne s'affiche jamais : elle est signalée, à retirer (ou à marquer `// serveur : <raison>` si elle ne sert
//   qu'à traduire un message reçu du serveur).

/** Une entrée de dictionnaire : `'texte français': …` en début de ligne (guillemets simples, doubles ou obliques). */
const ENTRY = /^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm
/** Un appel de t avec un texte littéral (le premier argument seulement). */
const CALL = /\bt\(\s*(['"`])((?:\\.|(?!\1).)*)\1/g
const unescape = (s: string) => s.replace(/\\(['"`\\])/g, '$1')

/** Une entrée avec sa traduction : la valeur peut passer à la ligne suivante (`'clé':\n    'valeur',`) ; `own` est la
 *  raison d'un `// propre : <raison>` écrit sur la ligne de la valeur. */
const ENTRY_VALUE = /^[ \t]*(['"`])((?:\\.|(?!\1).)*)\1[ \t]*:\s*(['"`])((?:\\.|(?!\3).)*)\3[ \t]*,?[ \t]*(?:\/\/[ \t]*propre[ \t]*:[ \t]*(\S[^\n]*))?/gm

/** Fichier du dictionnaire commun dans src/core/ (i18n-en*.ts, hors tests) : la même règle pour les scripts
 *  i18n-check.mjs et pour les tests qui relisent le dictionnaire, sinon un test verrait des clés « manquantes »
 *  que le contrôle trouve. */
export const isCoreDict = (name: string): boolean => /^i18n-en.*\.ts$/.test(name) && !name.endsWith('.test.ts')

/** Fichier de src/core/ dont les appels de t doivent avoir leur clé dans le dictionnaire commun : tous, sauf le
 *  dictionnaire et son test (i18n-en*.ts) et le contrôle (i18n-check*.ts, dont les tests fabriquent des appels). */
export const isCoreChecked = (name: string): boolean => /\.(tsx?|mjs)$/.test(name) && !/^i18n-(en|check)/.test(name)

/** Clés (textes français) d'un fichier de dictionnaire. */
export function dictKeys(source: string): Set<string> {
  const keys = new Set<string>()
  for (const m of source.matchAll(ENTRY)) keys.add(unescape(m[2]))
  return keys
}

/** Lecture des fichiers, donnée par l'appelant (node:fs) : le module n'accède pas au disque. */
export interface DirReader { list: (dir: string) => string[]; read: (path: string) => string }

/** Toutes les clés du dictionnaire anglais d'un projet, lues comme scripts/i18n-check.mjs : son dictionnaire propre
 *  (`dictDir`, src/i18n/en/) plus le commun (`coreDir`, src/core/i18n-en*.ts, voir isCoreDict). Pour les tests qui
 *  vérifient des textes passés par variable (t(label)), que le contrôle des appels littéraux ne voit pas. */
export function projectKeys(io: DirReader, dictDir: string, coreDir: string): Set<string> {
  const at = (dir: string, f: string) => (dir.endsWith('/') ? dir : dir + '/') + f
  const keys = new Set<string>()
  for (const p of [...io.list(dictDir).map(f => at(dictDir, f)), ...io.list(coreDir).filter(isCoreDict).map(f => at(coreDir, f))]) {
    for (const k of dictKeys(io.read(p))) keys.add(k)
  }
  return keys
}

export interface DictEntry { key: string; value: string; line: number; own: string | null }

/** Entrées d'un fichier de dictionnaire, avec leur traduction et leur ligne (1 = première). */
export function dictEntries(source: string): DictEntry[] {
  return [...source.matchAll(ENTRY_VALUE)].map(m => ({
    key: unescape(m[2]), value: unescape(m[4]), line: source.slice(0, m.index).split('\n').length, own: m[5]?.trim() || null,
  }))
}

/** Appels littéraux de t d'un fichier : la clé (échappements retirés) et `template` pour un t avec ${…}
 *  (la clé est alors le texte brut, cité tel quel dans l'erreur). */
export function tCalls(source: string): { key: string; template: boolean }[] {
  return [...source.matchAll(CALL)].map(m => (m[1] === '`' && m[2].includes('${') ? { key: m[2], template: true } : { key: unescape(m[2]), template: false }))
}

export interface SourceFile {
  file: string
  source: string
  /** Fichier du module commun (src/core/, voir isCoreChecked) : ses clés doivent être dans le dictionnaire commun. */
  core?: boolean
}
export interface CheckInput {
  /** Dictionnaire propre du projet (src/i18n/en/*.ts). */
  dicts: SourceFile[]
  /** Dictionnaire commun (src/core/i18n-en*.ts, voir isCoreDict). */
  shared?: SourceFile[]
  /** Fichiers dont on lit les appels de t. */
  files: SourceFile[]
  /** App seulement : source de lib/i18n.ts et noms des fichiers de src/i18n/en/ (« stats.ts »). */
  imports?: { indexSource: string; dictFiles: string[] }
  /** Code des DEUX projets et du module commun (hors tests et dictionnaires), quand le script les voit tous : active
   *  le contrôle des clés communes citées nulle part (unusedSharedKeys). Absent (image Docker d'un seul projet) :
   *  contrôle sauté, l'autre projet pourrait se servir de la clé. */
  everywhere?: string[]
}

const escapeRx = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

/** Dictionnaires de src/i18n/en/ que lib/i18n.ts n'importe pas ou n'étale pas dans EN. */
export function unloadedDicts(indexSource: string, dictFiles: string[]): string[] {
  return dictFiles.filter(f => {
    const base = f.replace(/\.ts$/, '')
    const imp = new RegExp(`^\\s*import\\s+(\\w+)\\s+from\\s+['"]\\.\\./i18n/en/${escapeRx(base)}(?:\\.ts)?['"]`, 'm').exec(indexSource)
    return !imp || !new RegExp(`\\.\\.\\.${imp[1]}\\b`).test(indexSource)
  })
}

/** lib/i18n.ts étale-t-il le dictionnaire commun dans EN ? Sans `...EN_SHARED`, les clés communes passeraient le
 *  contrôle (lues dans core/i18n-en*.ts) mais tous ces textes s'afficheraient en français dans l'app : le même piège
 *  que stats.ts, à l'échelle du dictionnaire commun (TypeScript ne signale pas un import inutilisé ici). */
export const spreadsShared = (indexSource: string): boolean =>
  // Commentaires retirés : `{ ...EN_SHARED, ...propres }`, cité dans un commentaire, ne vaut pas l'étalement. Ceux
  // d'une ligne d'abord : « src/i18n/en/*.ts » y ouvrirait un faux commentaire de bloc.
  /\.\.\.EN_SHARED\b/.test(indexSource.replace(/(^|\s)\/\/.*$/gm, '$1').replace(/\/\*[\s\S]*?\*\//g, ''))

/** Problèmes des dictionnaires : doublons (propres, ou communs), clés propres qui répètent la commune (même
 *  traduction) ou la surchargent sans le déclarer. */
export function dictProblems(dicts: SourceFile[], shared: SourceFile[] = []): string[] {
  const lines: string[] = []
  const common = new Map<string, { file: string; line: number; value: string }>()
  for (const d of shared) for (const e of dictEntries(d.source)) {
    const first = common.get(e.key)
    if (first) lines.push(`${d.file}:${e.line}: clé en double dans le dictionnaire commun (déjà dans ${first.file}:${first.line}) → ${e.key}`)
    else common.set(e.key, { file: d.file, line: e.line, value: e.value })
  }
  const own = new Map<string, { file: string; line: number }>()
  for (const d of dicts) for (const e of dictEntries(d.source)) {
    const first = own.get(e.key)
    if (first) lines.push(`${d.file}:${e.line}: clé en double (déjà dans ${first.file}:${first.line}) → ${e.key}`)
    else own.set(e.key, { file: d.file, line: e.line })
    const c = common.get(e.key)
    if (!c) continue
    if (c.value === e.value) lines.push(`${d.file}:${e.line}: même traduction que le dictionnaire commun, à retirer d'ici → ${e.key}`)
    else if (!e.own) lines.push(`${d.file}:${e.line}: surcharge du dictionnaire commun (« ${c.value} ») sans « // propre : <raison> » → ${e.key}`)
  }
  return lines
}

/** Formes possibles d'une clé dans le code : entre guillemets simples (apostrophe droite échappée ou non), doubles
 *  ou obliques. */
const quoted = (k: string): string[] => [`'${k}'`, `'${k.replace(/'/g, "\\'")}'`, `"${k}"`, `"${k.replace(/"/g, '\\"')}"`, '`' + k + '`']

/** Clés du dictionnaire commun citées dans aucun des `sources` (code du site, de l'app et du module commun) : jamais
 *  affichées, donc à retirer. Une entrée marquée `// serveur : <raison>` (texte qui n'arrive que du serveur, traduit
 *  par t(message)) est gardée. */
export function unusedSharedKeys(shared: SourceFile[], sources: string[]): string[] {
  const code = sources.join('\n')
  const lines: string[] = []
  for (const d of shared) {
    const rows = d.source.split('\n')
    for (const e of dictEntries(d.source)) {
      if (/\/\/[ \t]*serveur[ \t]*:/.test(rows[e.line - 1] ?? '')) continue
      if (!quoted(e.key).some(q => code.includes(q))) lines.push(`${d.file}:${e.line}: clé commune affichée nulle part (ni le site, ni l'app), à retirer → ${e.key}`)
    }
  }
  return lines
}

/** Lignes à afficher (une par problème, puis le bilan) et nombre de problèmes (code de retour 1 s'il y en a). */
export function report({ dicts, shared = [], files, imports, everywhere }: CheckInput): { lines: string[]; count: number } {
  const keys = new Set<string>(), common = new Set<string>()
  for (const d of dicts) for (const k of dictKeys(d.source)) keys.add(k)
  for (const d of shared) for (const k of dictKeys(d.source)) { keys.add(k); common.add(k) }
  const lines: string[] = []
  let missing = 0, coreMissing = 0
  for (const f of files) {
    for (const c of tCalls(f.source)) {
      if (c.template) { lines.push(`${f.file}: t() avec \${…} : utilisez {nom} et des valeurs → ${c.key.slice(0, 60)}`); missing++; continue }
      if (!keys.has(c.key)) { lines.push(`${f.file}: ${c.key}`); missing++; continue }
      if (f.core && !common.has(c.key)) { lines.push(`${f.file}: module commun, clé absente du dictionnaire commun (core/i18n-en*.ts) → ${c.key}`); coreMissing++ }
    }
  }
  const problems = dictProblems(dicts, shared)
  lines.push(...problems)
  const unloaded = imports ? unloadedDicts(imports.indexSource, imports.dictFiles) : []
  for (const f of unloaded) lines.push(`src/i18n/en/${f} : jamais chargé (lib/i18n.ts doit l'importer et l'étaler dans EN).`)
  const sharedOff = imports && shared.length && !spreadsShared(imports.indexSource) ? 1 : 0
  if (sharedOff) lines.push('lib/i18n.ts : le dictionnaire commun (EN_SHARED, core/i18n-en.ts) n\'est pas étalé dans EN.')
  const unused = everywhere ? unusedSharedKeys(shared, everywhere) : []
  lines.push(...unused)
  const other = coreMissing + problems.length + unloaded.length + sharedOff + unused.length
  lines.push(missing ? `${missing} texte(s) sans traduction.` : other ? 'Tous les textes ont leur clé.' : 'Toutes les traductions sont là.')
  if (coreMissing) lines.push(`${coreMissing} texte(s) du module commun absent(s) du dictionnaire commun.`)
  if (problems.length) lines.push(`${problems.length} problème(s) dans les dictionnaires (doublons, traductions répétées, surcharges non déclarées).`)
  if (unloaded.length) lines.push(`${unloaded.length} dictionnaire(s) jamais chargé(s).`)
  if (unused.length) lines.push(`${unused.length} clé(s) du dictionnaire commun affichée(s) nulle part.`)
  return { lines, count: missing + other }
}
