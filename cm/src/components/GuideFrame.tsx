// Cadre des guides et des pages « alternative » : en-tête avec le lien vers l'autre langue, fil d'Ariane, contenu,
// appel à l'inscription (bouton de la page d'accueil) et pied de page des pages publiques.
import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { BrandMark } from './ui'
import LegalFooter from './LegalFooter'
import Inscription from '../landing/accueil/Inscription'
import { t, type Lang } from '../i18n'
import { localPath } from '../public-links'
import '../landing/accueil/accueil.css'
import '../guides/guides.css'

/** Nom de chaque langue dans cette langue : le lien se lit par qui parle la langue de la page visée. */
const LANG_NAME: Record<Lang, string> = { fr: 'Français', en: 'English' }

export default function GuideFrame({ crumbs, other, children }: {
  /** Fil d'Ariane ; le dernier élément est la page affichée. */
  crumbs: { label: string; to?: string }[]
  /** La même page dans l'autre langue, si elle existe. */
  other: { path: string; lang: Lang } | null
  children: ReactNode
}) {
  return (
    <div className="gd">
      <header className="gd-head">
        <Link to={localPath('/')} className="row-nw gd-brand" aria-label={t('Chapote CM, accueil')}><BrandMark size={28} />Chapote CM</Link>
        {other && <Link to={other.path} hrefLang={other.lang} lang={other.lang} className="gd-lang">{LANG_NAME[other.lang]}</Link>}
      </header>
      <nav className="gd-crumbs" aria-label={t('Fil d’Ariane')}>
        <ol>
          {crumbs.map((c, i) => (
            <li key={c.label}>{c.to && i < crumbs.length - 1 ? <Link to={c.to}>{c.label}</Link> : <span aria-current="page">{c.label}</span>}</li>
          ))}
        </ol>
      </nav>
      <main className="legal gd-main">{children}</main>
      <div className="gd-cta-wrap">
        <section className="gd-cta" aria-labelledby="gd-cta-titre">
          <h2 id="gd-cta-titre">{t('Programme ta prochaine vidéo.')}</h2>
          <p>{t('Une publication, tous tes réseaux, un seul planning : Chapote CM l’envoie à l’heure à chacun de tes comptes reliés.')}</p>
          <Inscription />
        </section>
      </div>
      <LegalFooter />
    </div>
  )
}
