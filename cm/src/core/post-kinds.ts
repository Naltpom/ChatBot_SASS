// FICHIER COPIÉ depuis shared/cm-core/post-kinds.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Référentiel des types de publication, lu par la fenêtre (i) du formulaire et par la page publique : description de
// chaque type, plateformes qui l'acceptent et leurs limites, mêmes chiffres que l'API (services/platforms/*.py,
// *_service.py, Settings.CM_MAX_UPLOAD_MB). Les phrases sont fabriquées depuis les chiffres par un modèle par clé de
// limite : un chiffre n'est écrit qu'une fois. Textes français = clés i18n.
import { canPost, type PostRight } from './networks.ts'
import { PLATFORMS, isPlatform, platformDef, type Platform, type PostKind } from './platforms.ts'

export { POST_KINDS_PAGE } from './post-kinds-page.ts'

/** Clés de limite, dans l'ordre d'affichage des phrases. */
export const LIMIT_KEYS = [
  'formats', 'duration_sec', 'short_max_sec', 'reel_max_sec', 'unverified_max_sec', 'max_bytes', 'image_max_bytes',
  'items', 'items_videos', 'chars', 'choices', 'choice_bytes', 'suites', 'pages',
] as const
export type LimitKey = (typeof LIMIT_KEYS)[number]

/** Nombre : maximum ; [min, max] : intervalle ([min, null] : minimum seul) ; liste : formats ; booléen : oui ou non. */
export type LimitValue = number | readonly [number, number | null] | readonly string[] | boolean
export type Limits = Partial<Record<LimitKey, LimitValue>>

export interface PostKindEntry { kind: PostKind; label: string; description: string }
/** `kind` et `platform` valent « * » sur la ligne globale (taille d'un fichier envoyé à cm, tous types confondus).
 *  `by_account` : clés dont la limite réelle dépend du compte (plafond du créateur, chaîne non vérifiée). */
export interface PostKindRuleEntry {
  kind: PostKind | '*'
  platform: Platform | '*'
  limits: Limits
  by_account?: readonly LimitKey[]
  notes?: readonly string[]
}

/** Le bloc entre les deux marqueurs est du JSON, une ligne par type, lu tel quel par le test de l'API. */
export const POST_KINDS: readonly PostKindEntry[] = [
  // POST_KINDS:debut
  {"kind": "video", "label": "Vidéo", "description": "Une vidéo et son texte, publiée sur chaque réseau dans son format : Reel, Short, vidéo ou épisode."},
  {"kind": "image", "label": "Image", "description": "Une photo seule, avec son texte."},
  {"kind": "text", "label": "Texte", "description": "Un texte sans image ni vidéo."},
  {"kind": "carousel", "label": "Carrousel", "description": "Plusieurs photos, et sur certains réseaux des vidéos, à faire défiler dans une seule publication."},
  {"kind": "story", "label": "Story", "description": "Une photo ou une vidéo verticale, visible une journée."},
  {"kind": "audio", "label": "Son", "description": "Un fichier son publié en épisode dans le flux de l’émission."},
  {"kind": "poll", "label": "Sondage", "description": "Une question et ses choix de réponse."},
  {"kind": "long_text", "label": "Texte long", "description": "Un texte long joint sous un court texte affiché."},
  {"kind": "thread", "label": "Fil de posts", "description": "Un premier post suivi de posts publiés en réponse, à lire d’affilée."},
  {"kind": "document", "label": "Document", "description": "Un PDF à feuilleter page par page dans la publication."},
  // POST_KINDS:fin
]

