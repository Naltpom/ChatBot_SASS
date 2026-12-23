// « Quoi de neuf » (/quoi-de-neuf) : les nouveautés de Chapote CM écrites par l'équipe (Administration → Nouveautés),
// les plus récentes d'abord. Un article a sa page (/quoi-de-neuf/:id) ; un texte simple se lit ici en entier. Ouvrir la
// liste ou un article remet la pastille du menu de l'avatar à zéro et arrête la fenêtre de rappel.
import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { isArticle, newsPath, type NewsItem } from '../../../core/socle/news.ts'
import { getNews, markNewsSeen } from '../../../lib/admin-public-api'
import { locale, t } from '../../../lib/i18n'
import { Empty, Icon, Msg, Skeleton } from '../../../ui/ui'
import { Article, NewsContent, NewsMediaView, newsDay, toneStyle, useNewsFormat, type NewsFormat } from './Article'
import { clearNewsUnseen } from './news'
import '../../../ui/admin.css'

const GROUP_FROM = 6
const month = (iso: string) => new Date(iso).toLocaleDateString(locale(), { month: 'long', year: 'numeric' })

const Meta = ({ e }: { e: NewsItem }) => <>
  <time dateTime={e.date}>{newsDay(e.date)}</time>
  {e.new && <span className="news-new">{t('Nouveau')}</span>}
</>

function Tile({ e, format }: { e: NewsItem; format: NewsFormat }) {
  return (
    <Link to={newsPath(e.id)} className="card news-tile news-tone" style={toneStyle(e.accent)}>
      {e.cover && <NewsMediaView media={e.cover} format={format} crop still />}
      <span className="news-tile-in">
        <span className="news-meta"><Meta e={e} /></span>
        <h2 className="news-title">{e.title}</h2>
        {e.lead && <span className="news-lead">{e.lead}</span>}
        <span className="news-more">{t('Lire l’article')}<Icon name="right" size={16} /></span>
      </span>
    </Link>
  )
}

function Note({ e, format }: { e: NewsItem; format: NewsFormat }) {
  return (
    <article className="card col news-card news-tone" style={toneStyle(e.accent)} aria-labelledby={`news-${e.id}`}>
      <div className="news-meta"><Meta e={e} /></div>
      <h2 id={`news-${e.id}`}>{e.title}</h2>
      {e.lead && <p className="muted" style={{ margin: 0 }}>{e.lead}</p>}
      <NewsContent e={e} format={format} />
    </article>
  )
}

function List({ items, format }: { items: NewsItem[]; format: NewsFormat }) {
  const groups: { label: string; items: NewsItem[] }[] = []
  for (const e of items) {
    const label = items.length >= GROUP_FROM ? month(e.date) : ''
    const last = groups.at(-1)
    if (last && last.label === label) last.items.push(e)
    else groups.push({ label, items: [e] })
  }
  return groups.map(g => (
    <section key={g.label || 'all'} className="col" style={{ gap: 14 }} aria-label={g.label || undefined}>
      {g.label && <h2 className="news-month">{g.label}</h2>}
      {g.items.map(e => isArticle(e) ? <Tile key={e.id} e={e} format={format} /> : <Note key={e.id} e={e} format={format} />)}
    </section>
  ))
}

function One({ item, format }: { item: NewsItem | undefined; format: NewsFormat }) {
  return (
    <div className="news-page col" style={{ gap: 20 }}>
      <Link to="/quoi-de-neuf" className="only-desktop small row-nw" style={{ gap: 6, alignItems: 'center' }}><Icon name="left" size={16} />{t('Toutes les nouveautés')}</Link>
      {item ? <Article e={item} format={format} meta={<Meta e={item} />} />
        : <Empty title={t('Nouveauté introuvable')} icon="star"><Link to="/quoi-de-neuf">{t('Toutes les nouveautés')}</Link></Empty>}
    </div>
  )
}

export default function WhatsNew() {
  const { id } = useParams()
  const format = useNewsFormat()
  const [items, setItems] = useState<NewsItem[] | null>(null)
  const [err, setErr] = useState('')
  useEffect(() => {
    getNews().then(list => {
      setItems(list)
      // Vues maintenant : la pastille disparaît (les « Nouveau » de cette visite restent affichés).
      markNewsSeen().then(clearNewsUnseen).catch(() => {})
    }).catch(e => setErr((e as Error).message))
  }, [])
  if (id && items) return <One item={items.find(e => String(e.id) === id)} format={format} />
  return (
    <div className="news-list">
      {!id && <div className="page-head"><div><h1>{t('Quoi de neuf')}</h1><p>{t('Les nouveautés de Chapote CM, les plus récentes d’abord.')}</p></div></div>}
      {err && <Msg kind="err">{err}</Msg>}
      {!items && !err && <Skeleton h={220} n={2} />}
      {items && !items.length && (
        <Empty title={t('Rien de nouveau pour l’instant')} icon="star">
          {t('Les nouveautés de Chapote CM s’afficheront ici dès leur sortie.')}
        </Empty>
      )}
      {items && <List items={items} format={format} />}
    </div>
  )
}
