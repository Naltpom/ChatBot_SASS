// Proto Cut, vue « Clip créé » : la vidéo d'origine suit le clip.mp4 qu'on lit, au même instant converti en temps de la
// source (coupes du dérush comprises), pour voir le cadre et les zones des calques bouger comme au rendu.
import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from 'react'
import type { Clip } from '../clip/api'
import { clipToSource } from '../core/apps/clip/editor/clip-frame-plan.ts'
import { FOLLOW_START, followStep, type MediaState } from '../clip/follow-logic.ts'

const MP4_EVENTS = ['play', 'playing', 'pause', 'ended', 'seeked', 'timeupdate', 'ratechange'] as const

const mediaState = (v: HTMLVideoElement): MediaState =>
  ({ t: v.currentTime, paused: v.paused, ended: v.ended, seeking: v.seeking, readyState: v.readyState, rate: v.playbackRate })

/** Instant de la source (s) qui correspond à l'image du clip.mp4, rafraîchi à chaque image pendant la lecture ; null
 *  tant que `mp4` est null. La source est déplacée, lancée et arrêtée avec le MP4, puis arrêtée quand `mp4` redevient
 *  null ; son volume reste à la charge de qui l'affiche. */
export function useSourceFollow(mp4: HTMLVideoElement | null, sourceRef: RefObject<HTMLVideoElement>, clip: Clip | null): number | null {
  const [seen, setSeen] = useState<{ el: HTMLVideoElement; t: number } | null>(null)
  // Lu par les écouteurs : un clip renouvelé par l'enregistrement ne doit pas reposer les écouteurs ni relancer la source.
  const clipRef = useRef(clip)
  useLayoutEffect(() => { clipRef.current = clip })

  useEffect(() => {
    const src = sourceRef.current
    if (!mp4 || !src) return
    let raf = 0, memo = FOLLOW_START
    const sync = () => {
      const c = clipRef.current
      if (!c) return
      const step = followStep(c, mediaState(mp4), mediaState(src), memo, performance.now())
      memo = step.next
      if (step.seek != null) src.currentTime = step.seek
      if (step.rate != null) src.playbackRate = step.rate
      if (step.command === 'play') src.play().catch(() => {}).finally(() => { memo = { ...memo, starting: false } })
      else if (step.command === 'pause') src.pause()
      setSeen(prev => (prev?.el === mp4 && prev.t === step.target ? prev : { el: mp4, t: step.target }))
    }
    // timeupdate ne passe que toutes les 250 ms environ : le cadre doit sauter à l'image où le rendu change de plan.
    const loop = () => { sync(); raf = mp4.paused || mp4.ended ? 0 : requestAnimationFrame(loop) }
    const onEvent = (e: Event) => {
      if ((e.type === 'play' || e.type === 'playing') && !raf) loop()
      else sync()
    }
    for (const type of MP4_EVENTS) mp4.addEventListener(type, onEvent)
    // Un déplacement de la source venu d'ailleurs est recalé ; le sien, déjà à l'image, s'arrête là.
    src.addEventListener('seeked', sync)
    sync()
    if (!mp4.paused) raf = requestAnimationFrame(loop)
    return () => {
      cancelAnimationFrame(raf)
      for (const type of MP4_EVENTS) mp4.removeEventListener(type, onEvent)
      src.removeEventListener('seeked', sync)
      src.pause()
      src.playbackRate = 1
    }
  }, [mp4, sourceRef])

  if (!mp4 || !clip) return null
  return seen?.el === mp4 ? seen.t : clipToSource(clip, 0)
}
