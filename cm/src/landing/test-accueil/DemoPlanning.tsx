import { PlatformLogo } from '../../components/PlatformLogo'
import type { Reseau } from '../../core/fonctionnalites.ts'
import { locale, t } from '../../i18n'
import { libelleProgramme, type EtatDemo } from './fonctions-logic.ts'
import './demo-planning.css'

const JOURS = Array.from({ length: 7 }, (_, i) => new Date(2026, 11, 7 + i))
const JEUDI = 3
const PROGRAMME = new Date(2026, 11, 10, 18, 23)
/** Publications déjà au planning cette semaine, par jour : la vidéo glissée arrive dans une semaine qui vit. */
const DEJA: Partial<Record<number, Reseau[]>> = { 0: ['instagram', 'tiktok'], 2: ['youtube'], 5: ['instagram', 'threads', 'facebook'] }
const CIBLES: Reseau[] = ['instagram', 'tiktok', 'youtube']

function Carte({ reseaux, className = 'ta-fn-carte' }: { reseaux: Reseau[]; className?: string }) {
  return (
    <span className={className}>
      <span className="ta-fn-vig" />
      <span className="ta-fn-logos">{reseaux.map(p => <PlatformLogo key={p} platform={p} size={10} />)}</span>
    </span>
  )
}

function Curseur() {
  return (
    <svg className="ta-fn-curseur" viewBox="0 0 16 20" width="16" height="20">
      <path d="M1.5 1.5v15l4-3.6 2.6 5.6 2.6-1.2-2.6-5.5h5.4z" />
    </svg>
  )
}

function Coche() {
  return (
    <svg className="ta-fn-coche" viewBox="0 0 20 20" width="14" height="14">
      <circle cx="10" cy="10" r="10" />
      <path d="M5.6 10.3l3 3 5.8-6.2" pathLength={1} />
    </svg>
  )
}

export default function DemoPlanning({ etat }: { etat: EtatDemo }) {
  const langue = locale()
  return (
    <div className="ta-fn-pl" data-etat={etat}>
      <div className="ta-fn-tete">
        <b>{t('Planning')}</b>
        <span className="ta-fn-seg"><span>{t('Jour')}</span><span className="ta-fn-seg-on">{t('Semaine')}</span><span>{t('Mois')}</span></span>
      </div>
      <div className="ta-fn-semaine">
        {JOURS.map((d, i) => (
          <div key={d.getDate()} className={i === JEUDI ? 'ta-fn-jour ta-fn-cible' : 'ta-fn-jour'}>
            <span className="ta-fn-jour-h">
              <span>{d.toLocaleDateString(langue, { weekday: 'short' })}</span>
              <b>{d.toLocaleDateString(langue, { day: 'numeric' })}</b>
            </span>
            {DEJA[i] && <Carte reseaux={DEJA[i]} />}
            {i === JEUDI && (
              <span className="ta-fn-glisse">
                <Carte reseaux={CIBLES} className="ta-fn-carte ta-fn-carte-neuve" />
                <Curseur />
              </span>
            )}
          </div>
        ))}
      </div>
      <p className="ta-fn-ok"><span>{t('Programmée')}</span><Coche /><span>{libelleProgramme(PROGRAMME, langue)}</span></p>
    </div>
  )
}
