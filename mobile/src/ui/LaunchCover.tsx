// Page de chargement aux couleurs choisies (orange, bleu océan, vert forêt ; clair ou sombre). L'écran natif
// d'Android (figé dans la version installée) laisse la place à celle-ci dès que la couleur est connue ; elle
// reste jusqu'à ce que l'app soit prête, puis disparaît en fondu.
import * as SplashScreen from 'expo-splash-screen'
import { useEffect, useState } from 'react'
import { StyleSheet } from 'react-native'
import Animated, {
  cancelAnimation, Easing, interpolate, ReduceMotion, useAnimatedStyle, useSharedValue, withRepeat, withSequence, withTiming,
} from 'react-native-reanimated'
import { scheduleOnRN } from 'react-native-worklets'
import { Logo } from './Logo'
import { useTheme } from './theme'
import { t } from '../lib/i18n'

let done = false
const listeners = new Set<() => void>()
/** L'app est prête : la page de chargement s'efface. */
export function launchDone() {
  if (done) return
  done = true
  listeners.forEach(l => l())
  SplashScreen.hideAsync().catch(() => {})      // au cas où l'écran natif serait encore là
}

export function LaunchCover() {
  const { c, loaded } = useTheme()
  const [gone, setGone] = useState(done)
  const fade = useSharedValue(1)
  const pulse = useSharedValue(0)
  const coverStyle = useAnimatedStyle(() => ({ opacity: fade.get() }))
  const logoStyle = useAnimatedStyle(() => ({ transform: [{ scale: interpolate(pulse.get(), [0, 1], [1, 1.05]) }] }))
  // Couleur connue : l'écran natif part, on prend le relais.
  useEffect(() => { if (loaded) SplashScreen.hideAsync().catch(() => {}) }, [loaded])
  useEffect(() => {
    const half = { duration: 700, easing: Easing.inOut(Easing.quad), reduceMotion: ReduceMotion.Never }
    pulse.set(withRepeat(withSequence(ReduceMotion.Never, withTiming(1, half), withTiming(0, half)), -1, false, undefined, ReduceMotion.Never))
    const out = () => fade.set(withTiming(0, { duration: 260, easing: Easing.out(Easing.quad), reduceMotion: ReduceMotion.Never }, () => {
      cancelAnimation(pulse)
      scheduleOnRN(setGone, true)
    }))
    if (done) out()
    listeners.add(out)
    return () => { cancelAnimation(pulse); cancelAnimation(fade); listeners.delete(out) }
  }, [fade, pulse])
  if (gone || !loaded) return null
  return (
    <Animated.View pointerEvents="none" accessibilityLabel={t('Chargement de Chapote CM')}
      style={[StyleSheet.absoluteFill, { backgroundColor: c.bg, alignItems: 'center', justifyContent: 'center' }, coverStyle]}>
      <Animated.View style={logoStyle}>
        <Logo size={96} bg={c.logo} />
      </Animated.View>
    </Animated.View>
  )
}
