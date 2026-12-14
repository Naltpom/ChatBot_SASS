import { Outlet } from 'react-router-dom'
import { AdminGate } from '../../../pages/admin/shared'

/** Clip Maker : cadre de l'administration et re-vérification par le second facteur quand l'API de Proto Cut la
 *  demande, comme dans l'administration. */
export default function ClipFrame() {
  return <AdminGate><div className="admin"><Outlet /></div></AdminGate>
}
