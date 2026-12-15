// Page publique /vision, « Notre vision » (user story 62) : les réseaux que Chapote CM va ajouter, dans notre ordre de
// priorité, sans date promise. Même mise en page et mêmes pastilles que /fonctionnalites (apps/accueil/landing/features.css, avec
// les variables du site) ; apps/accueil/landing/vision.css n'ajoute que la liste.
// Données : GET /api/cm/vision (lignes publiques, modifiées seulement depuis l'administration, /admin/vision).
// PRÉ-RENDUE au build (src/prerender.tsx, scripts/prerender.mjs), qui ne peut pas appeler l'API : la page affiche
// d'abord son contenu de repli (core/apps/accueil/landing/vision.ts → VISION_DEPART, les lignes publiques de départ), puis les données de
// l'API dès qu'elle répond. API injoignable : le repli reste affiché.
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import LangSwitch from '../LangSwitch'
import { BrandMark } from '../../../ui/ui'
import { getVision } from '../../../lib/admin-public-api'
import { VISION_STATUT_LABEL, texteVision, visionDepart, type LigneVision, type VisionPublique, type VisionStatut } from '../../../core/apps/accueil/landing/vision.ts'
import { getLang, t } from '../../../lib/i18n'
import { localPath } from '../public-links'
import './landing.css'
import './features.css'
import './vision.css'

/** Teinte de la pastille de chaque état : celles de /fonctionnalites (apps/accueil/landing/features.css), « prévu » en couleur primaire. */
const PASTILLE: Record<VisionStatut, string> = {
  idea: 'fx-pas_prevu', planned: 'fx-prevu', in_progress: 'fx-developpement', done: 'fx-disponible', dropped: 'fx-impossible',
}

const jour = (iso: string | null) => iso
  ? new Date(iso).toLocaleDateString(getLang() === 'en' ? 'en-GB' : 'fr-FR', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'Europe/Paris' })
  : null

function Pastille({ s }: { s: VisionStatut }) {
  return <span className={`fx-chip ${PASTILLE[s]}`}><i aria-hidden="true" />{t(VISION_STATUT_LABEL[s])}</span>
}

function Reseau({ l }: { l: LigneVision }) {
  const lang = getLang()
  const champ = (c: 'detail' | 'audience' | 'competitors' | 'api_access') => texteVision(l, c, lang)
  const infos: [string, string | null][] = [
    [t('Audience'), champ('audience')],
    [t('Chez les autres outils'), champ('competitors')],
    [t('Côté plateforme'), champ('api_access')],
  ]
  return (
    <li className="vx-item">
      <span className="vx-rank" aria-hidden="true">{l.rank}</span>
      <div className="vx-main">
        <div className="vx-head">
          <h3><span className="sr-only">{t('Rang {n} :', { n: l.rank })} </span>{texteVision(l, 'network', lang)}</h3>
          <Pastille s={l.status} />
        </div>
        {champ('detail') && <p className="vx-detail">{champ('detail')}</p>}
        <dl className="vx-facts">
          {infos.filter(([, v]) => v).map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}
        </dl>
      </div>
    </li>
  )
}

