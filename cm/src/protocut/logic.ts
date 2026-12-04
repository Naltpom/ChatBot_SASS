// Proto Cut : règles d'affichage sans React (testées : logic.test.ts).

export const STEPS = [
  ['source', 'Vidéo'], ['download', 'Téléchargement'], ['transcribe', 'Transcription'], ['analyze', 'Meilleurs moments'], ['render', 'Rendu'],
] as const

export const STYLE_LABEL = { karaoke: 'Karaoké', pop: 'Pop', sobre: 'Sobre' } as const
export const LAYOUT_LABEL = { auto: 'Suit le visage', center: 'Centre', left: 'Gauche', right: 'Droite', blur: 'Fond flou', fixed: 'Cadre fixe', track: 'Suit une cible', compose: 'Calques' } as const
export const DURATIONS: [string, number, number][] = [['15–30 s', 15, 30], ['20–60 s', 20, 60], ['30–90 s', 30, 90]]

/** 75 → « 1:15 », 3725 → « 1:02:05 ». */
export function fmtTime(sec: number | null | undefined, tenths = false): string {
  if (sec == null || !isFinite(sec)) return '–'
  const s = Math.max(0, sec)
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60)
  const rest = s % 60
  const ss = tenths ? rest.toFixed(1).padStart(4, '0') : String(Math.floor(rest)).padStart(2, '0')
  return h ? `${h}:${String(m).padStart(2, '0')}:${ss}` : `${m}:${ss}`
}

/** 1234567 → « 1,2 M », 15300 → « 15 k ». */
export function fmtCount(n: number | null | undefined): string {
  if (n == null) return '–'
  if (n >= 1e9) return `${(n / 1e9).toFixed(1).replace('.', ',').replace(',0', '')} Md`
  if (n >= 1e6) return `${(n / 1e6).toFixed(1).replace('.', ',').replace(',0', '')} M`
  if (n >= 1e4) return `${Math.round(n / 1e3)} k`
  if (n >= 1e3) return `${(n / 1e3).toFixed(1).replace('.', ',').replace(',0', '')} k`
  return String(n)
}

