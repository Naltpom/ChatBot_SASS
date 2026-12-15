// Vue « Clip créé » du studio, sans interface : la vidéo d'origine suit le clip.mp4 (instant converti, recalage,
// lecture et pause).
import type { Clip } from '../../../../core/apps/clip/jobs/clip.ts'
import { SEEK_PLAYING, clipToSource, keptRanges, needsSeek, type Span } from '../../../../core/apps/clip/editor/clip-frame-plan.ts'

/** Ce que l'écran sait de la vidéo d'origine : dernier instant connu (rapporté, ou visé par un déplacement) et quand
 *  (ms), lecture rapportée, lecture demandée (null : rien demandé) et quand (ms), dernier déplacement demandé (ms),
 *  avance donnée aux déplacements en lecture (s du MP4) et retard laissé par le dernier d'entre eux encore à mesurer. */
export interface SourceState {
  t: number; at: number; playing: boolean; asked: boolean | null; askAt: number; seekAt: number; lead: number; check: boolean
}

export const SOURCE_START: SourceState = {
  t: 0, at: 0, playing: false, asked: null, askAt: -Infinity, seekAt: -Infinity, lead: 0, check: false,
}

/** L'aperçu rapporte son instant toutes les 100 ms au plus : entre deux rapports, la lecture avance. Sans rapport depuis
 *  plus longtemps, l'avance n'est plus supposée. */
export const MAX_DRIFT_S = 0.5
/** Les rapports partis pendant un déplacement donnent encore l'ancien instant : sans ce délai, chacun relancerait un
 *  déplacement, et chaque déplacement en lecture repart de la dernière image clé. */
export const SEEK_GRACE_MS = 300
/** En lecture, un déplacement laisse la source un peu en retard (le temps de le faire, le MP4 avance) : sans cet
 *  écart, ce retard en relancerait un autre aussitôt, en rafale. Un grand saut (curseur du lecteur) ou une coupe que
 *  le MP4 a déjà sautée passent quand même. */
export const SEEK_GAP_MS = 1000
export const BIG_JUMP_S = 1.5
/** Retard laissé par un déplacement en lecture, sous le seuil de recalage, repris une fois l'écart passé ; le
 *  déplacement suivant vise d'autant plus loin, jusqu'à `MAX_LEAD_S`. */
export const RESIDUAL_S = 0.15
export const MAX_LEAD_S = 0.5
/** Une lecture demandée que la source ne rapporte toujours pas (refusée, coupée par un rechargement) est redemandée. */
export const PLAY_RETRY_MS = 600
/** L'aperçu relancé à moins de 0,1 s de la fin du moment repart de son début. */
export const END_MARGIN_S = 0.1

/** Instant probable de la source à `now` (ms). */
export function sourceNow(s: SourceState, now: number): number {
  if (!s.playing) return s.t
  return s.t + Math.min(Math.max(now - s.at, 0) / 1000, MAX_DRIFT_S)
}

/** Rapport de l'aperçu de la source reçu à `now` (ms). */
export function sourceReport(s: SourceState, t: number, playing: boolean, now: number): SourceState {
  if (now - s.seekAt < SEEK_GRACE_MS) return { ...s, playing }
  return { ...s, t, at: now, playing }
}

export interface FollowStep {
  /** Instant de la source qui correspond à l'image du MP4. */
  target: number
  /** Instant où déplacer la source, null : pas de déplacement. */
  seek: number | null
  /** Ordre à donner après le déplacement. */
  command: 'play' | 'pause' | null
  /** État de la source une fois l'ordre et le déplacement donnés. */
  next: SourceState
}

/** Passages du clip.mp4 dans la source, ceux que suit `clipToSource`. */
function mp4Kept(clip: Clip): readonly Span[] {
  const plan = clip.frame_plan
  if (plan?.settings) return plan.kept ?? [[plan.settings.start, plan.settings.end]]
  return keptRanges(clip)
}

/** Instant `abs` de la source → instant du clip.mp4 ; dans une coupe, fin du passage gardé qui la précède. */
export function sourceToClip(clip: Clip, abs: number): number {
  const kept = mp4Kept(clip)
  if (!kept.length) return abs
  if (abs < kept[0][0]) return abs - kept[0][0]
  let t = 0, last = 0
  for (const [a, b] of kept) {
    if (abs < b) return t + Math.max(abs - a, 0)
    t += b - a
    last = b
  }
  return t + abs - last
}

/** Ce qu'il faut faire à `now` (ms) pour que la source suive le MP4 lu à `clipT` s.
 *  En lecture, l'écart se compte en temps du MP4 quand la source est en avance : l'aperçu saute une coupe lui-même,
 *  parfois un peu avant le MP4, et ne doit pas être ramené avant elle ; en retard, il se compte en temps de la
 *  source, pour qu'elle saute une coupe avec le MP4. La lecture est redemandée si la source ne la rapporte pas après
 *  `PLAY_RETRY_MS`, jamais à la fin du moment ; la pause est redemandée tant que la source se dit en lecture. */
