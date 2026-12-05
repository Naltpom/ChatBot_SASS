// Nouvelle version de l'app sur le store (code natif : nouveau module, permission…), que les mises à jour
// sans réinstaller (app-update.tsx) ne peuvent pas apporter. Logique et tests : store-update-logic.ts.
// - Vérifiée peu après l'ouverture, puis au retour dans l'app (une fois par heure au plus).
// - Bandeau « Une mise à jour est disponible » + « Télécharger » :
//   Android : téléchargement depuis Google Play sans quitter l'app, puis l'app s'installe et se rouvre seule.
//     Priorité 4 ou 5 dans la Play Console : mise à jour obligatoire (écran Google Play plein écran, pas de « Plus tard »).
//   iOS : la page de l'app sur l'App Store s'ouvre par-dessus l'app (Apple ne permet pas plus).
// - « Plus tard » : plus proposée pendant 24 h (sauf version encore plus récente).
// Ne fonctionne que sur une app installée depuis le store (piste de test interne comprise), pas dans Expo Go.
import AsyncStorage from '@react-native-async-storage/async-storage'
import * as Application from 'expo-application'
import Constants from 'expo-constants'
import { requireOptionalNativeModule } from 'expo'
import { useCallback, useEffect, useRef, useState } from 'react'
import { ActivityIndicator, AppState, Linking, Platform, Pressable, View } from 'react-native'
import { useSafeAreaInsets } from 'react-native-safe-area-context'
import type * as InAppUpdates from 'expo-in-app-updates'
import { useLegalBannerInset } from '../features/LegalBanner'
import { Button, Icon, Txt } from '../ui/kit'
import { radius, space, useTheme } from '../ui/theme'
import { t } from './i18n'
import { dueForCheck, iosAppStoreIdOf, isRequired, parseSnooze, shouldOffer, snoozeFor, storeUrl, type StoreInfo } from './store-update-logic'

const SNOOZE_KEY = 'cm.store-update-snooze'
const FIRST_CHECK_DELAY_MS = 3000

// Module natif absent (Expo Go, web, build antérieure) : tout est désactivé, sans erreur.
const native: typeof InAppUpdates | null =
  !__DEV__ && Platform.OS !== 'web' && requireOptionalNativeModule('ExpoInAppUpdates')
    // eslint-disable-next-line @typescript-eslint/no-require-imports -- chargé seulement quand le module natif est présent : un import statique planterait dans une build sans le module natif ExpoInAppUpdates
    ? (require('expo-in-app-updates') as typeof InAppUpdates)
    : null

export type StoreUpdateStep = 'idle' | 'starting' | 'downloading' | 'installing'

export interface StoreUpdate {
  visible: boolean
  required: boolean
  step: StoreUpdateStep
  /** Le téléchargement dans l'app a échoué et la page du store ne peut pas s'ouvrir (iOS sans identifiant App
   *  Store) : le bandeau dit de passer par le store soi-même. */
  manual: boolean
  download: () => Promise<void>
  later: () => void
}

/** Ouvre la page de l'app sur le store (secours si le téléchargement dans l'app échoue). false : pas d'adresse
 *  (iOS sans expo.extra.iosAppStoreId) : il faut le dire à la personne. */
function openStore(): boolean {
  const url = storeUrl(Platform.OS, Application.applicationId, iosAppStoreIdOf(Constants.expoConfig?.extra))
  if (url) Linking.openURL(url).catch(() => {})
  return !!url
}