export function fmtSize(bytes: number | null | undefined): string {
  if (!bytes) return ''
  return bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1).replace('.', ',')} Go` : `${Math.max(1, Math.round(bytes / 1e6))} Mo`
}

/** Licence lisible : « Creative Commons BY » pour une URL creativecommons.org, sinon le texte donné. */
export function licenseLabel(lic: string | null | undefined): string | null {
  if (!lic) return null
  const m = lic.match(/creativecommons\.org\/licenses\/([a-z-]+)/i)
  if (m) return `Creative Commons ${m[1].toUpperCase()}`
  if (/creative commons/i.test(lic)) return 'Creative Commons'
  return lic
}
export const isFreeLicense = (lic: string | null | undefined) => !!lic && /creative ?commons|domaine public|public domain|cc0/i.test(lic)

/** Courbe d'audience en chemin SVG (aire), dans une boîte w×h ; heatmap = [[début, fin, valeur 0-1], …]. */
export function heatmapPath(heatmap: [number, number, number][], duration: number, w: number, h: number): string {
  if (!heatmap.length || !duration) return ''
  const x = (t: number) => +(t / duration * w).toFixed(1)
  const y = (v: number) => +(h - v * (h - 2)).toFixed(1)
  const pts = heatmap.map(([s, e, v]) => `L${x((s + e) / 2)},${y(v)}`)
  return `M0,${h} L0,${y(heatmap[0][2])} ${pts.join(' ')} L${w},${y(heatmap[heatmap.length - 1][2])} L${w},${h} Z`
}

/** Score d'un clip en ton de pastille. */
export function scoreTone(score: number | null | undefined): 'ok' | 'warn' | 'muted' {
  if (score == null) return 'muted'
  return score >= 75 ? 'ok' : score >= 50 ? 'warn' : 'muted'
}

/** Préréglage de durée qui correspond à min/max, sinon -1. */
export const durationIndex = (min: number, max: number) => DURATIONS.findIndex(([, a, b]) => a === min && b === max)

/** Un projet travaille encore (rafraîchir la page). */
export const busy = (status: string) => status === 'queued' || status === 'running'

/** Lien YouTube ou autre adresse de vidéo collée dans le champ de recherche. */
export const looksLikeUrl = (s: string) => /^https?:\/\/\S+\.\S+/i.test(s.trim())
/** Texte du lien vers la vidéo d'origine : « Voir sur YouTube » pour un lien YouTube, sinon « Voir l'originale ». */
export const originLabel = (url?: string | null) => /^https?:\/\/([\w-]+\.)*(youtube\.com|youtu\.be)\//i.test(url || '') ? 'Voir sur YouTube' : "Voir l'originale"

/** Texte prêt à coller pour publier : légende + hashtags. */
export const postText = (caption: string, hashtags: string[]) => [caption.trim(), hashtags.join(' ')].filter(Boolean).join('\n\n')

/** Nombre de clips « Auto » (même règle que api/src/protocut/analyze.py `auto_count`) : 2 min → 3, 10 min → 6,
 *  30 min → 11, 1 h et plus → 15, sans dépasser ce que la vidéo peut contenir. */
export function autoClips(duration: number | null | undefined, minSec: number): number {
  const d = duration || 0
  const n = Math.round(2 * Math.sqrt(Math.max(d, 1) / 60))
  const fit = Math.floor(d / Math.max(minSec * 1.5, 1)) || 1
  return Math.max(1, Math.min(n, fit, 15))
}

/** Thèmes de l'onglet « Nouveau » : un clic = les vidéos les plus vues du moment sur ce thème (recherche YouTube
 *  triée par vues), sauf « Tendances » (classement des vidéos populaires de YouTube, par pays). La recherche depuis le
 *  serveur ne suit pas le pays : la langue passe par les mots de la requête (`fr` / `world`). */
export type Lang = 'fr' | 'world'
export const THEMES: { id: string; label: string; fr?: string; world?: string }[] = [
  { id: 'trend', label: '🔥 Tendances' },
  { id: 'podcast', label: '🎙️ Podcasts', fr: 'podcast français', world: 'podcast' },
  { id: 'interview', label: '🎤 Interviews', fr: 'interview français', world: 'interview' },
  { id: 'business', label: '💼 Business', fr: 'entrepreneur business français', world: 'entrepreneur business' },
  { id: 'ia', label: '🤖 IA et tech', fr: 'intelligence artificielle', world: 'artificial intelligence' },
  { id: 'argent', label: '💸 Argent', fr: 'argent investissement', world: 'money investing' },
  { id: 'motivation', label: '⚡ Motivation', fr: 'motivation développement personnel', world: 'motivation self improvement' },
  { id: 'humour', label: '😂 Humour', fr: 'humour français stand up', world: 'stand up comedy' },
  { id: 'science', label: '🔬 Science', fr: 'science vulgarisation', world: 'science explained' },
  { id: 'histoire', label: '🏛️ Histoire', fr: 'histoire documentaire', world: 'history documentary' },
  { id: 'debat', label: '🗣️ Débats', fr: 'débat français', world: 'debate' },
  { id: 'sport', label: '⚽ Sport', fr: 'sport français', world: 'sports' },
  { id: 'gaming', label: '🎮 Gaming', fr: 'gaming français', world: 'gaming' },
  { id: 'cuisine', label: '🍳 Cuisine', fr: 'recette cuisine', world: 'cooking recipe' },
  { id: 'sante', label: '🧠 Santé', fr: 'santé nutrition', world: 'health nutrition' },
  { id: 'voyage', label: '✈️ Voyage', fr: 'voyage vlog français', world: 'travel vlog' },
]
export const themeQuery = (id: string, lang: Lang) => { const t = THEMES.find(x => x.id === id); return t ? (t[lang] || null) : null }

/** « il y a 3 h », « il y a 2 j » (date ISO), vide sans date. */
export function ago(iso: string | null | undefined, now = Date.now()): string {
  if (!iso) return ''
  const h = Math.max(0, (now - new Date(iso).getTime()) / 3.6e6)
  return h < 1 ? 'il y a moins d’1 h' : h < 48 ? `il y a ${Math.round(h)} h` : `il y a ${Math.round(h / 24)} j`
}

/** Prix en dollars lisible : « 0,24 $ », « 0,003 $ », « < 0,001 $ ». */
export function fmtUsd(v: number | null | undefined): string {
  if (v == null) return '–'
  if (v === 0) return '0 $'
  if (v < 0.001) return '< 0,001 $'
  const digits = v >= 1 ? 2 : v >= 0.01 ? 3 : 4
  return `${v.toFixed(digits).replace(/0+$/, '').replace(/\.$/, '').replace('.', ',')} $`
}

export const MODEL_LABEL: Record<string, string> = { 'claude-opus-5-5': 'Opus 5.5', 'claude-sonnet-5-5': 'Sonnet 5.5', 'claude-haiku-5-5': 'Haiku 5.5' }
/** Prix publics ($ par million de jetons, entrée / sortie), même table que api/src/protocut/costs.py. */
export const MODEL_PRICE: Record<string, [number, number]> = { 'claude-opus-5-5': [4, 20], 'claude-sonnet-5-5': [2, 10], 'claude-haiku-5-5': [0.1, 0.5] }
export const modelOption = (m: string) => `${MODEL_LABEL[m] || m}${MODEL_PRICE[m] ? ` · ${MODEL_PRICE[m][0]} $ / ${MODEL_PRICE[m][1]} $ par M de jetons` : ''}`

/** Zones recouvertes par l'interface de chaque appli sur une vidéo 9:16 (parts de la largeur / hauteur ; approximations :
 *  en-tête, boutons à droite, légende et pseudo en bas). Les applis les changent de temps en temps. */
export type Platform9x16 = 'tiktok' | 'reels' | 'shorts'
export const SAFE_ZONES: Record<Platform9x16, { label: string; zones: { x: number; y: number; w: number; h: number }[] }> = {
  tiktok: { label: 'TikTok', zones: [{ x: 0, y: 0, w: 1, h: 0.09 }, { x: 0.86, y: 0.36, w: 0.14, h: 0.5 }, { x: 0, y: 0.8, w: 1, h: 0.2 }] },
  reels: { label: 'Reels', zones: [{ x: 0, y: 0, w: 1, h: 0.08 }, { x: 0.86, y: 0.48, w: 0.14, h: 0.4 }, { x: 0, y: 0.82, w: 1, h: 0.18 }] },
  shorts: { label: 'Shorts', zones: [{ x: 0, y: 0, w: 1, h: 0.08 }, { x: 0.87, y: 0.42, w: 0.13, h: 0.45 }, { x: 0, y: 0.83, w: 1, h: 0.17 }] },
}

/** La zone des sous-titres (bas à `bottom`, ~12 % de haut, marges `side`) touche-t-elle une zone de l'appli ? */
export function captionHits(bottom: number, side: number, p: Platform9x16): boolean {
  const cap = { x: side, y: bottom - 0.12, w: 1 - 2 * side, h: 0.12 }
  return SAFE_ZONES[p].zones.some(z => cap.x < z.x + z.w && cap.x + cap.w > z.x && cap.y < z.y + z.h && cap.y + cap.h > z.y)
}

export type Word = [string, number, number]
/** Instant calé sur un mot : le début du mot le plus proche (début d'un moment) ou sa fin (fin d'un moment). */
export function snapTime(t: number, words: Word[], edge: 'start' | 'end', within = 1.5): number {
  let best = t, dist = within
  for (const [, s, e] of words) {
    const v = edge === 'start' ? s : e
    const d = Math.abs(v - t)
    if (d < dist) { dist = d; best = v }
  }
  return Math.round(best * 100) / 100
}

/** Mots affichés à l'instant `t` dans l'aperçu : le groupe de `n` mots qui contient le mot prononcé. */
export function captionAt(words: Word[], t: number, n = 3): { text: string[]; active: number } | null {
  const i = words.findIndex(([, s, e]) => t >= s - 0.05 && t < e + 0.15)
  if (i < 0) return null
  const g = Math.floor(i / n) * n
  return { text: words.slice(g, g + n).map(w => w[0]), active: i - g }
}

/** Largeur d'un cadre 9:16 dans une image de rapport `ratio` (largeur / hauteur), en part de la largeur. */
export const cropFrac = (ratio: number) => Math.min(1, (9 / 16) / ratio)

// --------------------------------------------------------------------------- programmation d'une série de clips

/** Jour local « AAAA-MM-JJ ». */
export const dayKey = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const atMinutes = (day: Date, m: number) => { const d = new Date(day); d.setHours(0, 0, 0, 0); d.setMinutes(m); return d }

/** Heures d'une journée (minutes depuis minuit) : `perDay` créneaux répartis dans [from, to], chacun au milieu de sa
 *  part, arrondi à 5 min et décalé de 7 min s'il tombe pile sur l'heure (heures pile : tout le monde publie). */
export function daySlots(from: number, to: number, perDay: number): number[] {
  const span = Math.max(to - from, 5)
  const out: number[] = []
  for (let i = 0; i < perDay; i++) {
    let m = Math.round((from + span * (i + 0.5) / perDay) / 5) * 5
    if (m % 60 === 0) m += 7
    out.push(Math.min(Math.max(m, from), to))
  }
  return out
}

export interface SeriesOptions {
  /** Premier jour possible (heure ignorée). */
  start: Date
  /** Plage horaire, en minutes depuis minuit (ex. 7 h = 420). */
  from: number; to: number
  perDay: number
  /** « after » : à la suite de ce qui est déjà prévu ; « fill » : compléter chaque jour jusqu'à perDay. */
  mode: 'after' | 'fill'
  /** Publications déjà prévues, par compte choisi (heures). */
  existing: Date[][]
  /** Pas avant (ex. maintenant + 20 min). */
  notBefore?: Date
}

/** Heures de publication de `n` clips. Un jour compte comme le compte le plus chargé ce jour-là ; en mode « fill », un
 *  créneau trop proche d'une publication déjà prévue (moins de la moitié de l'écart entre créneaux) est sauté. */
export function planSeries(n: number, o: SeriesOptions): Date[] {
  const per = Math.max(1, Math.min(o.perDay, 24))
  const slots = daySlots(o.from, o.to, per)
  const gap = Math.max(10, (o.to - o.from) / per / 2) * 60000
  const all = o.existing.flat()
  const byDay = (d: Date) => Math.max(0, ...o.existing.map(list => list.filter(x => dayKey(x) === dayKey(d)).length))
  let day = new Date(o.start); day.setHours(0, 0, 0, 0)
  if (o.mode === 'after' && all.length) {
    const last = new Date(Math.max(...all.map(d => d.getTime())))
    if (last >= day) { day = new Date(last); day.setHours(0, 0, 0, 0); day.setDate(day.getDate() + 1) }
  }
  const out: Date[] = []
  for (let guard = 0; out.length < n && guard < 400; guard++) {
    const free = o.mode === 'fill' ? Math.max(0, per - byDay(day)) : per
    let used = 0
    for (const m of slots) {
      if (out.length >= n || used >= free) break
      const at = atMinutes(day, m)
      if (o.notBefore && at < o.notBefore) continue
      if (o.mode === 'fill' && all.some(x => Math.abs(x.getTime() - at.getTime()) < gap)) continue
      out.push(at); used++
    }
    day.setDate(day.getDate() + 1)
  }
  return out
}

/** Ce qui est déjà prévu à partir de `from` : total, dernier jour, et jusqu'à quel jour on a au moins `perDay`
 *  publications chaque jour (sur le compte le plus chargé). */
export function coverage(existing: Date[][], perDay: number, from: Date): { total: number; last: Date | null; fullUntil: Date | null } {
  const start = new Date(from); start.setHours(0, 0, 0, 0)
  const future = existing.map(l => l.filter(d => d >= start))
  const all = future.flat()
  const last = all.length ? new Date(Math.max(...all.map(d => d.getTime()))) : null
  let fullUntil: Date | null = null
  const day = new Date(start)
  for (let i = 0; i < 400; i++) {
    const c = Math.max(0, ...future.map(l => l.filter(x => dayKey(x) === dayKey(day)).length))
    if (c < perDay) break
    fullUntil = new Date(day); day.setDate(day.getDate() + 1)
  }
  return { total: Math.max(0, ...future.map(l => l.length)), last, fullUntil }
}
