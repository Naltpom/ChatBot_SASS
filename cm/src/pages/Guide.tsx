// Guide ou page « alternative » (/guides/<slug>, /alternatives/<slug> et leurs versions sous /en), lisible sans compte.
// Registre et règles : guides/guides.ts ; texte en Markdown chargé à la demande (guides/guide-texts.ts).
import { useEffect, useState, type ReactNode } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { Link, useLocation, useParams } from 'react-router-dom'
import GuideFrame from '../components/GuideFrame'
import { GUIDE_SECTIONS, pageBySlug, relatedPages, sectionPath, type GuideKind, type GuidePage } from '../guides/guides'
import { loadPageText, PAGES, pageHeadline, pageText } from '../guides/guide-texts'
import { headingId } from '../legal/platform-legal'
import { locale, t, type Lang } from '../i18n'
import { localPath } from '../public-links'

const textOf = (children: ReactNode): string =>
  (Array.isArray(children) ? children : [children]).map(c => (typeof c === 'string' ? c : '')).join('')

/** Titre de l'onglet, puis la section demandée par l'ancre, ou le haut de la page. */
function showPage(title: string, hash: string) {
  document.title = title
  const id = decodeURIComponent(hash.slice(1))
  const el = id ? document.querySelector('#' + CSS.escape(id)) : null
  if (el) el.scrollIntoView({ block: 'start' })
  else window.scrollTo(0, 0)
}

const dateOf = (day: string) =>
  new Date(`${day}T12:00:00`).toLocaleDateString(locale(), { day: 'numeric', month: 'long', year: 'numeric' })

function MdLink({ href, children }: { href?: string; children?: ReactNode }) {
  if (href?.startsWith('/')) return <Link to={localPath(href)}>{children}</Link>
  if (!href || /^(?:#|mailto:)/.test(href)) return <a href={href}>{children}</a>
  return <a href={href} target="_blank" rel="noreferrer">{children}</a>
}

/** Texte de la page (null tant qu'il n'est pas chargé) ; la page se redessine quand il arrive. */
function useGuideText(page: GuidePage): string | null {
  const text = pageText(page)
  const [, setLoaded] = useState(0)
  useEffect(() => {
    if (text == null) loadPageText(page).then(() => setLoaded(n => n + 1), () => {})
  }, [page, text])
  return text
}

function Heading({ page, children }: { page: GuidePage; children: ReactNode }) {
  return <>
    <h1>{children}</h1>
    <p className="gd-date"><time dateTime={page.updated}>{t('Mis à jour le {date}', { date: dateOf(page.updated) })}</time></p>
  </>
}

function Article({ page }: { page: GuidePage }) {
  const related = relatedPages(PAGES, page)
  const text = useGuideText(page)
  // Texte pas encore là (passage d'un guide à l'autre) ou injoignable : le titre, connu sans lui.
  if (text == null) return <Heading page={page}>{pageHeadline(page)}</Heading>
  return (
    <>
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={{
        h1: ({ children }) => <Heading page={page}>{children}</Heading>,
        h2: ({ children }) => <h2 id={headingId(textOf(children))}>{children}</h2>,
        h3: ({ children }) => <h3 id={headingId(textOf(children))}>{children}</h3>,
        a: MdLink,
        table: ({ children }) => <div className="gd-table"><table>{children}</table></div>,
      }}>{text}</ReactMarkdown>
      {related.length > 0 && (
        <section className="gd-related" aria-labelledby="gd-related-titre">
          <h2 id="gd-related-titre">{t('À lire aussi')}</h2>
          <ul className="gd-list">
            {related.map(p => <li key={p.path}><Link to={p.path}>{pageHeadline(p)}</Link><p>{p.description}</p></li>)}
          </ul>
        </section>
      )}
    </>
  )
}

export default function Guide({ kind, lang }: { kind: GuideKind; lang: Lang }) {
  const { slug } = useParams()
  const { hash } = useLocation()
  const page = pageBySlug(PAGES, kind, lang, slug)
  const section = GUIDE_SECTIONS[kind][lang]
  const title = page ? page.title : `${t('Page introuvable')} · Chapote CM`
  useEffect(() => { showPage(title, hash) }, [title, hash])

  const otherLang: Lang = lang === 'fr' ? 'en' : 'fr'
  return (
    <GuideFrame
      crumbs={[{ label: t('Accueil'), to: localPath('/') }, { label: section.label, to: sectionPath(kind, lang) }, { label: page ? pageHeadline(page) : t('Page introuvable') }]}
      other={page?.other ? { path: page.other, lang: otherLang } : null}
    >
      {page ? <Article page={page} /> : (
        <>
          <h1>{t('Page introuvable')}</h1>
          <p><Link to={sectionPath(kind, lang)}>{section.label}</Link> · <Link to={localPath('/')}>{t('Retour à l’accueil')}</Link></p>
        </>
      )}
    </GuideFrame>
  )
}
