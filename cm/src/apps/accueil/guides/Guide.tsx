// Guide ou page « alternative » (/guides/<slug>, /alternatives/<slug> et leurs versions sous /en), lisible sans compte.
// Registre et règles : apps/accueil/guides/guides.ts ; texte en Markdown chargé à la demande (apps/accueil/guides/guide-texts.ts).
import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import ReactMarkdown, { type Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { Link, useLocation, useParams } from 'react-router-dom'
import GuideFrame from './GuideFrame'
import { LoadError } from '../../../components/LoadError'
import { GUIDE_SECTIONS, pageBySlug, relatedPages, sectionPath, type GuideKind, type GuidePage } from './guides'
import { loadPageText, PAGES, pageHeadline, pageText } from './guide-texts'
import { headingId } from '../../../legal/platform-legal'
import { locale, t, type Lang } from '../../../lib/i18n'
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

/** Page dont le texte est chargé : `page` dès que son texte est là ; d'ici là, celle affichée avant (passage d'un guide
 *  à l'autre sans page à moitié vide). `failed` : texte de `page` injoignable. */
function useShownPage(page: GuidePage | null): { shown: GuidePage | null; failed: boolean; retry: () => Promise<void> } {
  const [ready, setReady] = useState<GuidePage | null>(() => (page && pageText(page) != null ? page : null))
  const [failed, setFailed] = useState<GuidePage | null>(null)
  const load = useCallback((p: GuidePage, live: () => boolean = () => true) => loadPageText(p).then(
    () => { if (live()) { setReady(p); setFailed(null) } },
    () => { if (live()) setFailed(p) },
  ), [])
  useEffect(() => {
    if (!page || page === ready) return
    let live = true
    void load(page, () => live)
    return () => { live = false }
  }, [page, ready, load])
  const current = page && pageText(page) != null ? page : ready
  return { shown: current, failed: !!page && failed === page, retry: () => (page ? load(page) : Promise.resolve()) }
}

function Heading({ page, children }: { page: GuidePage; children: ReactNode }) {
  return <>
    <h1>{children}</h1>
    <p className="gd-date"><time dateTime={page.updated}>{t('Mis à jour le {date}', { date: dateOf(page.updated) })}</time></p>
  </>
}

const PLUGINS = [remarkGfm]

function Article({ page, text }: { page: GuidePage; text: string }) {
  const related = relatedPages(PAGES, page)
  // Mêmes composants d'un rendu à l'autre : un nouveau rendu de la page ne recrée pas l'article (page hydratée).
  const markdown = useMemo<Components>(() => ({
    h1: ({ children }) => <Heading page={page}>{children}</Heading>,
    h2: ({ children }) => <h2 id={headingId(textOf(children))}>{children}</h2>,
    h3: ({ children }) => <h3 id={headingId(textOf(children))}>{children}</h3>,
    a: MdLink,
    table: ({ children }) => <div className="gd-table"><table>{children}</table></div>,
  }), [page])
  return (
    <>
      <ReactMarkdown remarkPlugins={PLUGINS} components={markdown}>{text}</ReactMarkdown>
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
  const asked = pageBySlug(PAGES, kind, lang, slug)
  const { shown, failed, retry } = useShownPage(asked)
  const page = asked && shown
  const section = GUIDE_SECTIONS[kind][lang]
  const title = asked ? asked.title : `${t('Page introuvable')} · Chapote CM`
  useEffect(() => { showPage(title, hash) }, [title, hash, page])

  const otherLang: Lang = lang === 'fr' ? 'en' : 'fr'
  const framed = page ?? asked
  return (
    <GuideFrame
      crumbs={[{ label: t('Accueil'), to: localPath('/') }, { label: section.label, to: sectionPath(kind, lang) }, { label: framed ? pageHeadline(framed) : t('Page introuvable') }]}
      other={framed?.other ? { path: framed.other, lang: otherLang } : null}
    >
      {!asked ? (
        <>
          <h1>{t('Page introuvable')}</h1>
          <p><Link to={sectionPath(kind, lang)}>{section.label}</Link> · <Link to={localPath('/')}>{t('Retour à l’accueil')}</Link></p>
        </>
      ) : failed ? (
        <>
          <Heading page={asked}>{pageHeadline(asked)}</Heading>
          <LoadError onRetry={retry} />
        </>
      ) : page ? <Article page={page} text={pageText(page) ?? ''} /> : <Heading page={asked}>{pageHeadline(asked)}</Heading>}
    </GuideFrame>
  )
}
