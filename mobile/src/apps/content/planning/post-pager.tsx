// Passage d'une fiche de publication à sa voisine dans la liste du planning : glisser de côté, chevrons de l'en-tête,
// phrase de blocage tant qu'une modification est ouverte.
import { Stack, useLocalSearchParams, useRouter } from 'expo-router'
import * as Haptics from 'expo-haptics'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Pressable, View, useWindowDimensions } from 'react-native'
import { GestureDetector, usePanGesture } from 'react-native-gesture-handler'
import Animated, { Easing, ReduceMotion, useAnimatedStyle, useSharedValue, withSpring, withTiming } from 'react-native-reanimated'
import { scheduleOnRN } from 'react-native-worklets'
import { listPosition, swipeDirection, type ListPosition } from '../../../core/apps/content/planning/planning-nav.ts'
import { t } from '../../../lib/i18n'
import { Icon, Msg, Row, Txt } from '../../../ui/kit'
import { space, useTheme } from '../../../ui/theme'
import { useOpenEdits } from './editing'
import { navList } from './nav-store'

const SLIDE_OUT_MS = 170
const SPRING = { damping: 18, stiffness: 200, mass: 1, reduceMotion: ReduceMotion.Never }
/** Part du glisser suivie au-delà de la première ou de la dernière publication (retour élastique). */
const EDGE_RESISTANCE = 0.25
const BLOCKED_NOTE_MS = 4000

type Dir = 'next' | 'prev'

/** Le contenu suit le doigt, part de côté et la publication voisine arrive de l'autre côté. */
function usePostSwipe(pos: ListPosition<number> | null, locked: boolean, go: (id: number) => void) {
  const { width } = useWindowDimensions()
  const shift = useSharedValue(0)
  const style = useAnimatedStyle(() => ({ transform: [{ translateX: shift.get() }] }))
  // Un glisser commencé sur ce qui défile de côté (diapos, hashtags, barre du lecteur, versions d'essai) le fait défiler, sans changer de publication.
  const onStrip = useRef(false)
  const [blocked, setBlocked] = useState(false)
  useEffect(() => { if (!blocked) return; const x = setTimeout(() => setBlocked(false), BLOCKED_NOTE_MS); return () => clearTimeout(x) }, [blocked])
  const arrive = (next: number, out: -1 | 1) => {
    go(next)
    shift.set(-out * width)
    shift.set(withSpring(0, SPRING))
  }
  const move = (dir: Dir) => {
    const next = dir === 'next' ? pos?.next : pos?.prev
    if (next == null) return
    if (locked) { setBlocked(true); return }
    const out = dir === 'next' ? -1 : 1
    shift.set(withTiming(out * width, { duration: SLIDE_OUT_MS, easing: Easing.in(Easing.quad), reduceMotion: ReduceMotion.Never }, () => scheduleOnRN(arrive, next, out)))
  }
  const pan = usePanGesture({
    enabled: !!pos, activeOffsetX: [-24, 24], failOffsetY: [-14, 14], runOnJS: true,
    onUpdate: e => {
      if (onStrip.current || locked) return
      const free = (e.translationX < 0 ? pos?.next : pos?.prev) != null
      shift.set(free ? e.translationX : e.translationX * EDGE_RESISTANCE)
    },
    onDeactivate: e => {
      const dir = e.canceled || onStrip.current ? null : swipeDirection(e.translationX, e.translationY)
      if (dir && locked) setBlocked(true)
      if (dir && !locked && (dir === 'next' ? pos?.next : pos?.prev) != null) move(dir)
      else shift.set(withSpring(0, SPRING))
    },
    onFinalize: () => { onStrip.current = false },
  })
  return { pan, style, move, blocked, onStripTouch: () => { onStrip.current = true } }
}

/** Ouverte depuis le planning : glisser de côté ou chevrons de l'en-tête pour passer à la publication voisine dans la
 *  liste figée à l'ouverture. Ouverte ailleurs (jeton absent ou inconnu) : la fiche seule. À placer sous un
 *  `EditingProvider`. */
export function PostPager({ sheet }: { sheet: (id: number, onStripTouch: () => void) => ReactNode }) {
  const router = useRouter()
  const { id: raw, nav: token } = useLocalSearchParams<{ id: string; nav?: string }>()
  const id = Number(raw)
  const [keys] = useState(() => navList(token))
  const at = keys ? listPosition(keys, id) : null
  const pos = at && at.total > 1 ? at : null
  const locked = useOpenEdits() > 0
  // Mêmes paramètres, autre id : la fiche change sur place, le retour ramène au planning.
  const go = (next: number) => { Haptics.selectionAsync().catch(() => {}); router.setParams({ id: String(next) }) }
  const swipe = usePostSwipe(pos, locked, go)
  return (
    <>
      {pos ? <Stack.Screen options={{ headerRight: () => <PostNav pos={pos} locked={locked} onMove={swipe.move} /> }} /> : null}
      <GestureDetector gesture={swipe.pan}>
        <Animated.View style={[{ flex: 1 }, swipe.style]}>
          {sheet(id, swipe.onStripTouch)}
        </Animated.View>
      </GestureDetector>
      {swipe.blocked ? (
        <View style={{ position: 'absolute', top: space.sm, left: space.lg, right: space.lg, pointerEvents: 'none' }}>
          <Msg kind="warn">{t('Enregistrez ou annulez la modification en cours pour changer de publication')}</Msg>
        </View>
      ) : null}
    </>
  )
}

/** Chevrons Précédente / Suivante et « k sur N » de l'en-tête ; inactifs aux bornes. Pendant une modification, ils
 *  restent touchables pour afficher la phrase de blocage. */
function PostNav({ pos, locked, onMove }: { pos: ListPosition<number>; locked: boolean; onMove: (dir: Dir) => void }) {
  const { c } = useTheme()
  const hint = locked ? t('Enregistrez ou annulez la modification en cours pour changer de publication') : undefined
  const step = (dir: Dir) => {
    const edge = (dir === 'next' ? pos.next : pos.prev) == null
    const off = edge || locked
    return (
      <Pressable onPress={() => onMove(dir)} disabled={edge} accessibilityRole="button" accessibilityState={{ disabled: off }} accessibilityHint={hint}
        accessibilityLabel={dir === 'next' ? t('Publication suivante') : t('Publication précédente')} hitSlop={4}
        style={({ pressed }) => ({ width: 40, height: 44, alignItems: 'center', justifyContent: 'center', opacity: off ? 0.3 : pressed ? 0.6 : 1 })}>
        <Icon name={dir === 'next' ? 'right' : 'left'} size={22} color={c.text} />
      </Pressable>
    )
  }
  return (
    <Row gap={0}>
      {step('prev')}
      <Txt small muted>{t('{k} sur {n}', { k: pos.index + 1, n: pos.total })}</Txt>
      {step('next')}
    </Row>
  )
}
