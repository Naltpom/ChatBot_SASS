// Accès à Clip Maker : sans l'app ouverte à la personne (`apps.clip` de la configuration), retour en arrière.
// Seulement sur l'écran affiché : l'onglet Clip reste monté en arrière-plan, et son retour, sans historique d'onglets,
// fermerait l'écran posé par-dessus.
import { useEffect } from 'react'
import { useIsFocused, useRouter } from 'expo-router'
import { useSession } from '../../../lib/session'
import { launcherHas } from '../../../core/socle/apps.ts'

export function useClipAccess(): boolean {
  const router = useRouter()
  const focused = useIsFocused()
  const { ready, config } = useSession()
  const open = launcherHas(config?.apps, 'clip')
  useEffect(() => {
    if (!ready || open || !focused) return
    if (router.canGoBack()) router.back()
    else router.replace('/')
  }, [ready, open, focused]) // eslint-disable-line react-hooks/exhaustive-deps -- router omis : seul un changement de ready, de open ou du focus décide de quitter l'écran
  return open
}
