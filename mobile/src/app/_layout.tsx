import '../lib/demo'
import AsyncStorage from '@react-native-async-storage/async-storage'
import { Stack, useRouter, useSegments } from 'expo-router'
import { getFocusedRouteNameFromRoute } from 'expo-router/react-navigation'
import * as SplashScreen from 'expo-splash-screen'
import { StatusBar } from 'expo-status-bar'
import * as SystemUI from 'expo-system-ui'
import { useEffect, useState, Fragment, type ReactNode } from 'react'
import type { ErrorBoundaryProps } from 'expo-router'
import { installCrashHandler, onCrash, remember } from '../lib/crash'
import { ecran, initAnalytics, screenName, setStaff } from '../lib/analytics'
import { ErrorScreen } from '../ui/ErrorScreen'
import { GestureHandlerRootView } from 'react-native-gesture-handler'
import { SafeAreaProvider } from 'react-native-safe-area-context'
import { SessionProvider, useSession } from '../lib/session'
import { CountersProvider } from '../lib/counters'
import { autoEnablePush, usePushRouting } from '../lib/push'
import { laterAt, storageHref } from '../features/storage/parts'
import { drivePromptHere, tabBackTitle } from '../lib/nav-logic'
import { IdentityProvider, useIdentity } from '../lib/identity'
import { ShareProvider, useSharedVideo } from '../lib/share'
import { launchUpdateChecked, UpdateBanner, useAppUpdate } from '../lib/app-update'
import { StoreUpdateBanner, useStoreUpdate } from '../lib/store-update'
import { ThemeProvider, useTheme } from '../ui/theme'
import { GroupPhotoProvider } from '../features/people/GroupPhotoProvider'
import { DialogHost } from '../ui/dialog'
import { StepUpHost } from '../features/admin/stepup'
import { LaunchCover, launchDone } from '../ui/LaunchCover'
import { loadFonts } from '../ui/fonts'
import { takeResume } from '../lib/app-icon'
import { useExplored } from '../lib/explore'
import { useNoAccount } from '../features/steps'
import { driveAlert, myDrawer } from '../core/socle/spaces.ts'
import { offerPasskey } from '../lib/passkey'
import { AppearanceSync } from '../lib/appearance-sync'
import { LegalBanner } from '../features/LegalBanner'
import { useLaunchWatch } from '../features/apps/prefs'
import { t } from '../lib/i18n'

loadFonts()

SplashScreen.preventAutoHideAsync().catch(() => {})
installCrashHandler()
initAnalytics()

/** Erreur d'affichage : message lisible au lieu d'une fermeture. */
export function ErrorBoundary({ error, retry }: ErrorBoundaryProps) {
  useEffect(() => { remember(error); launchDone() }, [error])
  return <ThemeProvider><ErrorScreen message={error.message} stack={String(error.stack || '').split('\n').slice(0, 8).join('\n')} onRetry={retry} /></ThemeProvider>
}

// L'écran de démarrage reste affiché le temps de vérifier une nouvelle version (4 s au plus).
const hideSplash = () => { launchUpdateChecked.then(launchDone).catch(launchDone) }