/** Une ligne par couple type × plateforme (plus la ligne globale), lue telle quelle par le test de l'API. */
export const POST_KIND_RULES: readonly PostKindRuleEntry[] = [
  // POST_KIND_RULES:debut
  {"kind": "*", "platform": "*", "limits": {"max_bytes": 1073741824}},
  {"kind": "video", "platform": "tiktok", "limits": {"formats": ["MP4", "MOV", "WebM"], "duration_sec": 600, "max_bytes": 1073741824}, "by_account": ["duration_sec"], "notes": ["TikTok peut fixer une durée plus courte pour un créateur."]},
  {"kind": "video", "platform": "youtube", "limits": {"formats": ["MP4", "MOV", "WebM"], "short_max_sec": 180, "duration_sec": 43200, "unverified_max_sec": 900, "max_bytes": 1073741824}, "by_account": ["unverified_max_sec"], "notes": ["Short : vidéo verticale ou carrée.", "Short ou vidéo au choix dans les options ; sans choix, le format suit la durée."]},
  {"kind": "video", "platform": "instagram", "limits": {"formats": ["MP4", "MOV"], "duration_sec": [3, 900], "max_bytes": 314572800}, "notes": ["Publiée en Reel."]},
  {"kind": "video", "platform": "threads", "limits": {"formats": ["MP4", "MOV"], "duration_sec": 300, "max_bytes": 1073741824}},
  {"kind": "video", "platform": "facebook", "limits": {"formats": ["MP4", "MOV"], "reel_max_sec": 90, "duration_sec": 14400, "max_bytes": 1073741824}, "notes": ["Reel ou vidéo classique au choix dans les options ; en automatique, le format suit la durée."]},
  {"kind": "video", "platform": "podcast", "limits": {"formats": ["MP4", "MOV", "WebM"], "duration_sec": [1, null]}, "notes": ["Chapote CM garde le son de la vidéo pour l’épisode."]},
  {"kind": "video", "platform": "linkedin", "limits": {"formats": ["MP4"], "duration_sec": [3, 1800], "max_bytes": [76800, 524288000]}},
  {"kind": "image", "platform": "instagram", "limits": {"formats": ["JPEG", "PNG", "WebP"], "image_max_bytes": 8388608}, "notes": ["PNG et WebP sont convertis en JPEG avant l’envoi.", "Compte connecté officiellement seulement, pas par la routine."]},
  {"kind": "image", "platform": "threads", "limits": {"formats": ["JPEG", "PNG"], "image_max_bytes": 8388608}},
  {"kind": "image", "platform": "facebook", "limits": {"formats": ["JPEG", "PNG"], "image_max_bytes": 10485760}},
  {"kind": "image", "platform": "linkedin", "limits": {"formats": ["JPEG", "PNG", "GIF"], "image_max_bytes": 10485760}},
  {"kind": "text", "platform": "threads", "limits": {"chars": 500}, "notes": ["Un emoji compte pour plusieurs caractères."]},
  {"kind": "text", "platform": "facebook", "limits": {"chars": 5000}, "notes": ["Un texte, un lien, ou les deux."]},
  {"kind": "text", "platform": "linkedin", "limits": {"chars": 3000}},
  {"kind": "carousel", "platform": "instagram", "limits": {"formats": ["JPEG", "PNG", "WebP", "MP4", "MOV"], "items": [2, 10], "items_videos": true, "image_max_bytes": 8388608}, "notes": ["Une vidéo du carrousel suit les règles d’une vidéo sur ce réseau.", "Compte connecté officiellement seulement, pas par la routine."]},
  {"kind": "carousel", "platform": "threads", "limits": {"formats": ["JPEG", "PNG", "MP4", "MOV"], "items": [2, 20], "items_videos": true, "image_max_bytes": 8388608}, "notes": ["Une vidéo du carrousel suit les règles d’une vidéo sur ce réseau."]},
  {"kind": "carousel", "platform": "facebook", "limits": {"formats": ["JPEG", "PNG"], "items": [2, 10], "items_videos": false, "image_max_bytes": 10485760}},
  {"kind": "carousel", "platform": "linkedin", "limits": {"formats": ["JPEG", "PNG", "GIF"], "items": [2, 20], "items_videos": false, "image_max_bytes": 10485760}},
  {"kind": "story", "platform": "instagram", "limits": {"formats": ["JPEG", "PNG", "WebP", "MP4", "MOV"], "duration_sec": [3, 60], "max_bytes": 104857600, "image_max_bytes": 8388608}, "notes": ["Une photo ou une vidéo.", "Compte connecté officiellement seulement, pas par la routine."]},
  {"kind": "story", "platform": "facebook", "limits": {"formats": ["JPEG", "PNG", "MP4", "MOV"], "duration_sec": [3, 60], "max_bytes": 1073741824, "image_max_bytes": 10485760}, "notes": ["Une photo ou une vidéo."]},
  {"kind": "audio", "platform": "podcast", "limits": {"formats": ["MP3", "M4A"], "duration_sec": [1, null]}},
  {"kind": "poll", "platform": "threads", "limits": {"chars": 500, "choices": [2, 4], "choice_bytes": 25}, "notes": ["La limite de caractères vaut pour la question ; un emoji compte pour plusieurs."]},
  {"kind": "long_text", "platform": "threads", "limits": {"chars": 10000}, "notes": ["Le texte affiché au-dessus suit la limite d’un texte Threads ; un emoji compte pour plusieurs caractères."]},
  {"kind": "thread", "platform": "threads", "limits": {"chars": 500, "suites": [1, 10]}, "notes": ["La limite de caractères vaut pour chaque post du fil ; un emoji compte pour plusieurs."]},
  {"kind": "document", "platform": "linkedin", "limits": {"formats": ["PDF"], "max_bytes": 104857600, "pages": 300}},
  // POST_KIND_RULES:fin
]

