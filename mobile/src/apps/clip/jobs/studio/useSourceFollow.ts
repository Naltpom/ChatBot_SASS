// Vue « Clip créé » du studio : l'aperçu de la vidéo d'origine suit le clip.mp4 du lecteur (instant converti en temps
// de la source, coupes du dérush comprises ; lecture, pause, déplacement et fin).
import { useCallback, useLayoutEffect, useState, useSyncExternalStore, type RefObject } from 'react'
import type { Clip } from '../../../../core/apps/clip/jobs/clip.ts'
import { clipToSource } from '../../../../core/apps/clip/editor/clip-frame-plan.ts'
import type { PreviewHandle } from '../contracts'
import { createFollower, followKey, type Follower } from './follow-logic.ts'

export interface SourceFollow {
  /** À lire par `useFollowedTime`, dans le composant qui montre la source. */
  follower: Follower
  /** À donner au lecteur du MP4 (`ClipPlayer`) ; change avec le clip.mp4. */
  onClipTime(t: number, playing: boolean): void
  /** À donner à l'aperçu de la source (`Preview`). */
  onSourceTime(t: number, playing: boolean): void
}

/** `source` : aperçu de la vidéo d'origine, monté seulement quand `active` ; le lecteur du MP4 se suit quand même pour
 *  que la source parte du bon instant à son affichage. Ne redessine jamais le composant qui l'appelle. */
export function useSourceFollow(source: RefObject<PreviewHandle | null>, clip: Clip | null, active: boolean): SourceFollow {
  const [follower] = useState(createFollower)
  useLayoutEffect(() => { follower.setClip(clip, active, source) }, [follower, clip, active, source])
  const key = followKey(clip)
  const onClipTime = useCallback((t: number, playing: boolean) => follower.clipTime(key, t, playing), [follower, key])
  const onSourceTime = useCallback((t: number, playing: boolean) => follower.sourceTime(t, playing), [follower])
  return { follower, onClipTime, onSourceTime }
}

/** Instant de la source qui correspond à l'image du MP4 de `clip`, pour l'affichage et le cadre. */
export function useFollowedTime(follower: Follower, clip: Clip): number {
  const seen = useSyncExternalStore(follower.subscribe, follower.seen)
  return seen && seen.key === followKey(clip) ? seen.t : clipToSource(clip, 0)
}
