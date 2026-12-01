// La carte d'accueil en haut du Planning : UNE seule à la fois, pour que le calendrier reste sur le premier écran
// (empilées, elles le repoussaient trois écrans plus bas). Même règle que le site (cm/src/components/StartChecklist.tsx).
// Priorité : connecter un compte (écran vide du Planning) > Google Drive > clé d'accès > Bien démarrer.
import { useSession } from '../lib/session'
import { driveAlert, homeSpace } from '../core/spaces.ts'
import { ProtectCard, useProtect } from './ProtectCard'
import { StartChecklist } from './StartChecklist'
import { StorageBanner } from './storage'

export function PlanningNudge() {
  const { spaces, accounts } = useSession()
  // Mon Drive manquant, seulement si j'ai des comptes à moi (les comptes partagés utilisent le Drive de leur propriétaire).
  const sp = homeSpace(spaces)
  const drive = accounts.some(a => a.mine !== false) && driveAlert(sp) === 'missing'
  const protect = useProtect(!drive)
  if (drive) return <StorageBanner space={sp} />
  if (protect.needed === null) return null
  return protect.needed ? <ProtectCard onLater={protect.later} /> : <StartChecklist />
}