/** Unité d'une valeur, mise en forme par `formatRule`. null : clé oui / non, sans valeur affichée. */
export type RuleUnit = 'sec' | 'bytes' | 'count' | 'chars' | 'list'
export const LIMIT_UNITS: Readonly<Record<LimitKey, RuleUnit | null>> = {
  formats: 'list', duration_sec: 'sec', short_max_sec: 'sec', reel_max_sec: 'sec', unverified_max_sec: 'sec',
  max_bytes: 'bytes', image_max_bytes: 'bytes', items: 'count', items_videos: null, chars: 'chars',
  choices: 'count', choice_bytes: 'count', suites: 'count', pages: 'count',
}

/** Forme d'une valeur : `max` (nombre), `range` ([min, max]), `min` ([min, null]), `list`, `yes` / `no` (booléen). */
export type LimitShape = 'max' | 'range' | 'min' | 'list' | 'yes' | 'no'

/** Modèle de phrase de chaque clé, par forme de valeur ; variables {min}, {max}, {list}. */
export const RULE_TEXTS: Readonly<Record<LimitKey, Partial<Record<LimitShape, string>>>> = {
  formats: { list: 'Formats : {list}' },
  duration_sec: { max: 'Durée : {max} au plus', range: 'Durée : de {min} à {max}', min: 'Durée : {min} au moins' },
  short_max_sec: { max: 'Short : {max} au plus' },
  reel_max_sec: { max: 'Reel : {max} au plus' },
  unverified_max_sec: { max: 'Chaîne non vérifiée : {max} au plus' },
  max_bytes: { max: 'Fichier de {max} au plus', range: 'Fichier de {min} à {max}' },
  image_max_bytes: { max: 'Image de {max} au plus' },
  items: { range: 'De {min} à {max} éléments' },
  items_videos: { yes: 'Photos et vidéos mélangées', no: 'Photos seulement, pas de vidéo' },
  chars: { max: '{max} caractères au plus' },
  choices: { range: 'De {min} à {max} choix' },
  choice_bytes: { max: 'Choix de {max} octets au plus (é et à comptent 2, un emoji 4 ou plus)' },
  suites: { range: 'De {min} à {max} posts après le premier' },
  pages: { max: '{max} pages au plus' },
}

/** Phrases qui réunissent plusieurs clés (variables nommées) ; la première dont toutes les clés sont présentes passe
 *  avant les modèles de ces clés. */
