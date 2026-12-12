// Page de confidentialité d'un réseau (/legal/<réseau>-confidentialite, en anglais /en/legal/<réseau>-privacy),
// lisible sans compte dans tous les modes.
// Registre et règles : legal/platform-legal.ts. Texte d'origine seulement : rien n'est publié par l'API pour ces pages.
import { useEffect, type ReactNode } from 'react'
import ReactMarkdown from 'react-markdown'
import { Link, useLocation, useParams } from 'react-router-dom'
import LangSwitch from '../components/LangSwitch'
import { BrandMark } from '../components/ui'
import LegalFooter from '../components/LegalFooter'
import { accessNotice, headingId, legalFiles, platformLegalBySlug } from '../legal/platform-legal'
import { getLang, t, type Lang } from '../i18n'
import { localPath } from '../public-links'

// Lus au build : le pré-rendu et la première peinture ont le texte sans attendre de requête.
const TEXTS = import.meta.glob<string>('../legal/platforms/*.md', { query: '?raw', import: 'default', eager: true })

const textOf = (children: ReactNode): string =>
  (Array.isArray(children) ? children : [children]).map(c => (typeof c === 'string' ? c : '')).join('')

/** Titre de l'onglet, puis la section demandée par l'ancre, ou le haut de la page. */
function showPage(title: string, hash: string) {
  document.title = `${t(title)} · Chapote CM`
  const id = decodeURIComponent(hash.slice(1))
  const el = id ? document.querySelector('#' + CSS.escape(id)) : null
  if (el) el.scrollIntoView({ block: 'start' })
  else window.scrollTo(0, 0)
}

/** `route` : langue des slugs de la route (français, ou anglais sous /en). */
export default function PlatformLegal({ route = 'fr' }: { route?: Lang }) {
  const { page } = useParams()
  const { hash } = useLocation()
  const entry = platformLegalBySlug(page, route)
  const title = entry ? entry.title : 'Page introuvable'
  useEffect(() => { showPage(title, hash) }, [title, hash])

  const files = entry && legalFiles(entry.network)
  const text = files && TEXTS[`../legal/${getLang() === 'en' ? files.en : files.fr}`]
  const notice = entry && accessNotice(entry.network)
  return (
    <div style={{ minHeight: '100dvh', background: 'var(--bg)' }}>
      <header style={{ maxWidth: 760, margin: '0 auto', padding: '16px 16px 0', display: 'flex', alignItems: 'center', gap: 10 }}>
        <Link to={localPath('/')} className="row-nw" style={{ gap: 8, color: 'var(--text)', fontWeight: 700 }} aria-label={t('Chapote CM, accueil')}><BrandMark size={28} />Chapote CM</Link>
        <LangSwitch style={{ marginInlineStart: 'auto' }} />
      </header>
      <main className="legal" style={{ maxWidth: 760, margin: '0 auto', padding: '8px 16px 48px', lineHeight: 1.6, overflowWrap: 'anywhere' }}>
        {text ? (
          <ReactMarkdown components={{
            h1: ({ children }) => <>
              <h1>{children}</h1>
              {notice && <p className="msg msg-info">{t(notice)}</p>}
            </>,
            h2: ({ children }) => <h2 id={headingId(textOf(children))}>{children}</h2>,
            h3: ({ children }) => <h3 id={headingId(textOf(children))}>{children}</h3>,
            a: ({ href, children }) => href?.startsWith('/') ? <Link to={localPath(href)}>{children}</Link>
              : <a href={href} target="_blank" rel="noreferrer">{children}</a>,
          }}>{text}</ReactMarkdown>
        ) : (
          <>
            <h1>{t('Page introuvable')}</h1>
            <p><Link to={localPath('/privacy')}>{t('Politique de confidentialité')}</Link> · <Link to={localPath('/')}>{t('Retour à l’accueil')}</Link></p>
          </>
        )}
      </main>
      <LegalFooter />
    </div>
  )
}
