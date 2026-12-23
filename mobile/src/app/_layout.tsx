import '../lib/demo'
import * as SplashScreen from 'expo-splash-screen'
import { useEffect, useState, Fragment, type ReactNode } from 'react'
import type { ErrorBoundaryProps } from 'expo-router'
import { installCrashHandler, onCrash, remember } from '../lib/crash'
import { initAnalytics } from '../lib/analytics'
import { ErrorScreen } from '../ui/ErrorScreen'
import { GestureHandlerRootView } from 'react-native-gesture-handler'
import { SafeAreaProvider } from 'react-native-safe-area-context'
import { SessionProvider } from '../lib/session'
import { CountersProvider } from '../lib/counters'
import { IdentityProvider } from '../lib/identity'
import { ShareProvider } from '../lib/share'
import { ThemeProvider, useTheme } from '../ui/theme'
import { GroupPhotoProvider } from '../apps/espace/sharing/GroupPhotoProvider'
import { WidgetsSync } from '../apps/espace/widgets'
import { DialogHost } from '../ui/dialog'
import { StepUpHost } from '../apps/espace/settings'
import { LaunchCover, launchDone } from '../ui/LaunchCover'
import { loadFonts } from '../ui/fonts'
import { AppearanceSync } from '../lib/appearance-sync'
import { Gate } from '../shell/Gate'

loadFonts()

SplashScreen.preventAutoHideAsync().catch(() => {})
installCrashHandler()
initAnalytics()

/** Erreur d'affichage : message lisible au lieu d'une fermeture. */
export function ErrorBoundary({ error, retry }: ErrorBoundaryProps) {
  useEffect(() => { remember(error); launchDone() }, [error])
  return <ThemeProvider><ErrorScreen message={error.message} stack={String(error.stack || '').split('\n').slice(0, 8).join('\n')} onRetry={retry} /></ThemeProvider>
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
                <WidgetsSync />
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