export const RULE_COMBINED: readonly { keys: readonly LimitKey[]; vars: readonly string[]; text: string }[] = [
  {
    keys: ['short_max_sec', 'duration_sec', 'unverified_max_sec'], vars: ['short', 'long', 'unverified'],
    text: 'Short jusqu’à {short} ; au-delà, vidéo jusqu’à {long} ({unverified} si la chaîne n’est pas vérifiée)',
  },
  { keys: ['short_max_sec', 'duration_sec'], vars: ['short', 'long'], text: 'Short jusqu’à {short} ; au-delà, vidéo jusqu’à {long}' },
  { keys: ['reel_max_sec', 'duration_sec'], vars: ['reel', 'long'], text: 'Reel jusqu’à {reel} ; au-delà, vidéo classique jusqu’à {long}' },
]

/** Mention d'une limite qui dépend du compte. */
export const BY_ACCOUNT = 'selon le compte'

export type RuleValue = { value: number; unit: Exclude<RuleUnit, 'list'> } | { value: readonly string[]; unit: 'list' }
/** Une phrase : `text` (clé i18n) et ses variables. `key` : 'note' pour une note libre. */
export interface KindRule { key: LimitKey | 'note'; text: string; values: Readonly<Record<string, RuleValue>>; byAccount: boolean }

const isList = (v: LimitValue): v is readonly string[] => Array.isArray(v) && v.every(x => typeof x === 'string')
const isRange = (v: LimitValue): v is readonly [number, number | null] => Array.isArray(v) && typeof v[0] === 'number'

export function limitShape(value: LimitValue): LimitShape {
  if (typeof value === 'boolean') return value ? 'yes' : 'no'
  if (typeof value === 'number') return 'max'
  if (isRange(value)) return value[1] === null ? 'min' : 'range'
  return 'list'
}

type NumberUnit = Exclude<RuleUnit, 'list'>

function single(key: LimitKey, value: LimitValue): Record<string, RuleValue> {
  if (typeof value === 'boolean') return {}
  if (isList(value)) return { list: { value, unit: 'list' } }
  const unit = LIMIT_UNITS[key] as NumberUnit
  if (typeof value === 'number') return { max: { value, unit } }
  const [min, max] = value as readonly [number, number | null]
  return max === null ? { min: { value: min, unit } } : { min: { value: min, unit }, max: { value: max, unit } }
}

/** Valeur d'une clé dans une phrase combinée : son maximum. */
function upper(key: LimitKey, value: LimitValue): RuleValue {
  const n = typeof value === 'number' ? value : isRange(value) ? value[1] ?? value[0] : 0
  return { value: n, unit: LIMIT_UNITS[key] as NumberUnit }
}

function phrases(entry: PostKindRuleEntry): KindRule[] {
  const { limits } = entry
  const byAccount = new Set(entry.by_account ?? [])
  const done = new Set<LimitKey>()
  const out: KindRule[] = []
  for (const key of LIMIT_KEYS) {
    const value = limits[key]
    if (value === undefined || done.has(key)) continue
    const combo = RULE_COMBINED.find(c => c.keys.includes(key) && c.keys.every(k => limits[k] !== undefined))
    if (combo) {
      const values = Object.fromEntries(combo.keys.map((k, i) => [combo.vars[i], upper(k, limits[k] as LimitValue)]))
      combo.keys.forEach(k => done.add(k))
      out.push({ key, text: combo.text, values, byAccount: combo.keys.some(k => byAccount.has(k)) })
      continue
    }
    done.add(key)
    const text = RULE_TEXTS[key][limitShape(value)]
    if (text) out.push({ key, text, values: single(key, value), byAccount: byAccount.has(key) })
  }
  for (const note of entry.notes ?? []) out.push({ key: 'note', text: note, values: {}, byAccount: false })
  return out
}

