// Aperçu simplifié, quand la WebView manque (web de démo, build sans react-native-webview) : la vidéo du projet agrandie et
// décalée pour montrer le cadre 9:16 du clip (celui du plan rendu à l'instant lu, s'il y en a un), sans calques, flou ni
// forme. Même pilotage que l'aperçu complet (coupes du dérush sautées pendant la lecture d'un moment) ; Preview affiche
// au-dessus que les calques n'y sont pas.
import { useVideoPlayer, VideoView } from 'expo-video'
import { useEffect, useImperativeHandle, useLayoutEffect, useRef, useState, type Ref } from 'react'
import { Platform, StyleSheet, View } from 'react-native'
import { proxyPath, type Box } from '../../../../core/apps/clip/jobs/clip.ts'
import { activeSpans, skipTarget } from '../../../../core/apps/clip/editor/clip-derush.ts'
import type { PreviewHandle, PreviewProps } from '../contracts'
import { mediaSource, onMediaError, useMediaHeaders } from '../media'
import { fallbackVideoRect, playbackGate } from './bridge-logic.ts'

/** Props communes aux deux moteurs d'aperçu, posées par Preview. */
export interface EngineProps extends PreviewProps {
  width: number; height: number
  /** Instant lu de la source (s). */
  time: number
  /** Change à chaque « Réessayer » : la vidéo est rechargée. */
  retry: number
  onPlayback(t: number, playing: boolean): void
  /** Place de l'image en parts de l'aperçu (mode source), quand le moteur la connaît. */
  onImage(image: Box | null): void
  onFailed(failed: boolean): void
}

const TIME_STEP_S = 0.1

export function Fallback({ ref, ...p }: EngineProps & { ref?: Ref<PreviewHandle> }) {
  const headers = useMediaHeaders()
  // Son coupé posé à la création seulement : Preview recrée Fallback quand `muted` change.
  const player = useVideoPlayer(null, pl => { pl.timeUpdateEventInterval = TIME_STEP_S; pl.muted = !!p.muted })
  const latest = useRef(p)
  useLayoutEffect(() => { latest.current = p })
  const loopTo = useRef<number | null>(null)
  const loaded = useRef(false)
  // Sur le web, player.playing passe à vrai au changement de source, même quand le navigateur refuse la lecture
  // automatique sans émettre d'événement : seuls les événements du lecteur et la lecture demandée font foi.
  const [gate] = useState(playbackGate)

  useEffect(() => {
    const subs = [
      player.addListener('timeUpdate', ({ currentTime }) => {
        const skip = loopTo.current != null ? skipTarget(currentTime, activeSpans(latest.current.clip)) : null
        if (skip != null) { player.currentTime = skip; latest.current.onPlayback(skip, gate.playing); return }
        if (loopTo.current != null && currentTime >= loopTo.current) { loopTo.current = null; gate.want(false); player.pause() }
        latest.current.onPlayback(currentTime, gate.playing)
      }),
      player.addListener('playingChange', ({ isPlaying }) => {
        const { playing, stop } = gate.change(isPlaying)
        if (stop) player.pause()
        latest.current.onPlayback(player.currentTime, playing)
      }),
      player.addListener('sourceLoad', ({ duration }) => { if (duration > 0) latest.current.onReady?.(duration) }),
      player.addListener('statusChange', ({ status, error }) => {
        latest.current.onFailed(status === 'error')
        if (status === 'error') onMediaError(error?.message)
      }),
    ]
    return () => subs.forEach(s => s.remove())
  }, [gate, player])

  // Sur le web, le changement de source appelle video.play() sans garder sa promesse : refusée (lecture automatique
  // interdite) ou coupée par la pause qui suit, elle remonterait sans être capturée. L'état vient des événements.
  useEffect(() => {
    if (Platform.OS !== 'web' || typeof window === 'undefined') return
    const swallow = (e: PromiseRejectionEvent) => {
      const r = e.reason
      if (r instanceof DOMException && (r.name === 'AbortError' || r.name === 'NotAllowedError')) e.preventDefault()
    }
    window.addEventListener('unhandledrejection', swallow)
    return () => window.removeEventListener('unhandledrejection', swallow)
  }, [])

  useEffect(() => {
    if (!headers) return
    let alive = true
    const at = loaded.current ? player.currentTime : latest.current.clip.start
    const resume = loaded.current && gate.playing
    gate.want(resume)
    loaded.current = true
    player.replaceAsync(mediaSource(proxyPath(p.jobId), headers))
      .then(() => {
        if (!alive) return
        player.currentTime = at
        if (resume) { player.play(); return }
        // Sur le web, le changement de source lance la lecture.
        player.pause()
        latest.current.onPlayback(at, false)
      })
      .catch(() => { if (alive) latest.current.onFailed(true) })
    return () => { alive = false }
  }, [gate, headers, p.jobId, p.retry, player])

  useImperativeHandle(ref, () => ({
    play() {
      const c = latest.current.clip
      if (player.currentTime < c.start - 0.05 || player.currentTime >= c.end - 0.1) player.currentTime = c.start
      loopTo.current = c.end
      gate.want(true)
      player.play()
    },
    pause() {
      loopTo.current = null
      gate.want(false)
      player.pause()
    },
    seek(time: number) {
      gate.seek()
      player.currentTime = Math.max(0, time)
      latest.current.onPlayback(time, gate.playing)
    },
  }), [gate, player])

  const box = fallbackVideoRect(p.clip, p.ratio, p.mode, p.width, p.height, p.plan ?? null, p.time)
  return (
    <View pointerEvents="none" style={[StyleSheet.absoluteFill, { overflow: 'hidden' }]}>
      <VideoView player={player} nativeControls={false} contentFit="fill" accessible={false}
        style={{ position: 'absolute', left: box.x, top: box.y, width: box.w, height: box.h }} />
    </View>
  )
}