export default function Vision() {
  const [data, setData] = useState<VisionPublique>(visionDepart)
  useEffect(() => {
    // Même titre que le pré-rendu (scripts/prerender.mjs → META).
    document.title = t('Notre vision : les réseaux qui arrivent sur Chapote CM')
    window.scrollTo(0, 0)
    let vivant = true
    getVision().then(d => { if (vivant && Array.isArray(d?.entries)) setData(d) }).catch(() => { /* le repli reste affiché */ })
    return () => { vivant = false }
  }, [])
  const date = jour(data.updated_at)

  return (
    <div className="lp fx vx">
      <a className="lp-skip" href="#contenu">{t('Aller au contenu')}</a>
      <header className="lp-top">
        <div className="lp-wrap lp-top-row">
          <Link to={localPath('/')} className="lp-brand" aria-label={t('Chapote CM, accueil')}><BrandMark size={32} /><span>Chapote CM</span></Link>
          <nav className="lp-nav fx-nav" aria-label={t('Sections')}>
            <Link to={localPath('/fonctionnalites')}>{t('Fonctionnalités')}</Link>
            <Link to={localPath('/vision')} aria-current="page">{t('Vision')}</Link>
          </nav>
          <Link to={localPath('/connexion')} className="lp-login">{t('Se connecter')}</Link>
          <LangSwitch />
        </div>
      </header>

      <main id="contenu">
        <section className="fx-hero" aria-labelledby="vx-titre">
          <div className="fx-wrap fx-hero-in">
            <div className="fx-hero-text">
              <p className="fx-kicker">{t('Notre vision')}</p>
              <h1 id="vx-titre">{t('Les réseaux qui arrivent')}</h1>
              <p className="fx-lead">{t('Chapote CM publie aujourd’hui sur YouTube, Instagram, Threads, Facebook, LinkedIn, TikTok et en podcast. Voici les réseaux que nous voulons ajouter ensuite : notre ordre de priorité, sans date promise. Il peut changer avec vos retours et les validations des plateformes.')}</p>
            </div>
            <div className="fx-hero-side">
              <p className="fx-view-note">{t('Notre ordre : d’abord l’audience et ce que les créateurs attendent, puis la facilité d’accès à l’API de chaque réseau.')}</p>
              <Link to={localPath('/fonctionnalites')} className="vx-link">{t('Ce qui est déjà disponible, réseau par réseau')} →</Link>
            </div>
          </div>
        </section>

        <section className="fx-wrap fx-block" aria-labelledby="vx-liste-titre">
          <h2 id="vx-liste-titre" className="sr-only">{t('Réseaux, par ordre de priorité')}</h2>
          <ul className="fx-legend" aria-label={t('Légende des états')}>
            {(['idea', 'planned', 'in_progress', 'done'] as const).map(s => <li key={s}><span className={`fx-dot ${PASTILLE[s]}`} aria-hidden="true" />{t(VISION_STATUT_LABEL[s])}</li>)}
          </ul>
          {data.entries.length
            ? <ol className="vx-list">{data.entries.map(l => <Reseau key={l.id} l={l} />)}</ol>
            : <p className="fx-sub">{t('Rien d’annoncé pour l’instant : revenez bientôt.')}</p>}
        </section>

        <section className="fx-wrap fx-block fx-end" aria-labelledby="vx-fin">
          <div className="fx-cta">
            <div>
              <h2 id="vx-fin">{t('Un réseau vous manque ?')}</h2>
              <p>{t('Dites-le-nous : vos retours décident de l’ordre de cette liste.')}</p>
            </div>
            <Link to={localPath('/avis')} className="lp-cta">{t('Donner mon avis')}</Link>
          </div>
          <p className="fx-sources">{date
            ? t('Audiences : ordres de grandeur publics. « Chez les autres outils » : relevé de 11 outils de programmation, détaillé sur la page Fonctionnalités. Mise à jour : {date}.', { date })
            : t('Audiences : ordres de grandeur publics. « Chez les autres outils » : relevé de 11 outils de programmation, détaillé sur la page Fonctionnalités.')}</p>
          <nav className="fx-foot" aria-label={t('Légal')}>
            <LangSwitch />
            <Link to={localPath('/')}>{t('Accueil')}</Link>
            <Link to={localPath('/fonctionnalites')}>{t('Fonctionnalités')}</Link>
            <Link to={localPath('/avis')}>{t('Donner mon avis')}</Link>
            <Link to={localPath('/privacy')}>{t('Confidentialité')}</Link>
            <Link to={localPath('/terms')}>{t('Conditions d’utilisation')}</Link>
            <Link to={localPath('/mentions-legales')}>{t('Mentions légales')}</Link>
          </nav>
        </section>
      </main>
    </div>
  )
}
