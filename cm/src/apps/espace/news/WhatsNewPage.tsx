// « Quoi de neuf » (/quoi-de-neuf) : les nouveautés de Chapote CM écrites par l'équipe (Administration →
// Nouveautés), les plus récentes d'abord ; celles pas encore vues portent « Nouveau ». Ouvrir la page remet la
// pastille du menu de l'avatar à zéro. Au-delà de quelques nouveautés, elles sont rangées par mois.
import { useEffect, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import { Link } from 'react-router-dom'
import { getNews, markNewsSeen, type NewsItem } from '../../../lib/admin-public-api'
import { Empty, Msg, Skeleton } from '../../../ui/ui'
import { locale, t } from '../../../lib/i18n'
import { clearNewsUnseen } from './news'

const GROUP_FROM = 6

const day = (iso: string) => new Date(iso).toLocaleDateString(locale(), { day: 'numeric', month: 'long', year: 'numeric' })
const month = (iso: string) => new Date(iso).toLocaleDateString(locale(), { month: 'long', year: 'numeric' })

/** Texte d'une nouveauté (Markdown simple : paragraphes, listes, gras, liens). */
export function NewsBody({ text }: { text: string }) {
  return (
    <div className="news-body">
      <ReactMarkdown components={{
        a: ({ href, children }) => href?.startsWith('/') ? <Link to={href}>{children}</Link>
          : <a href={href} target="_blank" rel="noreferrer">{children}</a>,
        h1: ({ children }) => <p className="strong">{children}</p>,
        h2: ({ children }) => <p className="strong">{children}</p>,
        h3: ({ children }) => <p className="strong">{children}</p>,
        img: () => null,
      }}>{text}</ReactMarkdown>
    </div>
  )
}

function Entry({ e }: { e: NewsItem }) {
  return (
    <article className="card col news-card" aria-labelledby={`news-${e.id}`}>
      <div className="row-nw" style={{ gap: 8 }}>
        <time className="tiny muted" dateTime={e.date}>{day(e.date)}</time>
        {e.new && <span className="news-new">{t('Nouveau')}</span>}
      </div>
      <h2 id={`news-${e.id}`}>{e.title}</h2>
      <NewsBody text={e.body} />
    </article>
  )
}

export default function WhatsNew() {
  const [items, setItems] = useState<NewsItem[] | null>(null)
  const [err, setErr] = useState('')
  useEffect(() => {
    getNews().then(list => {
      setItems(list)
      // Vues maintenant : la pastille disparaît (les « Nouveau » de cette visite restent affichés).
      markNewsSeen().then(clearNewsUnseen).catch(() => {})
    }).catch(e => setErr((e as Error).message))
  }, [])

  const groups: { label: string; items: NewsItem[] }[] = []
  const shown = items || []
  for (const e of shown) {
    const label = shown.length >= GROUP_FROM ? month(e.date) : ''
    const prev = groups.at(-1)
    if (prev && prev.label === label) prev.items.push(e)
    else groups.push({ label, items: [e] })
  }
  return (
    <div className="col news" style={{ gap: 16 }}>
      <div className="page-head"><div><h1>{t('Quoi de neuf')}</h1><p>{t('Les nouveautés de Chapote CM, les plus récentes d’abord.')}</p></div></div>
      {err && <Msg kind="err">{err}</Msg>}
      {!items && !err && <Skeleton h={120} n={3} />}
      {items && !items.length && (
        <Empty title={t('Rien de nouveau pour l’instant')} icon="star">
          {t('Les nouveautés de Chapote CM s’afficheront ici dès leur sortie.')}
        </Empty>
      )}
      {groups.map(g => (
        <section key={g.label || 'all'} className="col" style={{ gap: 12 }} aria-label={g.label || undefined}>
          {g.label && <h2 className="news-month">{g.label}</h2>}
          {g.items.map(e => <Entry key={e.id} e={e} />)}
        </section>
      ))}
    </div>
  )
}