const KINDS_BY_ID = new Map<string, PostKindEntry>(POST_KINDS.map(e => [e.kind, e]))
const RULE_BY_PAIR = new Map<string, PostKindRuleEntry>(POST_KIND_RULES.map(r => [`${r.kind}|${r.platform}`, r]))

/** Ordre des types du référentiel. */
export const POST_KIND_ORDER: readonly PostKind[] = POST_KINDS.map(e => e.kind)

/** Libellé français d'un type (clé i18n) ; un type inconnu du référentiel garde son identifiant. */
export function kindLabel(kind: string): string {
  return KINDS_BY_ID.get(kind)?.label ?? kind
}

/** Description française d'un type (clé i18n) ; '' pour un type inconnu. */
export function kindDescription(kind: string): string {
  return KINDS_BY_ID.get(kind)?.description ?? ''
}

/** Phrases des règles d'un type sur une plateforme ; [] pour un couple absent du référentiel. */
export function kindRules(kind: string, platform: string): KindRule[] {
  const entry = kind === '*' || platform === '*' ? undefined : RULE_BY_PAIR.get(`${kind}|${platform}`)
  return entry ? phrases(entry) : []
}

/** Phrases de la ligne globale : taille d'un fichier envoyé à cm, tous types et réseaux confondus. `maxBytes` : plafond
 *  du serveur (GET /config → max_upload_bytes), qui remplace celui du référentiel ; les tailles par réseau n'en
 *  dépendent pas. */
export function uploadRules(maxBytes?: number | null): KindRule[] {
  const entry = RULE_BY_PAIR.get('*|*')
  if (!entry) return []
  return phrases(entry).map(r => (maxBytes && r.key === 'max_bytes'
    ? { ...r, values: { max: { value: maxBytes, unit: 'bytes' } } }
    : r))
}

export interface KindPlatform { platform: string; label: string; rules: KindRule[] }

/** Plateformes d'un type : celles de `postKinds` (GET /config → post_kinds), sinon toutes celles du référentiel.
 *  Ordre du registre ; une plateforme inconnue de ce front vient après, par son identifiant, sans règle. */
export function kindPlatforms(kind: string, postKinds?: Partial<Record<string, readonly string[]>> | null): KindPlatform[] {
  const ids = postKinds
    ? [...new Set(postKinds[kind] ?? [])]
    : POST_KIND_RULES.filter(r => r.kind === kind).map(r => r.platform as string)
  const rank = (p: string) => (isPlatform(p) ? PLATFORMS.findIndex(d => d.id === p) : PLATFORMS.length)
  return ids
    .map((p, i) => ({ p, i }))
    .sort((a, b) => rank(a.p) - rank(b.p) || a.i - b.i)
    .map(({ p }) => isPlatform(p)
      ? { platform: p, label: platformDef(p).label, rules: kindRules(kind, p) }
      : { platform: p, label: p, rules: [] })
}

/** Un type prend-il un fichier (au moins une plateforme du référentiel en fixe les formats) ? */
export const kindTakesFile = (kind: string): boolean => kindPlatforms(kind).some(p => p.rules.some(r => r.key === 'formats'))

/** Espace insécable entre le nombre et l'unité : « 12 h » ne se coupe pas en fin de ligne. */
export const DURATION_TEXTS = { s: '{n}\u00a0s', min: '{n}\u00a0min', h: '{n}\u00a0h' } as const

/** Durée lisible : heures ou minutes entières quand elles tombent juste, sinon secondes. */
export function readableDuration(sec: number): { text: string; n: number } {
  if (sec >= 3600 && sec % 3600 === 0) return { text: DURATION_TEXTS.h, n: sec / 3600 }
  if (sec >= 60 && sec % 60 === 0) return { text: DURATION_TEXTS.min, n: sec / 60 }
  return { text: DURATION_TEXTS.s, n: sec }
}

export const SIZE_TEXTS = { gb: '{n}\u00a0Go', mb: '{n}\u00a0Mo', kb: '{n}\u00a0Ko', b: '{n}\u00a0o' } as const

