// Grilles du site (S01…S31) et de l'app (A01…A10) de docs/BONNES-PRATIQUES.md et leurs mesures, sans accès disque :
// shared/bonnes-pratiques.mjs lit les fichiers et appelle measureSite, measureApp et gridScore.

export const STATE_LABELS = { adopted: 'adopté', partial: 'partiel', absent: 'absent' }

const presence = (m) => (m >= 1 ? 'adopted' : 'absent')
const replacement = (m, a) => (m === 0 ? 'absent' : a === 0 ? 'adopted' : 'partial')
const majority = (m, a) => (m === 0 ? 'absent' : m >= a ? 'adopted' : 'partial')
const forbidden = (a) => (a === 0 ? 'adopted' : 'partial')
const both = (m1, m2) => (m1 >= 1 && m2 >= 1 ? 'adopted' : m1 >= 1 || m2 >= 1 ? 'partial' : 'absent')

export function countMatches(texts, source) {
  let total = 0
  for (const text of texts) total += text.match(new RegExp(source, 'gm'))?.length ?? 0
  return total
}

export function stripCssComments(css) {
  return css.replace(/\/\*[\s\S]*?\*\//g, '')
}

const SCROLLBAR_FALLBACK = /^@supports\s+not\s*\(\s*scrollbar-color\b/
const WEBKIT_SCROLLBAR = '::-webkit-scrollbar'

/**
 * Parcours des blocs d'un CSS sans commentaires ; en-tête d'un bloc = texte depuis le dernier `{`, `}` ou `;`.
 * Le contenu des chaînes entre guillemets est sauté.
 * `nested` : blocs ouverts à l'intérieur d'une règle de style (en-tête qui ne commence pas par `@`).
 * `webkitScrollbar` : occurrences de `::-webkit-scrollbar` hors des blocs `@supports not (scrollbar-color…`.
 */
export function walkCss(css) {
  const stack = []
  let start = 0
  let nested = 0
  let webkitScrollbar = 0
  for (let i = 0; i < css.length; i++) {
    const ch = css[i]
    if (ch === '"' || ch === "'") {
      for (i++; i < css.length && css[i] !== ch; i++) if (css[i] === '\\') i++
    } else if (ch === '{') {
      const header = css.slice(start, i).trim()
      if (stack.some((block) => block.style)) nested++
      stack.push({ style: !header.startsWith('@'), fallback: SCROLLBAR_FALLBACK.test(header) })
      start = i + 1
    } else if (ch === '}') {
      stack.pop()
      start = i + 1
    } else if (ch === ';') {
      start = i + 1
    } else if (css.startsWith(WEBKIT_SCROLLBAR, i)) {
      if (!stack.some((block) => block.fallback)) webkitScrollbar++
      i += WEBKIT_SCROLLBAR.length - 1
    }
  }
  return { nested, webkitScrollbar }
}

const RN_IMPORT =
  /import\s+(?:type\s+)?((?:[\w$]+\s*,\s*)?(?:\{[^}]*\}|\*\s*as\s+[\w$]+)|[\w$]+)\s*from\s*['"]react-native['"]/g

const escapeRegExp = (text) => text.replace(/[$]/g, '\\$&')

/**
 * Noms importés de react-native (docs/BONNES-PRATIQUES.md §5.2) : chaque nom entre accolades, `type X` et `X as Y`
 * comptés pour X ; pour un import par défaut ou en espace de noms (`RN`), chaque usage `RN.X` compte pour X.
 */
export function reactNativeImports(text) {
  const names = []
  for (const [, clause] of text.matchAll(RN_IMPORT)) {
    const braces = /\{([^}]*)\}/.exec(clause)
    const listed = braces?.[1].replace(/\/\/[^\n]*|\/\*[\s\S]*?\*\//g, '')
    for (const part of listed?.split(',') ?? []) {
      const name = part.trim().replace(/^type\s+/, '').split(/\s+as\s+/)[0].trim()
      if (name) names.push(name)
    }
    const locals = [/^([\w$]+)(?:\s*,|$)/.exec(clause)?.[1], /\*\s*as\s+([\w$]+)/.exec(clause)?.[1]]
    for (const local of locals.filter(Boolean)) {
      const usage = new RegExp(String.raw`(?<![\w$.])${escapeRegExp(local)}\s*\.\s*([\w$]+)`, 'g')
      for (const [, name] of text.matchAll(usage)) names.push(name)
    }
  }
  return names
}

/** Majeure et mineure d'une plage npm (`~58.0.26` → [58, 0]). */
export function versionOf(range) {
  const match = /(\d+)(?:\.(\d+))?/.exec(range ?? '')
  return match ? [Number(match[1]), Number(match[2] ?? 0)] : null
}

const atLeast = (version, [major, minor = 0]) =>
  version !== null && (version[0] > major || (version[0] === major && version[1] >= minor))

export const APP_STACK_MIN = { expo: [58], react: [19], 'react-native': [0, 88] }
export const APP_STACK_PARTIAL_EXPO = APP_STACK_MIN.expo[0] - 1

const m = (value) => ({ values: { M: value }, text: `M=${value}` })
const ma = (mValue, aValue) => ({ values: { M: mValue, A: aValue }, text: `M=${mValue} A=${aValue}` })
const a = (value) => ({ values: { A: value }, text: `A=${value}` })

function one(type, value) { return { state: type(value), ...m(value) } }
function two(type, mValue, aValue) { return { state: type(mValue, aValue), ...ma(mValue, aValue) } }
function pair(m1, m2) { return { state: both(m1, m2), values: { M1: m1, M2: m2 }, text: `M1=${m1} M2=${m2}` } }

/**
 * Points du site, mesures de docs/BONNES-PRATIQUES.md §4.2. `c(kind, motif)` compte le motif sur `css`, `ts` (tsx
 * compris), `tsx`, `css+ts` ou `html` ; `c('nested')` et `c('webkitScrollbar')` rendent les compteurs de `walkCss`.
 */
export const SITE_POINTS = [
  { id: 'S01', name: 'Dark mode natif', measure: (c) => one(presence, c('css', String.raw`(?<![-\w])color-scheme\s*:`)) },
  { id: 'S02', name: 'Mouvement réduit', measure: (c) => one(presence, c('css+ts', 'prefers-reduced-motion')) },
  { id: 'S03', name: ':focus-visible', measure: (c) => one(presence, c('css', ':focus-visible')) },
  { id: 'S04', name: 'Unités dvh / svh', measure: (c) =>
    two(majority, c('css+ts', String.raw`\b\d*\.?\d+[dsl]vh\b`), c('css+ts', String.raw`\b\d*\.?\d+vh\b`)) },
  { id: 'S05', name: 'aspect-ratio', measure: (c) => one(presence, c('css', String.raw`aspect-ratio\s*:`)) },
  { id: 'S06', name: 'Images différées', measure: (c) => one(presence, c('tsx', `loading=["']lazy["']`)) },
  { id: 'S07', name: 'Formulaires et autofill', measure: (c) => pair(c('tsx', 'autoComplete='), c('tsx', 'inputMode=')) },
  { id: 'S08', name: 'Passkeys', measure: (c) =>
    one(presence, c('ts', String.raw`navigator\.credentials|\bPublicKeyCredential\b`)) },
  { id: 'S09', name: 'Presse-papiers asynchrone', measure: (c) =>
    two(replacement, c('ts', String.raw`navigator\.clipboard`), c('ts', String.raw`\bexecCommand\(`)) },
  { id: 'S10', name: '<details> natif', measure: (c) => one(presence, c('tsx', String.raw`<details\b`)) },
  { id: 'S11', name: 'Scroll snap', measure: (c) => one(presence, c('css', String.raw`scroll-snap-(?:type|align|stop)\s*:`)) },
  { id: 'S12', name: 'accent-color', measure: (c) => one(presence, c('css', String.raw`accent-color\s*:`)) },
  { id: 'S13', name: 'Observers', measure: (c) =>
    one(presence, c('ts', String.raw`\b(?:Intersection|Resize|Mutation)Observer\b`)) },
  { id: 'S14', name: 'Syntaxe JS propre', measure: (c) => {
    const old = c('ts', String.raw`\bvar\s+[\w$]`) + c('ts', String.raw`\bXMLHttpRequest\b`) +
      c('ts', String.raw`\beval\(`)
    return { state: forbidden(old), ...a(old) }
  } },
  { id: 'S15', name: 'PWA', measure: (c) => pair(c('html', String.raw`<link[^>]+rel="manifest"`),
    c('html', String.raw`<meta[^>]+name="theme-color"`)) },
  { id: 'S16', name: '<dialog>', measure: (c) => two(replacement, c('tsx', String.raw`<dialog\b`), c('tsx', 'aria-modal=')) },
  { id: 'S17', name: 'Container queries', measure: (c) =>
    two(majority, c('css', String.raw`@container\b`), c('css', String.raw`@media[^{]*width`)) },
  { id: 'S18', name: ':has()', measure: (c) => two(replacement, c('css', String.raw`:has\(`),
    c('ts', String.raw`document\.(?:body|documentElement)\.style\.[a-zA-Z]+\s*=(?!=)`)) },
  { id: 'S19', name: 'Barre de défilement', measure: (c) =>
    two(replacement, c('css', String.raw`(?<![-\w])scrollbar-(?:width|color|gutter)\s*:`), c('webkitScrollbar')) },
  { id: 'S20', name: 'Dates', measure: (c) =>
    two(replacement, c('ts', String.raw`\bIntl\.`), c('ts', String.raw`getMonth\(\)\s*\+\s*1`)) },
  { id: 'S21', name: 'Propriétés logiques', measure: (c) => two(majority,
    c('css', String.raw`(?<![-\w])(?:(?:margin|padding|border|inset)-inline-(?:start|end)|inset-inline|border-(?:start|end)-(?:start|end)-radius)\b|text-align\s*:\s*(?:start|end)\b|float\s*:\s*inline-`),
    c('css', String.raw`(?<![-\w])(?:left|right|margin-left|margin-right|padding-left|padding-right|border-left|border-right)(?:-[a-z]+)?\s*:|text-align\s*:\s*(?:left|right)\b|float\s*:\s*(?:left|right)\b`)) },
  { id: 'S22', name: 'Nesting CSS', measure: (c) => one(presence, c('nested')) },
  { id: 'S23', name: '@layer', measure: (c) => one(presence, c('css', String.raw`@layer\b`)) },
  { id: 'S24', name: 'Popover API', measure: (c) => {
    const result = one(presence, c('tsx', String.raw`\bpopover(?:Target)?(?=[\s=>/])`))
    const homemade = c('tsx', `role=["']dialog["']`) - c('tsx', 'aria-modal=')
    const values = { ...result.values, homemadePanels: homemade }
    return { ...result, values, text: `${result.text} (panneaux maison : ${homemade})` }
  } },
  { id: 'S25', name: 'Anchor positioning', measure: (c) =>
    one(presence, c('css', String.raw`anchor-name\s*:|position-anchor\s*:|position-area\s*:|\banchor\(`)) },
  { id: 'S26', name: 'View Transitions', measure: (c) =>
    one(presence, c('ts', 'startViewTransition') + c('css', 'view-transition')) },
  { id: 'S27', name: '@starting-style', measure: (c) => one(presence, c('css', String.raw`@starting-style\b`)) },
  { id: 'S28', name: 'text-wrap', measure: (c) =>
    one(presence, c('css', String.raw`text-wrap(?:-style)?\s*:\s*(?:balance|pretty)`)) },
  { id: 'S29', name: 'fetchPriority', measure: (c) => one(presence, c('tsx', 'fetchPriority=')) },
  { id: 'S30', name: ':user-invalid', measure: (c) =>
    two(replacement, c('css', ':user-invalid'), c('css', String.raw`(?<!user-):invalid\b`)) },
  { id: 'S31', name: 'light-dark()', measure: (c) => one(presence, c('css', String.raw`light-dark\(`)) },
]

/** Points de l'app, mesures de docs/BONNES-PRATIQUES.md §5.2 ; contexte : compteur, noms importés de react-native,
 * dépendances, `strict` du tsconfig. */
export const APP_POINTS = [
  { id: 'A01', name: 'Stack à jour', measure: ({ deps }) => {
    const versions = Object.fromEntries(Object.keys(APP_STACK_MIN).map((name) => [name, versionOf(deps[name])]))
    const upToDate = Object.entries(APP_STACK_MIN).every(([name, min]) => atLeast(versions[name], min))
    const state = upToDate ? 'adopted' : versions.expo?.[0] === APP_STACK_PARTIAL_EXPO ? 'partial' : 'absent'
    const text = Object.keys(APP_STACK_MIN).map((name) => `${name} ${deps[name] ?? '?'}`).join(', ')
    const values = Object.fromEntries(Object.keys(APP_STACK_MIN).map((name) => [name, deps[name] ?? null]))
    return { state, values, text }
  } },
  { id: 'A02', name: 'Pressable', measure: ({ count, rnNames }) =>
    two(replacement, count(String.raw`<Pressable\b`), rnNames.filter((name) => name.startsWith('Touchable')).length) },
  { id: 'A03', name: 'expo-image', measure: ({ count, rnNames }) => two(replacement,
    count(String.raw`from\s*['"]expo-image['"]`), rnNames.filter((name) => name === 'Image').length) },
  { id: 'A04', name: 'Composants fonctions', measure: ({ count }) => {
    const old = count(String.raw`\bextends\s+(?:React\.)?(?:Pure)?Component\b`)
    return { state: forbidden(old), ...a(old) }
  } },
  { id: 'A05', name: 'TypeScript strict', measure: ({ strict }) =>
    ({ state: strict ? 'adopted' : 'absent', values: { strict }, text: `strict=${strict}` }) },
  { id: 'A06', name: 'Animations', measure: ({ rnNames, deps }) => {
    const old = rnNames.filter((name) => name === 'Animated').length
    const reanimated = 'react-native-reanimated' in deps
    const state = old === 0 ? 'adopted' : reanimated ? 'partial' : 'absent'
    return { state, values: { A: old, reanimated }, text: `A=${old}, reanimated : ${reanimated ? 'oui' : 'non'}` }
  } },
  { id: 'A07', name: 'Listes longues', measure: ({ count, rnNames }) => {
    const old = rnNames.filter((name) => ['FlatList', 'SectionList', 'VirtualizedList'].includes(name)).length
    const recycled = count(String.raw`from\s*['"](?:@shopify/flash-list|@legendapp/list)['"]`)
    const state = old >= 1 ? 'partial' : recycled >= 1 ? 'adopted' : 'absent'
    return { state, ...ma(recycled, old) }
  } },
  { id: 'A08', name: 'Pas de any', measure: ({ count }) => {
    const old = count(String.raw`:\s*any\b|\bas\s+any\b|<any>|\bany\[\]`)
    return { state: forbidden(old), ...a(old) }
  } },
  { id: 'A09', name: 'Pas de forwardRef', measure: ({ count }) => {
    const old = count(String.raw`\bforwardRef\b`)
    return { state: forbidden(old), ...a(old) }
  } },
  { id: 'A10', name: 'Scripts de WebView modernes', measure: ({ count }) => {
    const old = count(String.raw`\bvar\s+[\w$]`)
    return { state: old === 0 ? 'adopted' : old <= 9 ? 'partial' : 'absent', ...a(old) }
  } },
]

/** Score d'une grille : (adoptés + 0,5 × partiels) / nombre de points, en pourcentage arrondi à l'entier. */
export function gridScore(states) {
  const adopted = states.filter((state) => state === 'adopted').length
  const partial = states.filter((state) => state === 'partial').length
  const total = states.length
  const score = total ? Math.round(((adopted + 0.5 * partial) / total) * 100) : 0
  return { adopted, partial, absent: total - adopted - partial, total, score }
}

/** Corpus du site : `{ css, ts, tsx, html }`, listes de textes (CSS sans commentaires, ts avec les tsx). */
export function measureSite(corpus) {
  const walked = corpus.css.map(walkCss)
  const sum = (key) => walked.reduce((total, result) => total + result[key], 0)
  const c = (kind, source) => {
    if (kind === 'nested' || kind === 'webkitScrollbar') return sum(kind)
    if (kind === 'css+ts') return countMatches(corpus.css, source) + countMatches(corpus.ts, source)
    return countMatches(corpus[kind], source)
  }
  return SITE_POINTS.map(({ id, name, measure }) => ({ id, name, ...measure(c) }))
}

/** Corpus de l'app : `{ texts, deps, strict }`. */
export function measureApp(corpus) {
  const context = {
    count: (source) => countMatches(corpus.texts, source),
    rnNames: corpus.texts.flatMap(reactNativeImports),
    deps: corpus.deps,
    strict: corpus.strict,
  }
  return APP_POINTS.map(({ id, name, measure }) => ({ id, name, ...measure(context) }))
}
