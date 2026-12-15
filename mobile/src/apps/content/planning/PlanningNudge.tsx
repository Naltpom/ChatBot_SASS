// La carte d'accueil en haut du Planning : UNE seule à la fois, pour que le calendrier reste sur le premier écran
// (empilées, elles le repoussaient trois écrans plus bas). Même règle que le site (cm/src/apps/content/planning/StartChecklist.tsx).
// Priorité : connecter un compte (écran vide du Planning) > stockage plein ou Drive à relier > clé d'accès > Bien démarrer.
import { useSession } from '../../../lib/session'
import { driveAlert, myDrawer } from '../../../core/socle/spaces.ts'
import { ProtectCard, useProtect } from '../../espace/settings'
import { StartChecklist } from './StartChecklist'
import { StorageBanner } from '../../espace/settings'

export function PlanningNudge() {
  const { spaces, accounts } = useSession()
  // Mon stockage seulement, si j'ai des comptes à moi (les comptes partagés utilisent celui de leur propriétaire).
  // « Drive à relier » ne vient que d'un tiroir qui a déjà un Drive (driveAlert) ; presque plein reste sur l'écran
  // Stockage : la rotation libère la place toute seule.
  const sp = myDrawer(spaces)
  const alert = driveAlert(sp)
  const storage = accounts.some(a => a.mine !== false) && (alert === 'missing' || alert === 'full')
  const protect = useProtect(!storage)
  if (storage) return <StorageBanner space={sp} />
  if (protect.needed === null) return null
  return protect.needed ? <ProtectCard onLater={protect.later} /> : <StartChecklist />
}
