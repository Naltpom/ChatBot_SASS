// Index des guides (/guides, /en/guides) ou des pages « alternative » (/alternatives, /en/alternatives) : chaque page
// servie du registre (guides/guides.ts) avec son titre et sa description.
import { useEffect } from 'react'
import { Link } from 'react-router-dom'
import GuideFrame from '../components/GuideFrame'
import { GUIDE_SECTIONS, sectionIndex, type GuideKind } from '../guides/guides'
import { PAGES, pageHeadline } from '../guides/guide-texts'
import { t, type Lang } from '../lib/i18n'
import { localPath } from '../public-links'

export default function GuidesIndex({ kind, lang }: { kind: GuideKind; lang: Lang }) {
  const section = GUIDE_SECTIONS[kind][lang]
  const { pages } = sectionIndex(PAGES, kind, lang)
  const otherLang: Lang = lang === 'fr' ? 'en' : 'fr'
  const other = sectionIndex(PAGES, kind, otherLang)
  useEffect(() => {
    document.title = section.title
    window.scrollTo(0, 0)
  }, [section.title])

  return (
    <GuideFrame
      crumbs={[{ label: t('Accueil'), to: localPath('/') }, { label: section.label }]}
      other={pages.length && other.pages.length ? { path: other.path, lang: otherLang } : null}
    >
      <h1>{section.heading}</h1>
      <p>{section.intro}</p>
      {pages.length ? (
        <ul className="gd-list">
          {pages.map(p => <li key={p.path}><Link to={p.path}>{pageHeadline(p)}</Link><p>{p.description}</p></li>)}
        </ul>
      ) : <p className="muted">{t('Aucune page pour l’instant.')}</p>}
    </GuideFrame>
  )
}
