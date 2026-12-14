// Proto Cut, vue « Clip créé », sans interface : ce qu'il faut faire à la vidéo d'origine pour qu'elle suive le clip.mp4
// (instant converti, recalage, vitesse, lecture et pause). Mêmes seuils et même délai que l'app.
import type { Clip } from '../../../core/apps/clip/jobs/clip.ts'
import { clipToSource, needsSeek } from '../../../core/apps/clip/editor/clip-frame-plan.ts'

/** État d'une vidéo tel que le navigateur le donne (`readyState` : valeurs de HTMLMediaElement). */
export interface MediaState { t: number; paused: boolean; ended: boolean; seeking: boolean; readyState: number; rate: number }

/** Ce que le suivi a demandé à la source : dernier déplacement (ms), déplacement pas encore lisible, lecture demandée
 *  pas encore commencée. */
export interface FollowMemo { seekAt: number; settling: boolean; starting: boolean }

export const FOLLOW_START: FollowMemo = { seekAt: -Infinity, settling: false, starting: false }

/** HTMLMediaElement.HAVE_FUTURE_DATA : la vidéo peut avancer. */
export const HAVE_FUTURE_DATA = 3
/** En lecture, chaque déplacement repart de la dernière image clé et la source reste en retard le temps de décoder :
 *  sans ce délai, ce retard relancerait un déplacement à chaque image. */
export const SEEK_GRACE_MS = 300

export interface FollowStep {
  /** Instant de la source qui correspond à l'image du MP4. */
  target: number
  /** Instant où déplacer la source, null : pas de déplacement. */
  seek: number | null
  /** Vitesse à donner à la source, null : déjà la bonne. */
  rate: number | null
  /** Ordre à donner après le déplacement. */
  command: 'play' | 'pause' | null
  /** Mémoire du suivi une fois l'ordre et le déplacement donnés. */
  next: FollowMemo
}

/** Ce qu'il faut faire à `now` (ms) pour que la source suive le MP4. Un MP4 qui attend des données compte comme à
 *  l'arrêt. La lecture n'est demandée qu'une fois tant qu'elle n'a pas abouti ; une lecture encore en attente est
 *  annulée par une pause. */
export function followStep(clip: Clip, mp4: MediaState, src: MediaState, memo: FollowMemo, now: number): FollowStep {
  const target = clipToSource(clip, mp4.t)
  const playing = !mp4.paused && !mp4.ended && mp4.readyState >= HAVE_FUTURE_DATA
  const settling = memo.settling && (src.seeking || src.readyState < HAVE_FUTURE_DATA)
  // À l'arrêt, le déplacement doit tomber sur l'image exacte, même par-dessus un autre : `t` vaut déjà sa destination.
  const held = playing && (src.seeking || settling || now - memo.seekAt < SEEK_GRACE_MS)
  const seek = !held && needsSeek(src.t, target, playing) ? target : null
  const rate = src.rate !== mp4.rate ? mp4.rate : null
  const command = playing ? (src.paused && !memo.starting ? 'play' : null) : (!src.paused || memo.starting ? 'pause' : null)
  let next: FollowMemo = memo.settling === settling ? memo : { ...memo, settling }
  if (seek != null) next = { ...next, seekAt: now, settling: true }
  if (command) next = { ...next, starting: command === 'play' }
  return { target, seek, rate, command, next }
}
