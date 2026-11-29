// La carte d'accueil en haut du Planning : UNE seule à la fois, pour que le calendrier reste sur le premier écran
// (empilées, elles le repoussaient trois écrans plus bas). Même règle que le site (cm/src/components/StartChecklist.tsx).
// Priorité : connecter un compte (écran vide du Planning) > Google Drive > clé d'accès > Bien démarrer.
import { useSession, useRole } from '../lib/session'
import { ProtectCard, useProtect } from './ProtectCard'
import { StartChecklist } from './StartChecklist'
import { StorageBanner } from './storage'
import { useSetupOrg } from './steps'

export function PlanningNudge() {
  const { spaces, accounts } = useSession()
  const { canAdmin } = useRole()
  const org = useSetupOrg()
  const sp = spaces.find(s => (s.org_id ?? null) === org)
  const drive = canAdmin && accounts.some(a => a.mine !== false) && sp?.storage?.state === 'missing'
  const protect = useProtect(!drive)
  if (drive) return <StorageBanner space={sp} />
  if (protect.needed === null) return null
  return protect.needed ? <ProtectCard onLater={protect.later} /> : <StartChecklist />
}
