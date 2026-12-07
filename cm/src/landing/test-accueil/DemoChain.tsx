import { AppMark } from '../../components/Launcher'
import { APPS } from '../../core/apps.ts'
import { locale, t } from '../../i18n'
import type { EtatDemo } from './fonctions-logic.ts'
import './demo-chain.css'

const PALIER = 10_000
const PARTAGES = 100

export default function DemoChain({ etat }: { etat: EtatDemo }) {
  const nombre = new Intl.NumberFormat(locale())
  const alerte = t('Ta vidéo décolle')
  const noeuds: [string, string][] = [
    [t('Quand'), t('{n} vues en {h} h', { n: nombre.format(PALIER), h: 24 })],
    [t('Et si'), t('partages ≥ {n}', { n: nombre.format(PARTAGES) })],
    [t('Alors faire'), t('Me prévenir')],
  ]
  return (
    <div className="ta-fn-ch" data-etat={etat}>
      <div className="ta-fn-tete">
        <b>{t('Vidéo qui décolle')}</b>
        <span className="ta-fn-etat"><span className="ta-fn-active">{t('Active')}</span><span className="ta-fn-switch" /></span>
      </div>
      <ol className="ta-fn-noeuds">
        {noeuds.map(([bloc, resume]) => (
          <li key={bloc} className="ta-fn-noeud"><small>{bloc}</small><span>{resume}</span></li>
        ))}
      </ol>
      <div className="ta-fn-push">
        <AppMark id="chain" size={22} />
        <span className="ta-fn-push-txt">
          <span className="ta-fn-push-h"><b>{alerte}</b><small>{APPS.chain.name} · {t('maintenant')}</small></span>
          <span>{t('« {titre} » a {n} vues dans ses 24 premières heures.', { titre: t('Live du dimanche'), n: nombre.format(PALIER) })}</span>
        </span>
      </div>
    </div>
  )
}
