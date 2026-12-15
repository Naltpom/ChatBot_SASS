// FICHIER COPIÉ depuis shared/cm-core/apps/clip/editor/clip-editor.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Clip Maker : règles du studio (revue clip par clip d'un projet), communes au site et à l'app : brouillons locaux
// fusionnés avec les réponses du serveur, bornes d'un moment, textes, notes et frises. Libellés en français.
import { snapTime } from '../jobs/clip.ts'
import type { Clip, ClipStatus, DraftClip, Kpis, Layout, MontageCheck, MontageKpi, Options, PlatformId, Style, Tone, Word } from '../jobs/clip.ts'

/** Clip validé, en file ou en création : le serveur le tient, le studio ne le change plus. */
export const LOCKED: ReadonlySet<ClipStatus> = new Set<ClipStatus>(['todo', 'running'])

export const CLIP_STATE: Record<ClipStatus, { label: string; tone: Tone }> = {
  draft: { label: 'À valider', tone: 'info' }, todo: { label: 'Validé · en file', tone: 'warn' },
  running: { label: 'Création…', tone: 'warn' }, done: { label: 'Créé', tone: 'ok' }, error: { label: 'Erreur', tone: 'danger' },
}

/** Emplacement des textes tant que les réglages ne sont pas arrivés (parts de la hauteur / largeur). */
export const DEFAULT_PLACEMENT = { sub_bottom: 0.71, sub_side: 0.14, hook_top: 0.13 } as const

/** Champs que le serveur fait évoluer (rendu, notes) : repris de chaque réponse sans toucher aux réglages en cours. */
export const SERVER_FIELDS = ['status', 'error', 'rendered_at', 'size', 'shots', 'validated_at', 'scheduled', 'scores', 'advice', 'kpis',
  'montage_kpi', 'score', 'reason', 'publication', 'frame_plan'] as const

/** Champs d'un clip envoyés au serveur (brouillon, validation, finalisation). `derush` et `cuts` absents : le serveur
 *  garde les siens. */
export const payload = (c: Clip): DraftClip => ({
  id: c.id, start: c.start, end: c.end, title: c.title, hook: c.hook, caption: c.caption, hashtags: c.hashtags,
  style: c.style, layout: c.layout, crop_x: c.crop_x, target: c.target, sub_bottom: c.sub_bottom, hook_top: c.hook_top,
  composition: c.composition ?? null, reason: c.reason, score: c.score ?? null,
  ...(c.derush ? { derush: c.derush } : {}), ...(c.cuts ? { cuts: c.cuts } : {}),
})

/** Brouillons locaux après une réponse du serveur : un clip qu'il tient (en file, en création) revient tel quel ; les
 *  autres ne reprennent que `SERVER_FIELDS` ; ses clips nouveaux s'ajoutent, sauf ceux supprimés ici entre-temps. */
export function mergeServerClips(local: Clip[], server: Clip[], deleted: ReadonlySet<string>): Clip[] {
  const srv = new Map(server.map(c => [c.id, c]))
  const known = new Set(local.map(c => c.id))
  const merged = local.map(c => {
    const s = srv.get(c.id)
    if (!s) return c
    if (LOCKED.has(s.status)) return { ...s }
    const out: Record<string, unknown> = { ...c }
    for (const k of SERVER_FIELDS) out[k] = s[k]
    return out as unknown as Clip
  })
  return [...merged, ...server.filter(c => !known.has(c.id) && !deleted.has(c.id))].sort((a, b) => a.start - b.start)
}

/** Modification d'un clip par l'utilisateur ; un clip créé ou en échec redevient « à valider ». */
export function applyPatch(clip: Clip, patch: Partial<Clip>): Clip {
  if (LOCKED.has(clip.status)) return clip
  return { ...clip, ...patch, status: clip.status === 'done' || clip.status === 'error' ? 'draft' : clip.status }
}

export const MIN_LEN = 3, MAX_LEN = 180