/** Taille lisible en unités binaires, comme l'API : la plus grande unité atteinte, une décimale au plus. Les limites
 *  du référentiel tombent juste (1 Go, 300 Mo, 75 Ko) : une unité qui arrondirait (« 0,3 Go », « 0 Mo ») les fausserait. */
export function readableSize(bytes: number): { text: string; n: number } {
  for (const [text, unit] of [[SIZE_TEXTS.gb, 1024 ** 3], [SIZE_TEXTS.mb, 1024 ** 2], [SIZE_TEXTS.kb, 1024]] as const) {
    if (bytes >= unit) return { text, n: Math.round((bytes / unit) * 10) / 10 }
  }
  return { text: SIZE_TEXTS.b, n: bytes }
}

/** Traduction et écriture des nombres du projet qui affiche : textes français = clés. */
export interface RuleFormat {
  t: (text: string, values?: Record<string, string | number>) => string
  num: (n: number) => string
}

export function formatDuration(sec: number, f: RuleFormat): string {
  const d = readableDuration(sec)
  return f.t(d.text, { n: f.num(d.n) })
}

export function formatBytes(bytes: number, f: RuleFormat): string {
  const s = readableSize(bytes)
  return f.t(s.text, { n: f.num(s.n) })
}

export function formatRuleValue(v: RuleValue, f: RuleFormat): string {
  if (v.unit === 'list') return v.value.join(', ')
  if (v.unit === 'sec') return formatDuration(v.value, f)
  if (v.unit === 'bytes') return formatBytes(v.value, f)
  return f.num(v.value)
}

/** Phrase finale d'une règle, la même sur la page publique, le site et l'app. La mention `BY_ACCOUNT` reste à part :
 *  chaque écran la met en retrait à sa façon. */
export function formatRule(rule: KindRule, f: RuleFormat): string {
  return f.t(rule.text, Object.fromEntries(Object.entries(rule.values).map(([k, v]) => [k, formatRuleValue(v, f)])))
}

/** Motif d'un type que la personne ne peut pas choisir : un compte à connecter (un réseau, ou plusieurs dont le
 *  dernier après « ou »), Instagram géré par la routine (Reel seulement), ou aucun réseau ouvert. */
export const KIND_OFF_TEXTS = {
  one: 'Connectez un compte {platform}',
  several: 'Connectez un compte {platforms} ou {last}',
  routine: 'Reel seulement : compte géré par la routine',
  closed: 'Aucune plateforme ne propose ce type pour l’instant.',
} as const

/** Motif à traduire : `text` (clé i18n) et ses variables, noms de réseaux jamais traduits. */
export interface KindReason { text: string; values: Readonly<Record<string, string>> }
export interface KindAvailability { available: boolean; reason: KindReason | null }
export interface KindAccount extends PostRight { platform: string; mode?: string | null; can_publish: boolean; role?: string | null }

/** Le type peut-il être choisi avec ces comptes ? Seuls comptent ceux où la personne peut publier. Réseaux du type :
 *  `postKinds` (GET /config → post_kinds), sinon les natures du registre. La vidéo, type par défaut, reste toujours
 *  disponible. */
export function kindAvailability(kind: PostKind, accounts: readonly KindAccount[],
  postKinds: Partial<Record<string, readonly string[]>> | null | undefined): KindAvailability {
  if (kind === 'video') return { available: true, reason: null }
  const platforms = postKinds?.[kind] ?? PLATFORMS.filter(d => d.kinds.includes(kind)).map(d => d.id as string)
  const mine = accounts.filter(a => a.can_publish && a.role !== 'viewer' && canPost(a) && platforms.includes(a.platform))
  if (mine.some(a => !(a.platform === 'instagram' && a.mode === 'routine'))) return { available: true, reason: null }
  if (mine.length) return { available: false, reason: { text: KIND_OFF_TEXTS.routine, values: {} } }
  const labels = kindPlatforms(kind, { [kind]: platforms }).map(p => p.label)
  const last = labels.at(-1)
  if (last === undefined) return { available: false, reason: { text: KIND_OFF_TEXTS.closed, values: {} } }
  if (labels.length === 1) return { available: false, reason: { text: KIND_OFF_TEXTS.one, values: { platform: last } } }
  return { available: false, reason: { text: KIND_OFF_TEXTS.several, values: { platforms: labels.slice(0, -1).join(', '), last } } }
}

