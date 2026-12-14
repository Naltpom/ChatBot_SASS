// Page publique /types-de-publication : chaque type de publication, sa description, les plateformes qui l'acceptent et
// leurs conditions, tirés de core/apps/content/composer/post-kinds.ts (post-types-logic.ts). Mise en page et classes de
// /connecteur-mcp et /fonctionnalites. PRÉ-RENDUE au build (src/prerender.tsx, scripts/prerender.mjs).
import { useEffect } from 'react'
import { Link } from 'react-router-dom'
import LangSwitch from '../components/LangSwitch'
import { BrandMark } from '../components/ui'
import { PlatformLogo } from '../components/PlatformLogo'
import { BY_ACCOUNT, type RuleFormat } from '../core/apps/content/composer/post-kinds.ts'
import { num } from '../format'
import { t } from '../i18n/index.ts'
import { localPath } from '../public-links'
import { kindSections, uploadLines, type KindSection, type RuleLine } from './post-types-logic'
import '../landing.css'
import '../features.css'
import '../vision.css'
import '../post-types.css'

const FORMAT: RuleFormat = { t, num }

function Rules({ rules }: { rules: RuleLine[] }) {
  return (
    <ul className="tp-rules">
      {rules.map(r => (
        <li key={r.text}>{r.text}{r.byAccount && <span className="tp-account">{t(BY_ACCOUNT)}</span>}</li>
      ))}
    </ul>
  )
}

function Kind({ s }: { s: KindSection }) {
  return (
    <section id={s.kind} className="fx-wrap fx-block tp-kind" aria-labelledby={`tp-${s.kind}-titre`}>
      <h2 id={`tp-${s.kind}-titre`}>{t(s.label)}</h2>
      <p className="fx-sub">{t(s.description)}</p>
      <ul className="tp-platforms">
        {s.platforms.map(p => (
          <li key={p.platform} className="fx-card">
            <h3 className="tp-platform"><PlatformLogo platform={p.platform} size={20} />{p.label}</h3>
            <Rules rules={p.rules} />
          </li>
        ))}
      </ul>
    </section>
  )
}

/** Défilement au chargement : la section de l'ancre (`#carousel`), sinon le haut de la page. */
function scrollToHash() {
  const target = window.location.hash ? document.querySelector(`#${CSS.escape(window.location.hash.slice(1))}`) : null
  if (target) target.scrollIntoView()
  else window.scrollTo(0, 0)
}

export default function PostTypes() {
  useEffect(() => {
    // Même titre que le pré-rendu (scripts/prerender.mjs → META).
    document.title = t('Types de publication de Chapote CM : formats, durées et tailles par réseau')
    scrollToHash()
  }, [])
  const sections = kindSections(FORMAT)

  return (
    <div className="lp fx vx">
      <a className="lp-skip" href="#contenu">{t('Aller au contenu')}</a>
      <header className="lp-top">
        <div className="lp-wrap lp-top-row">
          <Link to={localPath('/')} className="lp-brand" aria-label={t('Chapote CM, accueil')}><BrandMark size={32} /><span>Chapote CM</span></Link>
          <nav className="lp-nav fx-nav" aria-label={t('Sections')}>
            <Link to={localPath('/fonctionnalites')}>{t('Fonctionnalités')}</Link>
            <Link to={localPath('/vision')}>{t('Vision')}</Link>
          </nav>
          <Link to={localPath('/connexion')} className="lp-login">{t('Se connecter')}</Link>
          <LangSwitch />
        </div>
      </header>

      <main id="contenu">
        <section className="fx-hero" aria-labelledby="tp-titre">
          <div className="fx-wrap fx-hero-in">
            <div className="fx-hero-text">
              <p className="fx-kicker">{t('Types de publication')}</p>
              <h1 id="tp-titre">{t('Ce que vous pouvez publier, réseau par réseau')}</h1>
              <p className="fx-lead">{t('Vidéo, image, texte, carrousel, story, son, sondage, texte long, fil de posts, document : pour chaque type, les réseaux qui l’acceptent et leurs conditions (formats, durée, taille, nombre d’éléments). Ce sont les règles que Chapote CM vérifie avant d’envoyer une publication.')}</p>
            </div>
            <div className="fx-hero-side">
              <p className="fx-view-note">{t('Les règles valent quand le réseau est ouvert sur votre compte : ce qui est disponible aujourd’hui (validation de Meta, audit de TikTok) est sur la page Fonctionnalités.')}</p>
              <Link to={localPath('/fonctionnalites')} className="vx-link">{t('Voir ce qui est disponible aujourd’hui')} →</Link>
              <span className="fx-view-note">{t('Pour tout fichier envoyé à Chapote CM')}</span>
              <Rules rules={uploadLines(FORMAT)} />
            </div>
          </div>
        </section>

        <nav className="fx-wrap fx-block" aria-label={t('Types de publication')}>
          <ul className="tp-toc">
            {sections.map(s => <li key={s.kind}><a href={`#${s.kind}`}>{t(s.label)}</a></li>)}
          </ul>
        </nav>

        {sections.map(s => <Kind key={s.kind} s={s} />)}

        <section className="fx-wrap fx-block fx-end" aria-labelledby="tp-fin">
          <div className="fx-cta">
            <div>
              <h2 id="tp-fin">{t('Un seul envoi, chaque réseau dans son format')}</h2>
              <p>{t('Dans le formulaire « Nouvelle publication », le (i) de chaque type rappelle ces règles et montre lesquels de vos comptes peuvent le recevoir.')}</p>
            </div>
            <Link to={localPath('/inscription')} className="lp-cta">{t('Créer mon compte')}</Link>
          </div>
          <nav className="fx-foot" aria-label={t('Légal')}>
            <LangSwitch />
            <Link to={localPath('/')}>{t('Accueil')}</Link>
            <Link to={localPath('/fonctionnalites')}>{t('Fonctionnalités')}</Link>
            <Link to={localPath('/vision')}>{t('Notre vision')}</Link>
            <Link to={localPath('/connecteur-mcp')}>{t('Connecteur MCP pour assistants IA')}</Link>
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
