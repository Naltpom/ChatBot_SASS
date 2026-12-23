import { useFocusEffect } from 'expo-router'
import { Image } from 'expo-image'
import { useVideoPlayer, VideoView } from 'expo-video'
import { useCallback, useState } from 'react'
import { Pressable, StyleSheet, useWindowDimensions, View } from 'react-native'
import { useReducedMotion } from 'react-native-reanimated'
import type { NewsFile, NewsMedia } from '../../../core/socle/news.ts'
import { API_URL } from '../../../lib/http'
import { t } from '../../../lib/i18n'
import { Icon } from '../../../ui/kit'
import { useTheme } from '../../../ui/theme'

const uri = (path: string | null) => path ? { uri: path.startsWith('/') ? API_URL + path : path } : null
/** Part de la hauteur de l'écran qu'un média vertical ne dépasse pas : la suite de l'article reste devinée dessous. */
const MAX_HEIGHT = 0.72

/** L'image fixe reste dessous jusqu'à la première image de la vidéo. */
function Video({ file, alt, loop }: { file: NewsFile; alt: string; loop: boolean }) {
  const still = useReducedMotion()
  const [on, setOn] = useState(loop && !still)
  const [drawn, setDrawn] = useState(false)
  const player = useVideoPlayer(uri(file.url), p => {
    p.loop = loop
    p.muted = loop
    // Une boucle muette ne coupe pas la musique du téléphone.
    if (loop) p.audioMixingMode = 'mixWithOthers'
  })
  useFocusEffect(useCallback(() => {
    if (loop && on) player.play()
    // Le lecteur est déjà libéré quand l'écran se ferme.
    return () => { try { player.pause() } catch { /* libéré */ } }
  }, [player, loop, on]))
  return (
    <>
      <VideoView player={player} style={[StyleSheet.absoluteFill, { opacity: drawn || !loop ? 1 : 0 }]} contentFit="cover" nativeControls={!loop} surfaceType="textureView"
        accessibilityLabel={alt || t('Lecteur vidéo')} onFirstFrameRender={() => setDrawn(true)} />
      {loop ? (
        <Pressable onPress={() => setOn(!on)} accessibilityRole="button" accessibilityLabel={on ? t('Mettre la vidéo en pause') : t('Lire la vidéo')} hitSlop={6}
          style={{ position: 'absolute', right: 10, bottom: 10, width: 38, height: 38, borderRadius: 19, alignItems: 'center', justifyContent: 'center', backgroundColor: 'rgba(0,0,0,0.5)' }}>
          <Icon name={on ? 'pause' : 'play'} size={17} color="#fff" />
        </Pressable>
      ) : null}
    </>
  )
}

export function NewsMediaView({ media, alt = '', playback = 'loop', still = false, crop, rounded = 20 }: {
  media: NewsMedia; alt?: string; playback?: 'loop' | 'player'
  /** Image fixe à la place d'une vidéo. */
  still?: boolean
  /** Rapport largeur / hauteur imposé, l'image est recadrée. */
  crop?: number; rounded?: number
}) {
  const { c } = useTheme()
  const { height } = useWindowDimensions()
  const file = media.app
  const ratio = crop ?? file.width / file.height
  const video = file.kind === 'video' && !still
  return (
    <View style={{ width: '100%', maxWidth: height * MAX_HEIGHT * ratio, aspectRatio: ratio, alignSelf: 'center', borderRadius: rounded, overflow: 'hidden', backgroundColor: c.surface2 }}>
      <Image source={uri(file.kind === 'video' ? file.poster : file.url)} style={StyleSheet.absoluteFill} contentFit="cover" transition={150}
        accessible={!video && !!alt} accessibilityLabel={alt || undefined} />
      {video ? <Video key={file.url} file={file} alt={alt} loop={playback === 'loop'} /> : null}
    </View>
  )
}