/** Types indisponibles masqués dans la grille (GET /api/cm/profile/apps → hide_unavailable_kinds) ; valeur illisible :
 *  visibles. */
export const hideUnavailableKinds = (raw: unknown): boolean =>
  !!raw && typeof raw === 'object' && (raw as Record<string, unknown>).hide_unavailable_kinds === true

/** Glyphe plein de chaque type pour la grille du choix du type : un tracé SVG (viewBox 0 0 24 24), à remplir avec la
 *  règle evenodd (les formes imbriquées se creusent : cadre de l'image, bord de la story, coin du document). */
export const KIND_GLYPHS = {
  video: 'M7 4.2v15.6a.8.8 0 0 0 1.2.7l12.4-7.8a.8.8 0 0 0 0-1.4L8.2 3.5A.8.8 0 0 0 7 4.2z',
  image: 'M3 3h18v18H3zM5.5 5.5v13h13v-13zM7.5 7.5h9v9h-9z',
  text: 'M3 3h18v5.5h-3V6.5h-4.2V18H16v3H8v-3h2.2V6.5H6v2H3z',
  carousel: 'M3 3h13v3.5H6.5V16H3zM8.5 8.5H21V21H8.5zM11 11v7.5h7.5V11z',
  story: 'M12 2.5a9.5 9.5 0 1 1 0 19 9.5 9.5 0 0 1 0-19zM12 4.7a7.3 7.3 0 1 0 0 14.6 7.3 7.3 0 0 0 0-14.6zM12 6.2V12h5.8A5.8 5.8 0 0 0 12 6.2z',
  audio: 'M11.5 2.5H14c.2 2.3 1.5 3.6 3.4 4.7 1.7 1 2.6 2.4 2.6 4.3 0 1.1-.3 2.2-.9 3.1-.2-2.1-1.4-3.4-3.2-4.3-.7-.3-1.3-.7-1.9-1.2v8.4c0 2.2-2.2 4-4.8 4S4.5 19.9 4.5 18s2.2-3.7 4.8-3.7c.8 0 1.6.2 2.2.5z',
  poll: 'M3.5 4h17v3.6h-17zM3.5 10.2h17v3.6h-17zM3.5 16.4h17V20h-17z',
  long_text: 'M10.2 3H20v2.6h-1.8V21h-2.6V5.6h-2.1V21h-2.6v-8.2h-.7a4.9 4.9 0 0 1 0-9.8z',
  thread: 'M5 6.2h14v2.1H5zM5 10.95h14v2.1H5zM5 15.7h14v2.1H5z',
  document: 'M5 2h9.5L20 7.5V21a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V3a1 1 0 0 1 1-1zM13.5 3.5V8.5h5z',
} as const satisfies Record<PostKind, string>

/** Tous les textes (clés françaises) de ce module : chaque projet vérifie qu'ils ont leur anglais. */
export const POST_KINDS_TEXTS: readonly string[] = [...new Set([
  ...POST_KINDS.flatMap(e => [e.label, e.description]),
  ...POST_KIND_RULES.flatMap(r => r.notes ?? []),
  ...Object.values(RULE_TEXTS).flatMap(t => Object.values(t)),
  ...RULE_COMBINED.map(c => c.text),
  BY_ACCOUNT,
  ...Object.values(DURATION_TEXTS),
  ...Object.values(SIZE_TEXTS),
  ...Object.values(KIND_OFF_TEXTS),
])]
