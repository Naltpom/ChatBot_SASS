// Accès à Clip Maker : sans l'app ouverte à la personne (`apps.clip` de la configuration), retour en arrière.
import { useEffect } from 'react'
import { useRouter } from 'expo-router'
import { useSession } from '../../lib/session'
import { launcherHas } from '../../core/apps.ts'

export function useClipAccess(): boolean {
  const router = useRouter()
  const { ready, config } = useSession()
  const open = launcherHas(config?.apps, 'clip')
  useEffect(() => {
    if (!ready || open) return
    if (router.canGoBack()) router.back()
    else router.replace('/')
  }, [ready, open]) // eslint-disable-line react-hooks/exhaustive-deps -- router omis : seul un changement de ready ou de open décide de quitter l'écran
  return open
}