/** Bornes d'un moment : dans la vidéo, de 3 s à 3 min, au centième. */
export function clampBounds(start: number, end: number, duration: number): [number, number] {
  start = Math.max(0, Math.min(start, duration - MIN_LEN))
  end = Math.min(duration || end, Math.max(end, start + MIN_LEN))
  if (end - start > MAX_LEN) end = start + MAX_LEN
  return [Math.round(start * 100) / 100, Math.round(end * 100) / 100]
}

/** Prochain clip à valider après `afterIndex`, en repartant du début ; -1 s'il n'y en a pas d'autre. */
export function nextDraft(afterIndex: number, clips: readonly Pick<Clip, 'status'>[]): number {
  for (let k = 1; k < clips.length; k++) {
    const i = (afterIndex + k) % clips.length
    if (clips[i].status === 'draft') return i
  }
  return -1
}

/** Identifiant d'un clip ajouté à la main : « c » + le plus grand numéro + 1. */
export function nextClipId(clips: readonly Pick<Clip, 'id'>[]): string {
  const ids = clips.map(c => Number(c.id.slice(1))).filter(n => !isNaN(n))
  return `c${Math.max(0, ...ids) + 1}`
}

export const NEW_MOMENT_SEC = 30

/** Moment de 30 s ajouté à l'instant `t`, calé sur le début d'un mot. */
export function newMoment(t: number, duration: number, words: Word[], options: Partial<Pick<Options, 'style' | 'layout'>>, id: string): Clip {
  const start = snapTime(Math.max(0, Math.min(t, duration - NEW_MOMENT_SEC)), words, 'start')
  return {
    id, start, end: Math.min(duration, start + NEW_MOMENT_SEC), title: 'Moment', hook: '', reason: 'Ajouté à la main',
    score: null, caption: '', hashtags: [], status: 'draft', style: options.style || 'karaoke', layout: options.layout || 'auto',
  }
}

/** Mots affichés ensemble par les sous-titres de ce style. */
export const captionGroupSize = (style: Style | null | undefined): number => style === 'pop' ? 2 : style === 'sobre' ? 6 : 3

export const HASHTAGS_MAX = 10
/** TikTok ne garde que les 5 premiers hashtags. */
export const HASHTAGS_TIKTOK = 5

/** Hashtags tapés (espaces ou virgules), `#` ajouté, 10 au plus. */
export const parseHashtags = (text: string): string[] =>
  text.split(/[\s,]+/).filter(Boolean).map(h => h.startsWith('#') ? h : `#${h}`).slice(0, HASHTAGS_MAX)

/** Style et hauteur des sous-titres de `ref` sur tous les clips modifiables ; un clip créé qui change redevient à valider. */
export function sameSubStyleForAll(clips: Clip[], ref: Pick<Clip, 'sub_bottom' | 'style'>): Clip[] {
  return clips.map(c => LOCKED.has(c.status) ? c : {
    ...c, sub_bottom: ref.sub_bottom, style: ref.style,
    status: c.status === 'done' && (c.sub_bottom !== ref.sub_bottom || c.style !== ref.style) ? 'draft' : c.status,
  })
}

/** Durée d'un moment selon les réseaux (repères publics : moins de 60 s pour la plupart des Shorts et Reels qui marchent). */
export function durationHint(s: number): { label: string; tone: Tone } {
  if (s < 15) return { label: 'Très court', tone: 'warn' }
  if (s <= 60) return { label: 'Durée idéale', tone: 'ok' }
  if (s <= 90) return { label: 'Un peu long', tone: 'warn' }
  return { label: 'Long : à couper', tone: 'danger' }
}

/** Ton d'une note du studio (plus sévère que `scoreTone` des listes : rouge sous 55). */
export function scoreToneStrict(v: number | null | undefined): Tone {
  return v == null ? 'muted' : v >= 75 ? 'ok' : v >= 55 ? 'warn' : 'danger'
}

type PlatformFit = NonNullable<Kpis['platforms']>[number]
/** Réseaux du plus adapté au moins adapté. */
export const platformsByFit = (kpis: Kpis | null | undefined): PlatformFit[] => [...(kpis?.platforms || [])].sort((a, b) => b.fit - a.fit)
export const bestPlatform = (kpis: Kpis | null | undefined): PlatformFit | null => platformsByFit(kpis)[0] || null