function Gate() {
  const { me, ready, spaces, launch } = useSession()
  // Bêta privée / maintenance (api/src/services/cm_launch.py) : l'app reste fermée, sauf pour le staff.
  const closed = me && (launch?.access === 'waitlist' || launch?.access === 'maintenance') ? launch.access : null
  const { c, dark } = useTheme()
  const segments = useSegments()
  // Mesure d'audience : un écran par changement de route (identifiants remplacés par :id), staff pas compté.
  const screen = screenName(segments as readonly string[])
  useEffect(() => { ecran(screen) }, [screen])
  useEffect(() => { setStaff(!!launch?.staff) }, [launch?.staff])
  // Inscription : informations et conditions (obligatoires), âge minimum (null = pas encore lues).
  const { identity } = useIdentity()
  const onboarded = identity ? identity.done : null
  const blocked = !!identity?.blocked_until
  const router = useRouter()
  // « Explorer d'abord » (écran Vos comptes) : sans compte connecté, on laisse regarder l'app.
  const explored = useExplored(me?.id)
  usePushRouting()
  const updateReady = useAppUpdate()
  // Nouvelle version sur le store : son bandeau passe avant celui des mises à jour sans réinstaller.
  const storeUpdate = useStoreUpdate()
  useEffect(() => { if (me?.id) autoEnablePush() }, [me?.id])
  // Drive à relier : écran « Connecter votre Google Drive » une fois par jour au plus, seulement pour un tiroir qui a
  // déjà un Drive et des comptes à moi (règle commune avec le site : src/core/socle/spaces.ts).
  const storageState = driveAlert(myDrawer(spaces))
  // Sans aucun compte (« Explorer d'abord ») : rien à réclamer, le Planning propose d'abord un compte.
  const noAccount = useNoAccount()
  useEffect(() => {
    // Seulement là où le Drive compte (lib/nav-logic.ts, même règle que le site) : jamais sur Réglages, Aide, Partage.
    if (!ready || !me || noAccount || closed || storageState !== 'missing' || !drivePromptHere(segments as readonly string[])) return
    laterAt().then(t => { if (Date.now() - t > 86_400_000) router.push(storageHref()) })
  }, [ready, me, storageState, noAccount, segments.join('/')]) // eslint-disable-line react-hooks/exhaustive-deps -- segments suivi par son chemin : un changement de paramètres seul ne relance pas l'effet ; closed suit me (une réouverture relit la session) ; router stable
  // Lien d'invitation ouvert avant la connexion : on y revient une fois connecté et inscrit.
  useEffect(() => {
    if (!ready || !me || !onboarded || closed || segments[0] === 'join') return
    AsyncStorage.getItem('cm.pending-join').then(t => { if (t) router.push({ pathname: '/join', params: { t } }) }).catch(() => {})
  }, [ready, me?.id, onboarded]) // eslint-disable-line react-hooks/exhaustive-deps -- me suivi par son id : une relecture de la session ne relance pas l'effet ; segments et closed lus sans relancer (ni changement de page ni réouverture) ; router stable
  // Juste après une connexion : proposer l'empreinte (une fois ; « Plus tard » = pas avant 30 jours).
  useEffect(() => {
    if (!ready || !me || !onboarded || closed) return
    const id = me.id, twofa = !!me.twofa_enabled
    const t = setTimeout(() => offerPasskey(id, () => router.push({ pathname: '/settings/security', params: { passkey: '1' } }), twofa), 1200)
    return () => clearTimeout(t)
  }, [ready, me?.id, onboarded]) // eslint-disable-line react-hooks/exhaustive-deps -- me suivi par son id : une relecture de la session ne relance pas l'effet ; closed lu sans relancer (une réouverture ne relance pas l'effet) ; router stable
  // Changement d'icône : si le téléphone a relancé l'app, on revient sur la page où l'on était (Réglages).
  useEffect(() => {
    if (!ready || !me || !onboarded || closed) return
    takeResume().then(path => { if (path) router.push(path as never) })
  }, [ready, me?.id, onboarded]) // eslint-disable-line react-hooks/exhaustive-deps -- me suivi par son id : une relecture de la session ne relance pas l'effet ; closed lu sans relancer (une réouverture ne relance pas l'effet) ; router stable
  // Vidéo partagée depuis la galerie : nouvelle publication avec ce fichier (une fois connecté).
  const shared = useSharedVideo()
  useEffect(() => {
    if (ready && me && !closed && shared.file && segments[0] !== 'new') router.push({ pathname: '/new', params: { shared: '1' } })
  }, [ready, me, shared.file]) // eslint-disable-line react-hooks/exhaustive-deps -- relancé par la session (connexion, relecture) ou un nouveau fichier partagé, pas par un changement de page ; closed suit me (une réouverture relit la session) ; router stable

  // Aucun compte, ni à moi ni partagé avec moi : écran d'accueil (sauf pages utiles pour en connecter un).
  const empty = !!me && spaces.length > 0 && spaces.every(s => !(s.accounts || 0))
  // Ouverture d'une autre app au lancement : seulement une fois la porte d'entrée passée.
  useLaunchWatch(segments as readonly string[], ready && !!me && onboarded === true && explored !== null && !blocked && !closed && !(empty && !explored))

  useEffect(() => { SystemUI.setBackgroundColorAsync(c.bg).catch(() => {}) }, [c.bg])
  useEffect(() => {
    if (!ready || (me && (onboarded === null || explored === null))) return
    if (me && blocked) { if (!['blocked', 'account'].includes(segments[0] as string)) router.replace('/blocked'); hideSplash(); return }
    // Maintenance : tout est fermé (même l'inscription). Retour automatique quand l'API rouvre.
    if (closed === 'maintenance') { if (segments[0] !== 'maintenance') router.replace('/maintenance'); hideSplash(); return }
    if (segments[0] === 'maintenance' && me && !closed) { router.replace('/'); hideSplash(); return }
    hideSplash()
    const onLogin = segments[0] === 'login'
    const isPublic = onLogin || segments[0] === 'reset-password' || segments[0] === 'join'
    const free = ['welcome', 'accounts', 'settings', 'people', 'reset-password', 'account', 'onboarding', 'oauth-return', 'setup', 'join']
    if (!me && !isPublic) router.replace('/login')
    else if (me && onboarded === false && !['onboarding', 'account', 'reset-password', 'oauth-return', 'setup', 'join'].includes(segments[0] as string)) router.replace('/onboarding')
    else if (me && onboarded === false) return
    // Liste d'attente (inscription faite) : l'écran de la bêta, et Mon compte (supprimer le compte).
    else if (closed === 'waitlist') { if (!['waitlist', 'account', 'reset-password'].includes(segments[0] as string)) router.replace('/waitlist') }
    else if (me && segments[0] === 'waitlist') router.replace('/')
    else if (me && empty && !explored && !free.includes(segments[0] as string)) router.replace('/welcome')
    else if (me && onLogin) router.replace('/')
  }, [me, ready, spaces, segments, router, onboarded, blocked, explored, closed, empty])

  return (
    <>
      <StatusBar style={dark ? 'light' : 'dark'} />
      <Stack screenOptions={{
        headerStyle: { backgroundColor: c.bg }, headerTintColor: c.primary, headerTitleStyle: { color: c.text },
        headerShadowVisible: false, contentStyle: { backgroundColor: c.bg }, headerBackButtonDisplayMode: 'minimal',
      }}>
        {/* Titre jamais affiché ici : c'est le libellé de la flèche des écrans posés sur l'onglet affiché. */}
        <Stack.Screen name="(tabs)" options={({ route }) => ({ headerShown: false, title: t(tabBackTitle(getFocusedRouteNameFromRoute(route))) })} />
        <Stack.Screen name="login" options={{ headerShown: false, animation: 'fade' }} />
        <Stack.Screen name="auth" options={{ headerShown: false }} />
        <Stack.Screen name="welcome" options={{ title: '', headerBackVisible: false, gestureEnabled: false }} />
        <Stack.Screen name="new" options={{ presentation: 'modal', title: t('Nouvelle publication') }} />
        <Stack.Screen name="post/[id]" options={{ presentation: 'modal', title: t('Publication') }} />
        <Stack.Screen name="video/[id]" options={{ title: t('Fiche vidéo') }} />
        <Stack.Screen name="asset/[id]" options={{ title: t('Vidéo de la bibliothèque') }} />
        <Stack.Screen name="accounts" options={{ title: t('Mes réseaux') }} />
        <Stack.Screen name="people" options={{ title: t('Partage') }} />
        <Stack.Screen name="videos" options={{ title: t('Vidéos') }} />
        <Stack.Screen name="settings/index" options={{ title: t('Réglages') }} />
        <Stack.Screen name="settings/preferences" options={{ title: t('Préférences') }} />
        <Stack.Screen name="settings/notifications" options={{ title: t('Notifications') }} />
        <Stack.Screen name="settings/security" options={{ title: t('Sécurité et connexion') }} />
        <Stack.Screen name="settings/help" options={{ title: t('Aide et avis') }} />
        <Stack.Screen name="settings/apps" options={{ title: t('Apps') }} />
        <Stack.Screen name="settings/ai" options={{ title: t('IA & MCP') }} />
        <Stack.Screen name="portal" options={{ title: '' }} />
        <Stack.Screen name="chain/[id]" options={{ title: t('Automatisation') }} />
        <Stack.Screen name="chain/edit" options={{ title: t('Automatisation') }} />
        <Stack.Screen name="activity" options={{ title: t('Activité') }} />
        <Stack.Screen name="account" options={{ title: t('Mon compte') }} />
        <Stack.Screen name="storage" options={{ title: t('Stockage') }} />
        <Stack.Screen name="reset-password" options={{ title: t('Mot de passe') }} />
        <Stack.Screen name="oauth-return" options={{ title: t('Connexion du compte'), presentation: 'modal' }} />
        <Stack.Screen name="onboarding" options={{ title: '', headerBackVisible: false, gestureEnabled: false }} />
        <Stack.Screen name="blocked" options={{ headerShown: false, gestureEnabled: false }} />
        <Stack.Screen name="whats-new" options={{ title: t('Quoi de neuf') }} />
        <Stack.Screen name="waitlist" options={{ headerShown: false, gestureEnabled: false }} />
        <Stack.Screen name="maintenance" options={{ headerShown: false, gestureEnabled: false, animation: 'fade' }} />
        <Stack.Screen name="admin/index" options={{ title: t('Administration') }} />
        <Stack.Screen name="admin/stories" options={{ title: t('User stories') }} />
        <Stack.Screen name="admin/story/[id]" options={{ title: t('User story') }} />
        <Stack.Screen name="admin/news" options={{ title: t('Nouveautés') }} />
        <Stack.Screen name="admin/users" options={{ title: t('Utilisateurs') }} />
        <Stack.Screen name="admin/diffusion" options={{ title: t('Diffusion par plateforme') }} />
        <Stack.Screen name="admin/notifications" options={{ title: t('Niveaux des notifications') }} />
        <Stack.Screen name="admin/legal" options={{ title: t('Textes légaux') }} />
        <Stack.Screen name="admin/rgpd" options={{ title: t('RGPD') }} />
      </Stack>
      <LegalBanner />
      <StoreUpdateBanner update={storeUpdate} />
      <UpdateBanner visible={updateReady && !storeUpdate.visible} />
    </>
  )
}

