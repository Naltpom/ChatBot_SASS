// Une nouveauté en article : en-tête (titre, chapeau, couverture) et blocs. Partagé par la page de l'article, la liste,
// la fenêtre de rappel et l'aperçu de l'administration.
import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { NEWS_COLOR_HEX, newsHref, textParts, type NewsBlock, type NewsColor, type NewsFile, type NewsItem, type NewsMedia, type Span } from '../../../core/socle/news.ts'
import { useMedia } from '../../../lib/hooks'
import { locale, t } from '../../../lib/i18n'
import { Icon } from '../../../ui/ui'
import { NewsBody } from './NewsBody'
import '../../../ui/news.css'

export type NewsFormat = 'web' | 'app'
/** Format des médias : l'horizontal sur une page large, le vertical sur un téléphone. */
export const useNewsFormat = (): NewsFormat => useMedia('(min-width: 640px)') ? 'web' : 'app'

export const newsDay = (iso: string) => new Date(iso).toLocaleDateString(locale(), { day: 'numeric', month: 'long', year: 'numeric' })
export const toneStyle = (color: NewsColor | null | undefined): CSSProperties | undefined =>
  color ? { '--tone-l': NEWS_COLOR_HEX[color].light, '--tone-d': NEWS_COLOR_HEX[color].dark } as CSSProperties : undefined

function NewsLink({ href, className, children }: { href: string; className?: string; children: ReactNode }) {
  if (!newsHref(href, '')) return <>{children}</>
  return href.startsWith('/') ? <Link to={href} className={className}>{children}</Link>
    : <a href={href} className={className} target="_blank" rel="noreferrer">{children}</a>
}

const Spans = ({ spans }: { spans: Span[] }) => <>{spans.map((s, i) => {
  const text = s.bold ? <strong>{s.text}</strong> : s.text
  if (s.href) return <NewsLink key={i} href={s.href}>{text}</NewsLink>
  return <span key={i} className={s.color && 'news-tone news-c'} style={toneStyle(s.color)}>{text}</span>
})}</>

function NewsText({ text }: { text: string }) {
  const groups: { list: boolean; items: Span[][] }[] = []
  for (const part of textParts(text)) {
    const last = groups.at(-1)
    if (part.kind === 'li' && last?.list) last.items.push(part.spans)
    else groups.push({ list: part.kind === 'li', items: [part.spans] })
  }
  return (
    <div className="news-text">
      {groups.map((g, i) => g.list
        ? <ul key={i}>{g.items.map((s, j) => <li key={j}><Spans spans={s} /></li>)}</ul>
        : <p key={i}><Spans spans={g.items[0]} /></p>)}
    </div>
  )
}

/** Vidéo muette en boucle, lancée quand elle est à l'écran ; à l'arrêt si la personne réduit les animations. */
function LoopVideo({ file, alt }: { file: NewsFile; alt: string }) {
  const still = useMedia('(prefers-reduced-motion: reduce)')
  const [choice, setChoice] = useState<boolean | null>(null)
  const video = useRef<HTMLVideoElement>(null)
  const on = choice ?? !still
  useEffect(() => {
    const v = video.current
    if (!v) return
    if (!on) { v.pause(); return }
    const seen = new IntersectionObserver(([e]) => { if (e.isIntersecting) v.play().catch(() => {}); else v.pause() }, { threshold: 0.2 })
    seen.observe(v)
    return () => seen.disconnect()
  }, [on])
  return <>
    <video ref={video} src={file.url} poster={file.poster ?? undefined} width={file.width} height={file.height} muted loop playsInline preload="metadata" aria-label={alt || undefined} />
    <button type="button" className="news-play" onClick={() => setChoice(!on)} aria-label={on ? t('Mettre la vidéo en pause') : t('Lire la vidéo')}>
      <Icon name={on ? 'pause' : 'play'} size={18} />
    </button>
  </>
}

export function NewsMediaView({ media, format, alt = '', playback = 'loop', crop = false, still = false }: {
  media: NewsMedia; format: NewsFormat; alt?: string; playback?: 'loop' | 'player'; crop?: boolean
  /** Image fixe à la place d'une vidéo. */
  still?: boolean
}) {
  const file = media[format]
  const tall = !crop && file.height > file.width
  const className = `news-frame${tall ? ' is-tall' : ''}${crop ? ` news-cover-crop is-${format}` : ''}`
  const style = crop ? undefined : { aspectRatio: `${file.width} / ${file.height}`, '--ratio': file.width / file.height } as CSSProperties
  return (
    <div key={file.url} className={className} style={style}>
      {file.kind !== 'video' || still
        ? <img src={file.kind === 'video' ? file.poster ?? '' : file.url} width={file.width} height={file.height} alt={alt} loading="lazy" />
        : playback === 'loop' ? <LoopVideo file={file} alt={alt} />
        : <video src={file.url} poster={file.poster ?? undefined} width={file.width} height={file.height} controls playsInline preload="metadata" aria-label={alt || undefined} />}
    </div>
  )
}

const CALLOUT_ICON = { info: 'info', success: 'check', warning: 'warning' } as const

function Block({ block: b, format }: { block: NewsBlock; format: NewsFormat }) {
  switch (b.type) {
    case 'heading': return <h2 className={`news-h news-tone${b.color ? ' has-color' : ''}`} style={toneStyle(b.color)}><Spans spans={[{ text: b.text }]} /></h2>
    case 'text': return <NewsText text={b.text} />
    case 'steps': return <ol className="news-steps">{b.steps.map((s, i) => <li key={i}><NewsText text={s} /></li>)}</ol>
    case 'callout': return (
      <aside className={`news-callout is-${b.tone}`}>
        <Icon name={CALLOUT_ICON[b.tone]} size={22} />
        <div>{b.title && <strong className="news-callout-t">{b.title}</strong>}<NewsText text={b.text} /></div>
      </aside>
    )
    case 'media': return (
      <figure className={`news-media is-${b.size}`}>
        <NewsMediaView media={b} format={format} alt={b.alt} playback={b.playback} />
        {b.caption && <figcaption>{b.caption}</figcaption>}
      </figure>
    )
    case 'button': return <div><NewsLink href={b.href} className="btn btn-primary btn-lg">{b.label}</NewsLink></div>
    default: return null
  }
}

/** Blocs de l'article ; sans bloc, le Markdown du texte simple. */
export function NewsContent({ e, format }: { e: Pick<NewsItem, 'blocks' | 'body'>; format: NewsFormat }) {
  return e.blocks ? <>{e.blocks.map((b, i) => <Block key={i} block={b} format={format} />)}</> : <NewsBody text={e.body} />
}

type ArticleContent = Pick<NewsItem, 'title' | 'lead' | 'accent' | 'cover' | 'blocks' | 'body'>

export function Article({ e, format, meta, heading: H = 'h1' }: { e: ArticleContent; format: NewsFormat; meta: ReactNode; heading?: 'h1' | 'h2' }) {
  return (
    <article className="news-article news-tone" style={toneStyle(e.accent)}>
      <header className="news-head">
        <div className="news-meta">{meta}</div>
        <H className="news-title">{e.title}</H>
        {e.lead && <p className="news-lead">{e.lead}</p>}
      </header>
      {e.cover && <NewsMediaView media={e.cover} format={format} />}
      <div className="news-blocks">
        <NewsContent e={e} format={format} />
      </div>
    </article>
  )
}
