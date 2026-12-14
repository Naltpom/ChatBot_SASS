// Administration → Chain Maker : briques (/admin/chain) et plans (/admin/chain/plans), deux onglets de la même
// rubrique. Réservé aux superadmins comme toute l'administration (AdminLayout : « Page introuvable » sinon).
import { useNavigate } from 'react-router-dom'
import { Seg } from '../../components/ui'
import { t } from '../../lib/i18n'
import ChainBricks from './ChainBricks'
import ChainPlans from './ChainPlans'
import { AdminHead } from './shared'

export default function AdminChain({ tab = 'bricks' }: { tab?: 'bricks' | 'plans' }) {
  const nav = useNavigate()
  return (
    <div className="col" style={{ gap: 18 }}>
      <AdminHead title={t('Chain Maker : briques et plans')}>
        {t('Le droit d’une brique : exception de la personne, puis coupure pour tous, puis son plan, puis activation pour tous, puis règle automatique.')}
      </AdminHead>
      <Seg label={t('Vue')} value={tab} onChange={v => nav(v === 'plans' ? '/admin/chain/plans' : '/admin/chain')}
           options={[['bricks', t('Briques')], ['plans', t('Plans')]]} />
      {tab === 'plans' ? <ChainPlans /> : <ChainBricks />}
    </div>
  )
}