/** Autre langue choisie : tous les écrans se réaffichent dans la nouvelle langue. */
function ByLanguage({ children }: { children: ReactNode }) {
  const { lang } = useTheme()
  return <Fragment key={lang}>{children}</Fragment>
}

export default function RootLayout() {
  const [fatal, setFatal] = useState<{ message: string; stack?: string } | null>(null)
  useEffect(() => onCrash(e => { launchDone(); setFatal(e) }), [])
  if (fatal) return <ThemeProvider><ErrorScreen message={fatal.message} stack={fatal.stack} onRetry={() => setFatal(null)} /></ThemeProvider>
  return (
    <GestureHandlerRootView style={{ flex: 1 }}>
      <SafeAreaProvider>
        <ThemeProvider>
          <ShareProvider>
            <SessionProvider>
              <CountersProvider>
                <AppearanceSync />
                <IdentityProvider>
                  <GroupPhotoProvider>
                    <ByLanguage>
                      <Gate />
                      <DialogHost />
                      <StepUpHost />
                    </ByLanguage>
                  </GroupPhotoProvider>
                </IdentityProvider>
              </CountersProvider>
            </SessionProvider>
          </ShareProvider>
          <LaunchCover />
        </ThemeProvider>
      </SafeAreaProvider>
    </GestureHandlerRootView>
  )
}
