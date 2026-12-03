// Administration → Utilisateurs → Liste d'attente (/admin/utilisateurs/attente ; /admin/beta y renvoie) : la page
// elle-même est pages/BetaAdmin.tsx, montrée dans l'onglet de la rubrique Utilisateurs (Users.tsx).
import AdminUsersPage from './Users'

export default function AdminBeta() {
  return <AdminUsersPage tab="waitlist" />
}