export function followStep(clip: Clip, clipT: number, clipPlaying: boolean, s: SourceState, now: number): FollowStep {
  const target = clipToSource(clip, clipT)
  const end = Math.min(clip.end, clipToSource(clip, Infinity))
  const at = sourceNow(s, now)
  let seek: number | null = null
  let { lead, check } = s
  if (!clipPlaying) {
    if (needsSeek(at, target, false)) seek = target
  } else {
    const clipGap = clipT - sourceToClip(clip, at)
    const gap = clipGap < 0 ? clipGap : target - at
    const settling = now - s.seekAt < SEEK_GAP_MS && Math.abs(gap) < BIG_JUMP_S && gap - clipGap <= SEEK_PLAYING
    let late = false
    if (check && !settling && s.at > s.seekAt && s.playing) {
      lead = Math.min(Math.max(lead + clipGap, 0), MAX_LEAD_S)
      check = false
      late = Math.abs(clipGap) > RESIDUAL_S
    }
    if (!settling && (late || Math.abs(gap) > SEEK_PLAYING)) {
      seek = clipToSource(clip, clipT + lead)
      check = true
    }
  }
  const lost = s.asked === true && !s.playing && now - s.askAt > PLAY_RETRY_MS
  const command = clipPlaying
    ? (target >= end - END_MARGIN_S || (s.asked === true && !lost) ? null : 'play')
    : (s.asked === true || s.playing ? 'pause' : null)
  let next: SourceState = { ...s, lead, check }
  if (seek != null) next = { ...next, t: seek, at: now, seekAt: now }
  if (command === 'play') next = { ...next, asked: true, askAt: now }
  else if (command === 'pause') next = { ...next, asked: false, playing: false }
  return { target, seek, command, next }
}

/** Aperçu de la source vu du suivi. */
export interface FollowTarget { seek(t: number): void; play(): void; pause(): void }
/** Instant de la source montré pour le clip.mp4 de clé `key`. */
export interface Seen { key: string; t: number }

export const followKey = (clip: Clip | null): string => (clip ? `${clip.id}:${clip.rendered_at ?? ''}` : '')

/** Suivi d'un clip.mp4 par l'aperçu de la source, hors de React : l'instant montré se lit par `seen` et `subscribe`,
 *  pour que ses changements ne redessinent pas le lecteur du MP4. */
export interface Follower {
  /** Clip suivi et aperçu de la source (monté seulement quand `active`) ; un autre clip.mp4 ou un aperçu remonté
   *  repartent de zéro. */
  setClip(clip: Clip | null, active: boolean, target: { readonly current: FollowTarget | null }): void
  /** Instant lu du MP4 de clé `key` : celui d'un autre clip est ignoré. */
  clipTime(key: string, t: number, playing: boolean): void
  sourceTime(t: number, playing: boolean): void
  seen(): Seen | null
  subscribe(listener: () => void): () => void
}

export function createFollower(now: () => number = Date.now): Follower {
  let clip: Clip | null = null
  let key = ''
  let active = false
  let target: { readonly current: FollowTarget | null } | null = null
  let mp4 = { t: 0, playing: false, at: 0 }
  let src = SOURCE_START
  let seen: Seen | null = null
  const listeners = new Set<() => void>()

  const align = () => {
    const handle = target?.current
    if (!clip || !active || !handle) return
    const t = now()
    // Comparé à la source, dont l'instant est supposé avancer depuis son dernier rapport : le MP4 aussi.
    const clipT = mp4.playing ? mp4.t + Math.min(Math.max(t - mp4.at, 0) / 1000, MAX_DRIFT_S) : mp4.t
    const step = followStep(clip, clipT, mp4.playing, src, t)
    // Écrit en premier : l'aperçu peut rapporter son instant pendant l'ordre, et ce rapport doit partir de l'état à jour.
    src = step.next
    if (step.seek != null) handle.seek(step.seek)
    if (step.command === 'play') handle.play()
    else if (step.command === 'pause') handle.pause()
    if (seen?.key === key && seen.t === step.target) return
    seen = { key, t: step.target }
    listeners.forEach(l => l())
  }

  return {
    setClip(c, on, t) {
      const k = followKey(c)
      if (k !== key) mp4 = { t: 0, playing: false, at: 0 }
      if (k !== key || on !== active) src = SOURCE_START
      clip = c; key = k; active = on; target = t
    },
    clipTime(k, t, playing) {
      if (k !== key) return
      mp4 = { t, playing, at: now() }
      align()
    },
    sourceTime(t, playing) {
      src = sourceReport(src, t, playing, now())
      align()
    },
    seen: () => seen,
    subscribe(listener) {
      listeners.add(listener)
      return () => { listeners.delete(listener) }
    },
  }
}