/** Note du montage : celle du serveur, sinon celle de la composition proposée. */
export const montageScore = (clip: Clip): number | null => clip.montage_kpi?.score ?? clip.composition?.score ?? null

/** Contrôles du montage notés (les entrées sans phrase sont des sous-notes, non affichées). */
export function montageChecks(m: MontageKpi | null | undefined): [string, MontageCheck][] {
  return Object.entries(m?.details || {}).filter((e): e is [string, MontageCheck] => typeof e[1] === 'object' && e[1] !== null && 'note' in e[1])
}

/** Notes détaillées d'un moment : clé, libellé, aide. */
export const SUB: [keyof NonNullable<Clip['scores']>, string, string][] = [
  ['hook', 'Accroche', 'Les 3 premières secondes donnent envie de rester'],
  ['flow', 'Rythme', 'Pas de temps mort, on suit jusqu’au bout'],
  ['payoff', 'Chute', 'Une fin qui récompense (réponse, punchline, révélation)'],
  ['emotion', 'Émotion', 'Rire, surprise, colère, émerveillement'],
  ['share', 'Partage', 'Donne envie d’envoyer à quelqu’un ou de commenter'],
  ['trend', 'Tendance', 'Colle à un sujet ou un format du moment'],
]

/** Conseils du moment, du montage, des réseaux et de la composition, sans doublon. */
export function adviceOf(clip: Clip): string[] {
  const all = [...(clip.advice || []), ...(clip.montage_kpi?.advice || []), ...(clip.kpis?.advice || []), ...(clip.composition?.advice || [])]
  return all.filter((a, i) => all.indexOf(a) === i)
}

export const IDEAS = ['Mets la personne qui parle en haut et l’action en bas', 'Incruste le visage en rond dans un coin',
  'Suis l’objet qui bouge et montre-le seulement quand il passe', 'Fond flou, vidéo entière au centre']
export const EDIT_LAYOUTS: [Layout, string][] = [['auto', 'Visage'], ['speaker', 'Qui parle'], ['fixed', 'Fixe'], ['track', 'Cible'], ['blur', 'Flou'], ['compose', 'Calques']]
/** Cadrage montré par le studio : un cadrage qu'il ne propose pas (Gauche, Centre, Droite) s'y affiche en Visage. */
export const editLayout = (layout: Layout | null | undefined): Layout => EDIT_LAYOUTS.find(([k]) => k === layout)?.[0] ?? 'auto'
export const PLATFORM: Record<PlatformId, string> = { tiktok: 'TikTok', reels: 'Reels', shorts: 'Shorts' }
/** L'accroche reste à l'écran les premières secondes du clip. */
export const HOOK_SECONDS = 3.2

/** Marge de la frise de détail autour du moment (s). */
export const DETAIL_PAD = 20

/** Glissé de `dx` px sur une frise large de `width` px qui couvre `span` s. */
export const pxToTime = (dx: number, width: number, span: number): number => dx / (width || 1) * span

/** Bornes après un glissé de `dt` s : poignée de début, de fin, ou milieu (déplacer garde la longueur dans la vidéo). */
export function dragBounds(kind: 'start' | 'end' | 'move', s0: number, e0: number, dt: number, duration: number): [number, number] {
  if (kind === 'start') return clampBounds(s0 + dt, e0, duration)
  if (kind === 'end') return clampBounds(s0, e0 + dt, duration)
  const d = duration ? Math.min(Math.max(dt, -s0), duration - e0) : Math.max(dt, -s0)
  return clampBounds(s0 + d, e0 + d, duration)
}

/** Mots lisibles sur la frise de détail : on saute ceux qui tomberaient à moins de `minGapPx` du précédent. */
export function visibleWords(words: Word[], from: number, to: number, width: number, minGapPx = 44): Word[] {
  const span = to - from
  const out: Word[] = []
  let lastPx = -1e9
  for (const w of words) {
    if (w[2] <= from || w[1] >= to) continue
    const px = (w[1] - from) / span * width
    if (px - lastPx >= minGapPx) { out.push(w); lastPx = px }
  }
  return out
}