export function useStoreUpdate(): StoreUpdate {
  const [info, setInfo] = useState<StoreInfo | null>(null)
  const [offer, setOffer] = useState(false)
  const [step, setStep] = useState<StoreUpdateStep>('idle')
  const [manual, setManual] = useState(false)
  const lastCheck = useRef(0)
  const busy = useRef(false)

  const check = useCallback(async (force = false) => {
    if (!native || busy.current || (!force && !dueForCheck(lastCheck.current, Date.now()))) return
    busy.current = true
    try {
      const found = await native.checkForUpdate()
      lastCheck.current = Date.now()
      const snooze = parseSnooze(await AsyncStorage.getItem(SNOOZE_KEY).catch(() => null))
      setInfo(found)
      setOffer(shouldOffer(found, snooze, Date.now()))
    } catch { /* hors ligne, ou app installée hors du store : on réessaiera */ } finally { busy.current = false }
  }, [])

  useEffect(() => {
    if (!native) return
    const first = setTimeout(() => { check(true) }, FIRST_CHECK_DELAY_MS)
    const app = AppState.addEventListener('change', s => { if (s === 'active') check() })
    const subs = [
      native.addUpdateListener('updateStart', () => setStep('downloading')),
      // Android : téléchargé, l'installation démarre d'elle-même et l'app se rouvre.
      native.addUpdateListener('updateDownloaded', () => setStep('installing')),
      native.addUpdateListener('updateCancelled', () => setStep('idle')),
      native.addUpdateListener('updateCompleted', () => { setStep('idle'); setOffer(false) }),
    ]
    return () => { clearTimeout(first); app.remove(); subs.forEach(off => off()) }
  }, [check])

  const download = useCallback(async () => {
    if (!native || !info) return
    setStep('starting')
    setManual(false)
    try {
      // Android : en arrière-plan (FLEXIBLE) pour garder l'app utilisable, plein écran si obligatoire.
      const immediate = isRequired(info) ? true : info.flexibleAllowed === false ? undefined : false
      const started = await native.startUpdate(immediate)
      if (!started) { setStep('idle'); setManual(!openStore()) }
      else if (Platform.OS === 'ios') setStep('idle') // la page App Store est ouverte, rien à suivre ensuite
    } catch {
      setStep('idle')
      setManual(!openStore())
    }
  }, [info])

  const later = useCallback(() => {
    if (!info || isRequired(info)) return
    setOffer(false)
    AsyncStorage.setItem(SNOOZE_KEY, JSON.stringify(snoozeFor(info, Date.now()))).catch(() => {})
  }, [info])

  return { visible: !!native && offer, required: isRequired(info), step, manual, download, later }
}

/** Bandeau en bas de l'écran (au-dessus de celui des conditions s'il est affiché). */
export function StoreUpdateBanner({ update }: { update: StoreUpdate }) {
  const { c } = useTheme()
  const insets = useSafeAreaInsets()
  const legal = useLegalBannerInset()
  if (!update.visible) return null
  const { step, required } = update
  const working = step !== 'idle'
  const sub = step === 'downloading' ? t('Téléchargement en cours… Vous pouvez continuer à utiliser l’app.')
    : step === 'installing' ? t('Installation : l’app va redémarrer toute seule.')
    : update.manual ? t('Ouvrez l’App Store, cherchez « Chapote CM » et touchez « Mettre à jour ».')
    : Platform.OS === 'android' ? t('Elle se télécharge sans quitter l’app, puis l’app redémarre toute seule.')
    : t('Mettez à jour depuis l’App Store, sans la chercher.')
  return (
    <View pointerEvents="box-none" style={{ position: 'absolute', left: 0, right: 0, bottom: insets.bottom + 72 + legal, paddingHorizontal: space.md, alignItems: 'center' }}>
      <View accessibilityRole="alert" style={{ width: '100%', maxWidth: 520, backgroundColor: c.surface, borderRadius: radius.lg, padding: space.md, gap: space.sm,
        borderWidth: 1, borderColor: c.border, shadowColor: '#000', shadowOpacity: 0.16, shadowRadius: 14, elevation: 8 }}>
        <View style={{ flexDirection: 'row', alignItems: 'flex-start', gap: space.sm }}>
          <View style={{ width: 36, height: 36, borderRadius: 18, backgroundColor: c.primary, alignItems: 'center', justifyContent: 'center' }}>
            {working ? <ActivityIndicator color={c.onPrimary} size="small" /> : <Icon name="download" size={18} color={c.onPrimary} />}
          </View>
          <View style={{ flex: 1, gap: 2 }}>
            <Txt bold accessibilityRole="header">{required ? t('Mise à jour nécessaire') : t('Une mise à jour est disponible')}</Txt>
            <Txt small muted>{sub}</Txt>
          </View>
          {!required && !working ? (
            <Pressable onPress={update.later} accessibilityRole="button" accessibilityLabel={t('Plus tard')} hitSlop={8} style={{ padding: 4 }}>
              <Icon name="close" size={18} color={c.muted} />
            </Pressable>
          ) : null}
        </View>
        {working ? null : (
          <View style={{ flexDirection: 'row', gap: space.sm }}>
            {!required ? <Button flex small title={t('Plus tard')} onPress={update.later} /> : null}
            <Button flex small kind="primary" icon="download" title={t('Télécharger')} onPress={update.download} />
          </View>
        )}
      </View>
    </View>
  )
}
