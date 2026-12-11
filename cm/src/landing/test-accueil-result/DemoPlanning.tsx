import { PlatformLogo } from '../../components/PlatformLogo'
import type { Platform } from '../../core/platforms.ts'
import { locale, t } from '../../i18n'
import { libelleProgramme, type EtatDemo } from '../test-accueil/fonctions-logic.ts'
import './demo-planning.css'

const JOURS = Array.from({ length: 7 }, (_, i) => new Date(2026, 11, 7 + i))
const JEUDI = 3
const PROGRAMME = new Date(2026, 11, 10, 18, 23)
/** Publications déjà au planning cette semaine, par jour : la vidéo glissée arrive dans une semaine qui vit. Seulement
 *  des réseaux qui reçoivent déjà les publications d'un client. */
const DEJA: Partial<Record<number, Platform[]>> = { 0: ['youtube', 'linkedin'], 2: ['podcast'], 5: ['youtube', 'tiktok'] }
const CIBLES: Platform[] = ['youtube', 'linkedin', 'tiktok']

function Carte({ reseaux, className = 'tr-fn-carte' }: { reseaux: Platform[]; className?: string }) {
  return (
    <span className={className}>
      <span className="tr-fn-vig" />
      <span className="tr-fn-logos">{reseaux.map(p => <PlatformLogo key={p} platform={p} size={14} />)}</span>
    </span>
  )
}

function Curseur() {
  return (
    <svg className="tr-fn-curseur" viewBox="0 0 16 20" width="16" height="20">
      <path d="M1.5 1.5v15l4-3.6 2.6 5.6 2.6-1.2-2.6-5.5h5.4z" />
    </svg>
  )
}

function Coche() {
  return (
    <svg className="tr-fn-coche" viewBox="0 0 20 20" width="14" height="14">
      <circle cx="10" cy="10" r="10" />
      <path d="M5.6 10.3l3 3 5.8-6.2" pathLength={1} />
    </svg>
  )
}

export default function DemoPlanning({ etat }: { etat: EtatDemo }) {
  const langue = locale()
  return (
    <div className="tr-fn-pl" data-etat={etat}>
      <div className="tr-fn-tete">
        <b>{t('Planning')}</b>
        <span className="tr-fn-seg"><span>{t('Jour')}</span><span className="tr-fn-seg-on">{t('Semaine')}</span><span>{t('Mois')}</span></span>
      </div>
      <div className="tr-fn-semaine">
        {JOURS.map((d, i) => (
          <div key={d.getDate()} className={i === JEUDI ? 'tr-fn-jour tr-fn-cible' : 'tr-fn-jour'}>
            <span className="tr-fn-jour-h">
              <span>{d.toLocaleDateString(langue, { weekday: 'short' })}</span>
              <b>{d.toLocaleDateString(langue, { day: 'numeric' })}</b>
            </span>
            {DEJA[i] && <Carte reseaux={DEJA[i]} />}
            {i === JEUDI && (
              <span className="tr-fn-glisse">
                <Carte reseaux={CIBLES} className="tr-fn-carte tr-fn-carte-neuve" />
                <Curseur />
              </span>
            )}
          </div>
        ))}
      </div>
      <p className="tr-fn-ok"><span>{t('Programmée')}</span><Coche /><span>{libelleProgramme(PROGRAMME, langue)}</span></p>
    </div>
  )
}
