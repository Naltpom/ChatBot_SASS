// Lecture d'un clip créé (`clip.mp4`) avec son poster. Le lecteur n'est créé qu'au premier appui (une page de projet
// affiche plusieurs clips) ; sa source est recréée quand la session change, les en-têtes d'expo-video étant figés.
import { Image } from 'expo-image'
import { useVideoPlayer, VideoView } from 'expo-video'
import { memo, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Pressable, StyleSheet, View } from 'react-native'
import { clipFilePath } from '../../../../core/apps/clip/jobs/clip.ts'
import { t } from '../../../../lib/i18n'
import { Icon, Txt } from '../../../../ui/kit'
import { radius, space } from '../../../../ui/theme'
import type { ClipPlayerProps } from '../contracts'
import { mediaSource, onMediaError, useMediaHeaders } from '../media'

const TIME_STEP_S = 0.1

// Mémoïsé : sur le web, VideoView repose l'attribut src d'après la source du lecteur au premier rendu qui suit son
// chargement, ce qui recharge la vidéo et la met en pause sans événement « pause ».
const Player = memo(function Player({ uri, headers, title, onTime }: {
  uri: string; headers: Record<string, string>; title: string; onTime?: ClipPlayerProps['onTime']
}) {
  const follows = !!onTime
  // Instants rapportés seulement à qui les suit ; posé à la création du lecteur, qui ne change pas.
  const player = useVideoPlayer(null, pl => { if (follows) pl.timeUpdateEventInterval = TIME_STEP_S })
  const first = useRef(true)
  const [err, setErr] = useState('')
  const report = useRef(onTime)
  useLayoutEffect(() => { report.current = onTime })
  useEffect(() => {
    if (!follows) return
    // Lecture relue à chaque instant : un événement de lecture ou de pause peut manquer.
    const subs = [
      player.addListener('timeUpdate', ({ currentTime }) => report.current?.(currentTime, player.playing)),
      player.addListener('playingChange', ({ isPlaying }) => report.current?.(player.currentTime, isPlaying)),
    ]
    report.current?.(player.currentTime, player.playing)
    return () => subs.forEach(x => x.remove())
  }, [follows, player])
  useEffect(() => {
    const sub = player.addListener('statusChange', ({ status, error }) => {
      if (status !== 'error') { setErr(''); return }
      setErr(t('Lecture impossible pour le moment.'))
      onMediaError(error?.message)
    })
    return () => sub.remove()
  }, [player])
  useEffect(() => {
    let alive = true
    const at = player.currentTime
    const resume = first.current || player.playing
    first.current = false
    player.replaceAsync({ uri, headers, metadata: { title } })
      .then(() => {
        if (!alive) return
        if (at > 0) player.currentTime = at
        if (resume) player.play()
      })
      .catch(() => { if (alive) setErr(t('Lecture impossible pour le moment.')) })
    return () => { alive = false }
  }, [uri, headers]) // eslint-disable-line react-hooks/exhaustive-deps -- player stable et title omis : seul un changement de source recharge la vidéo, à la même position
  return (
    <>
      <VideoView player={player} style={{ width: '100%', height: '100%' }} contentFit="contain" nativeControls
        fullscreenOptions={{ enable: true }} accessibilityLabel={t('Lecture de {title}', { title })} />
      {err ? (
        <View style={{ position: 'absolute', left: space.sm, right: space.sm, bottom: space.sm, padding: space.sm, borderRadius: radius.sm,
          backgroundColor: 'rgba(0,0,0,0.7)' }}>
          <Txt small color="#fff">{err}</Txt>
        </View>
      ) : null}
    </>
  )
})

export function ClipPlayer({ jobId, clip, autoPlay, onTime }: ClipPlayerProps) {
  const headers = useMediaHeaders()
  const [active, setActive] = useState(!!autoPlay)
  const v = clip.rendered_at
  const poster = clipFilePath(jobId, clip.id, 'poster.jpg', v)
  const video = clipFilePath(jobId, clip.id, 'clip.mp4', v)
  const title = clip.title || t('Clip')
  return (
    <View style={{ width: '100%', aspectRatio: 9 / 16, borderRadius: radius.md, overflow: 'hidden', backgroundColor: '#000' }}>
      {active && headers ? <Player uri={mediaSource(video, headers).uri} headers={headers} title={title} onTime={onTime} /> : (
        <Pressable onPress={() => setActive(true)} disabled={!headers} accessibilityRole="button"
          accessibilityLabel={t('Lire {title}', { title })} style={{ flex: 1 }}>
          {headers ? <Image source={mediaSource(poster, headers)} style={StyleSheet.absoluteFill} contentFit="cover"
            accessible={false} onError={e => onMediaError(e.error)} /> : null}
          <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center' }}>
            <View style={{ width: 56, height: 56, borderRadius: 28, backgroundColor: 'rgba(0,0,0,0.55)', alignItems: 'center', justifyContent: 'center' }}>
              <Icon name="video" size={26} color="#fff" />
            </View>
          </View>
        </Pressable>
      )}
    </View>
  )
}
