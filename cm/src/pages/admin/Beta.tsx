// Administration → Bêta et lancement (/admin/beta) : la page elle-même est pages/BetaAdmin.tsx ; ici, seulement
// la même présentation que les autres rubriques (dans la coque /admin, lien « ‹ Administration » au-dessus).
import BetaAdmin from '../BetaAdmin'
import { BackToAdmin } from './shared'

export default function AdminBeta() {
  return (
    <>
      <BackToAdmin />
      <BetaAdmin />
    </>
  )
}
