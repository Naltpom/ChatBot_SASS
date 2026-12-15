// Visionneuse plein écran d'une image ou des diapos d'un carrousel : fond noir, glisser d'une diapo à l'autre,
// « k / N », fermée par ✕ ou le bouton retour. Une diapo vidéo se lit quand elle est à l'écran.
import { Image } from 'expo-image'
import { useRef, useState } from 'react'
import { Modal, Pressable, ScrollView, StatusBar, useWindowDimensions, View, type ScrollViewInstance } from 'react-native'
import { useSafeAreaInsets } from 'react-native-safe-area-context'
import { t } from '../../../lib/i18n'
import { Icon, Txt } from '../../../ui/kit'
import { isApi, MediaPlayer } from './media'

/** Diapo : adresse du fichier (null : plus disponible) et nature. */
export interface Slide { uri: string | null; video: boolean }

const ROUND_BUTTON = { width: 44, height: 44, borderRadius: 22, backgroundColor: 'rgba(0,0,0,0.55)', alignItems: 'center', justifyContent: 'center' } as const

function SlideView({ slide, current, headers, width }: { slide: Slide; current: boolean; headers: Record<string, string>; width: number }) {
  if (!slide.uri) {
    return <View style={{ width, flex: 1, alignItems: 'center', justifyContent: 'center' }}><Txt color="#fff">{t('Fichier plus disponible')}</Txt></View>
  }
  if (slide.video) {
    return (
      <View style={{ width, flex: 1, alignItems: 'center', justifyContent: 'center' }}>
        {current ? <MediaPlayer uri={slide.uri} headers={headers} style={{ width, flex: 1 }} label={t('Vidéo')} /> : <Icon name="video" size={32} color="#fff" />}
      </View>
    )
  }
  return <Image source={{ uri: slide.uri, headers: isApi(slide.uri) ? headers : undefined }} style={{ width, flex: 1 }} contentFit="contain" accessibilityLabel={t('Image')} />
}

export function MediaViewer({ slides, start, headers, onClose }: { slides: Slide[]; start: number; headers: Record<string, string>; onClose: () => void }) {
  const insets = useSafeAreaInsets()
  const { width } = useWindowDimensions()
  const [index, setIndex] = useState(start)
  const scroller = useRef<ScrollViewInstance>(null)
  return (
    <Modal visible animationType="fade" onRequestClose={onClose} supportedOrientations={['portrait', 'landscape']} statusBarTranslucent>
      <StatusBar hidden />
      <View style={{ flex: 1, backgroundColor: '#000' }}>
        <ScrollView ref={scroller} horizontal pagingEnabled showsHorizontalScrollIndicator={false}
          onLayout={() => scroller.current?.scrollTo({ x: index * width, animated: false })}
          onMomentumScrollEnd={e => setIndex(Math.round(e.nativeEvent.contentOffset.x / width))}>
          {slides.map((s, i) => <SlideView key={`${i}-${s.uri}`} slide={s} current={i === index} headers={headers} width={width} />)}
        </ScrollView>
        {slides.length > 1 ? (
          <View style={{ position: 'absolute', top: insets.top + 18, left: 16, borderRadius: 999, paddingHorizontal: 10, paddingVertical: 3, backgroundColor: 'rgba(0,0,0,0.55)' }}>
            <Txt small bold color="#fff">{`${index + 1} / ${slides.length}`}</Txt>
          </View>
        ) : null}
        <Pressable onPress={onClose} accessibilityRole="button" accessibilityLabel={t('Fermer')} hitSlop={12}
          style={[ROUND_BUTTON, { position: 'absolute', top: insets.top + 8, right: 12 }]}>
          <Icon name="close" size={22} color="#fff" />
        </Pressable>
      </View>
    </Modal>
  )
}
