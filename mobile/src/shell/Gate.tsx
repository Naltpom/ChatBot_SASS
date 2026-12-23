import AsyncStorage from '@react-native-async-storage/async-storage'
import { Stack, useRouter, useSegments } from 'expo-router'
import { getFocusedRouteNameFromRoute } from 'expo-router/react-navigation'
import { StatusBar } from 'expo-status-bar'
import * as SystemUI from 'expo-system-ui'
import { useEffect } from 'react'
import { ecran, screenName, setStaff } from '../lib/analytics'
import { useSession } from '../lib/session'
import { autoEnablePush, usePushRouting } from '../lib/push'
import { laterAt, storageHref } from '../apps/espace/settings/storage-parts'
import { drivePromptHere, tabBackTitle } from '../lib/nav-logic'
import { useIdentity } from '../lib/identity'
import { useSharedVideo } from '../lib/share'
import { launchUpdateChecked, UpdateBanner, useAppUpdate } from '../lib/app-update'
import { StoreUpdateBanner, useStoreUpdate } from '../lib/store-update'
import { useTheme } from '../ui/theme'
import { launchDone } from '../ui/LaunchCover'
import { takeResume } from '../lib/app-icon'
import { useExplored } from '../lib/explore'
import { useNoAccount } from '../lib/own-accounts'
import { driveAlert, myDrawer } from '../core/socle/spaces.ts'
import { offerPasskey } from '../lib/passkey'
import { LegalBanner } from '../apps/espace/settings/LegalBanner'
import { NewsPrompt } from '../apps/espace/news/NewsPrompt'
import { useLaunchWatch } from '../lib/apps-prefs'
import { t } from '../lib/i18n'
import { APPS } from '../apps/index.ts'
import '../apps/parts'

// L'écran de démarrage reste affiché le temps de vérifier une nouvelle version (4 s au plus).
const hideSplash = () => { launchUpdateChecked.then(launchDone).catch(launchDone) }

export function Gate() {
  const { me, ready, spaces, launch } = useSession()
  // Bêta privée / maintenance (api/src/cm/core/launch.py) : l'app reste fermée, sauf pour le staff.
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
  const inside = ready && !!me && onboarded === true && explored !== null && !blocked && !closed && !(empty && !explored)
  // Ouverture d'une autre app au lancement : seulement une fois la porte d'entrée passée.
  useLaunchWatch(segments as readonly string[], inside)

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
        <Stack.Screen name="portal" options={{ title: '' }} />
        <Stack.Screen name="reset-password" options={{ title: t('Mot de passe') }} />
        <Stack.Screen name="oauth-return" options={{ title: t('Connexion du compte'), presentation: 'modal' }} />
        <Stack.Screen name="onboarding" options={{ title: '', headerBackVisible: false, gestureEnabled: false }} />
        <Stack.Screen name="blocked" options={{ headerShown: false, gestureEnabled: false }} />
        <Stack.Screen name="waitlist" options={{ headerShown: false, gestureEnabled: false }} />
        <Stack.Screen name="maintenance" options={{ headerShown: false, gestureEnabled: false, animation: 'fade' }} />
        {APPS.flatMap(app => app.screens).map(({ name, options }) => (
          <Stack.Screen key={name} name={name} options={{ ...options, ...(options.title ? { title: t(options.title) } : {}) }} />
        ))}
      </Stack>
      <LegalBanner />
      <StoreUpdateBanner update={storeUpdate} />
      <UpdateBanner visible={updateReady && !storeUpdate.visible} />
      <NewsPrompt ready={inside} />
    </>
  )
}
