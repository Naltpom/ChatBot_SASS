// Aperçu d'une publication dans sa fiche, adapté à sa nature (mise en page et ratio : core/socle/post-preview.ts) :
// vidéo lue sur place (plein écran à la demande), image et carrousel affichés en entier (plein écran au clic),
// son avec son lecteur, texte, sondage, texte long et fil lisibles en entier.
import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { type Platform, type Post } from '../../../lib/api'
import { postItemPath, postMediaPath, postThumbnailPath } from '../api'
import { isMediaRemoved, isTextLayout, mediaAvailable, previewRatio, previewTexts, type PreviewLayout } from '../../../core/socle/post-preview.ts'
import { PlatformLogo } from '../../../ui/PlatformLogo'
import { Icon } from '../../../ui/ui'
import { t } from '../../../lib/i18n'
import { snapKeys, useSnapIndex, type LightboxSlide } from './PostLightbox'
import { carouselSlides, slideView, videoPosterSources } from './post-preview-logic.ts'

type Size = { width: number; height: number }
interface MediaProps {
  post: Post; title: string; onMeasure: (s: Size) => void
  onOpen: (slides: LightboxSlide[], start: number) => void
}

/** Sources essayées dans l'ordre : la suivante prend la place d'une image qui ne se charge pas. */
function useSrcChain(list: readonly (string | null | undefined)[]) {
  const srcs = list.filter((s): s is string => !!s)
  const key = srcs.join('|')
  const [state, setState] = useState({ key, i: 0 })
  const i = state.key === key ? state.i : 0
  return { src: srcs[i] ?? null, first: i === 0, fail: () => setState({ key, i: i + 1 }) }
}

const sizeOf = (w: number, h: number): Size | null => (w > 0 && h > 0 ? { width: w, height: h } : null)

function Frame({ ratio, className = '', children }: { ratio: number | null; className?: string; children: ReactNode }) {
  return <div className={`pv-frame ${className}`} style={{ '--pv-ratio': ratio ?? 1 } as CSSProperties}>{children}</div>
}

/** Fichier principal illisible : encore en cours d'envoi, retiré du stockage, ou perdu (effacé du serveur et absent
 *  du Drive). La couverture reste affichée derrière. */
const Missing = ({ post }: { post: Post }) => <p className="pv-missing">{post.status === 'RECEIVING' ? t('Fichier en cours d’envoi')
  : isMediaRemoved(post) ? t('Média supprimé') : t('Fichier original indisponible')}</p>

/** Vidéo : miniature puis lecture sur place au clic ; plein écran par le bouton du coin. `onThumbnail(false)` : la
 *  miniature ordinaire ne se charge pas (le bouton Télécharger lance alors la vidéo seule). */
function VideoPreview({ post, title, ratio, stream, thumbnail, platformThumbnail, onMeasure, onThumbnail }: Omit<MediaProps, 'onOpen'> & {
  ratio: number | null; stream: string | null; thumbnail?: string | null; platformThumbnail?: string | null; onThumbnail?: (ok: boolean) => void
}) {
  const frame = useRef<HTMLDivElement>(null)
  const [playing, setPlaying] = useState(false)
  const poster = useSrcChain(videoPosterSources({ thumbnail: postThumbnailPath(post.id), preview: post.preview, assetThumbnail: thumbnail, platformThumbnail }))
  const canFull = typeof document !== 'undefined' && document.fullscreenEnabled
  const fullscreen = () => {
    if (stream) setPlaying(true)
    frame.current?.requestFullscreen().catch(() => {})
  }
  return (
    <div ref={frame} className="pv-frame pv-video" style={{ '--pv-ratio': ratio ?? 1 } as CSSProperties}>
      {playing && stream ? (
        <video src={stream} poster={poster.src ?? undefined} controls autoPlay playsInline aria-label={title}
               onLoadedMetadata={e => { const s = sizeOf(e.currentTarget.videoWidth, e.currentTarget.videoHeight); if (s) onMeasure(s) }} />
      ) : (
        <button type="button" className="pv-cover" disabled={!stream} onClick={() => setPlaying(true)}
                aria-label={stream ? t('Lire la vidéo') : title}>
          {poster.src && <img src={poster.src} alt="" fetchPriority="high"
            onLoad={e => { if (poster.first) onThumbnail?.(true); const s = sizeOf(e.currentTarget.naturalWidth, e.currentTarget.naturalHeight); if (s) onMeasure(s) }}
            onError={() => { if (poster.first) onThumbnail?.(false); poster.fail() }} />}
          {stream ? <span className="pv-play" aria-hidden="true"><svg width="22" height="22" viewBox="0 0 24 24" fill="currentColor"><path d="M8 5v14l11-7z" /></svg></span> : <Missing post={post} />}
        </button>
      )}
      {stream && canFull && (
        <button type="button" className="pv-corner" aria-label={t('Plein écran')} title={t('Plein écran')} onClick={fullscreen}>
          <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5" /></svg>
        </button>
      )}
    </div>
  )
}

/** Image (ou story photo) : en entier à son ratio ; un clic l'ouvre en plein écran. */
function ImagePreview({ post, title, ratio, onMeasure, onOpen }: MediaProps & { ratio: number | null }) {
  const has = mediaAvailable(post)
  const img = useSrcChain([has ? postMediaPath(post.id) : null, postThumbnailPath(post.id), post.preview?.url])
  if (!img.src) return <Frame ratio={ratio} className="pv-empty"><Missing post={post} /></Frame>
  return (
    <Frame ratio={ratio}>
      <button type="button" className="pv-cover" aria-label={t('Voir l’image en grand')}
              onClick={() => onOpen([{ src: img.src, mime: 'image/jpeg', alt: title }], 0)}>
        <img src={img.src} alt={title} className="pv-contain" fetchPriority="high"
             onLoad={e => { const s = sizeOf(e.currentTarget.naturalWidth, e.currentTarget.naturalHeight); if (s) onMeasure(s) }} onError={img.fail} />
      </button>
      {!has && <Missing post={post} />}
    </Frame>
  )
}

/** Carrousel : toutes les diapos, glisser ou flèches (← → au clavier), « k / N » ; une diapo image s'ouvre en plein
 *  écran, une diapo vidéo se lit sur place (ce que montre chaque diapo : slideView). */
function CarouselPreview({ post, title, ratio, onMeasure, onOpen }: MediaProps & { ratio: number | null }) {
  // Média retiré : aucune diapo n'est plus lisible, la miniature en base tient la première place.
  const removed = isMediaRemoved(post)
  const items = removed ? post.items?.map(i => ({ ...i, available: false })) : post.items
  const lost = removed ? t('Média supprimé') : t('Fichier plus disponible')
  const slides = carouselSlides({ items, preview: post.preview, itemPath: i => postItemPath(post.id, i), thumbnail: postThumbnailPath(post.id), alt: title })
  const { track, index, go } = useSnapIndex(slides.length)
  const many = slides.length > 1
  const slide = (s: LightboxSlide, i: number) => {
    const view = slideView(s, i, index, post.preview?.url ?? null)
    const label = t('{k} sur {n}', { k: i + 1, n: slides.length })
    switch (view.look) {
      case 'missing': return <p className="pv-missing">{lost}</p>
      case 'still': return <>
        <img src={view.src} alt="" className="pv-contain" fetchPriority="high" />
        {view.lost && <p className="pv-missing pv-badge">{lost}</p>}
      </>
      case 'video-icon': return <span className="pv-audio-icon" aria-hidden="true"><Icon name="video" size={40} /></span>
      case 'video': return <video src={s.src ?? undefined} controls playsInline preload="metadata" aria-label={label} />
      case 'image': return (
        <button type="button" className="pv-cover" aria-label={t('Voir la diapo {k} sur {n} en grand', { k: i + 1, n: slides.length })} onClick={() => onOpen(slides, i)}>
          <img src={s.src ?? undefined} alt="" className="pv-contain" loading={i > 1 ? 'lazy' : undefined} fetchPriority={i === 0 ? 'high' : 'low'}
               onLoad={e => { const z = i === 0 && sizeOf(e.currentTarget.naturalWidth, e.currentTarget.naturalHeight); if (z) onMeasure(z) }} />
        </button>
      )
    }
  }
  return (
    <Frame ratio={ratio} className="pv-carousel">
      <div ref={track} className="pv-track" tabIndex={many ? 0 : -1} role="region" aria-roledescription={t('carrousel')}
           aria-label={t('Diapos du carrousel')} onKeyDown={e => snapKeys(e, index, go)}>
        {slides.map((s, i) => <div key={i} className="pv-slide" data-index={i}>{slide(s, i)}</div>)}
      </div>
      {many && <>
        <button type="button" className="pv-arrow pv-arrow-prev" aria-label={t('Diapo précédente')} disabled={index === 0} onClick={() => go(index - 1)}><Icon name="left" size={18} /></button>
        <button type="button" className="pv-arrow pv-arrow-next" aria-label={t('Diapo suivante')} disabled={index === slides.length - 1} onClick={() => go(index + 1)}><Icon name="right" size={18} /></button>
        <span className="pv-count" aria-live="polite">{t('{k} sur {n}', { k: index + 1, n: slides.length })}</span>
      </>}
    </Frame>
  )
}

/** Son : image de l'épisode s'il y en a une, puis le lecteur (lecture, position, durée). */
function AudioPreview({ post, title, ratio }: { post: Post; title: string; ratio: number | null }) {
  const cover = useSrcChain([post.preview?.url, post.has_cover ? postThumbnailPath(post.id) : null])
  const has = mediaAvailable(post)
  return (
    <div className="pv-audio">
      <Frame ratio={cover.src ? ratio : 1} className="pv-audio-cover">
        {cover.src ? <img src={cover.src} alt="" className="pv-contain" fetchPriority="high" onError={cover.fail} /> : <span className="pv-audio-icon" aria-hidden="true"><Icon name="mic" size={40} /></span>}
      </Frame>
      {has ? <audio src={postMediaPath(post.id)} controls preload="metadata" aria-label={title} /> : <Missing post={post} />}
    </div>
  )
}

/** Texte au-delà d'environ 12 lignes : replié, avec « Voir plus ». */
function LongText({ text, className = '' }: { text: string; className?: string }) {
  const ref = useRef<HTMLParagraphElement>(null)
  const [more, setMore] = useState(false)
  const [clamped, setClamped] = useState(false)
  useEffect(() => {
    const el = ref.current
    if (!el || typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(() => setClamped(el.scrollHeight > el.clientHeight + 1))
    ro.observe(el)
    return () => ro.disconnect()
  }, [text])
  return (
    <>
      <p ref={ref} className={`pv-text ${more ? '' : 'pv-clamp'} ${className}`}>{text}</p>
      {(clamped || more) && <button type="button" className="linkbtn pv-more" aria-expanded={more} onClick={() => setMore(m => !m)}>{more ? t('Voir moins') : t('Voir plus')}</button>}
    </>
  )
}

/** Texte, sondage, texte long, fil : rendu d'un post (compte, texte entier, choix, suites numérotées). */
function TextPreview({ post, layout, account }: { post: Post; layout: PreviewLayout; account: { platform: Platform; name: string | null } | null }) {
  const x = previewTexts(post)
  return (
    <article className="pv-post">
      {account && <header className="pv-post-head"><PlatformLogo platform={account.platform} size={18} /><span className="strong ellipsis">{account.name}</span></header>}
      {x.text && <LongText text={x.text} className={layout === 'poll' ? 'pv-question' : ''} />}
      {layout === 'poll' && x.choices.length > 0 && (
        <ol className="pv-poll" aria-label={t('Choix du sondage')}>{x.choices.map((c, i) => <li key={i}>{c}</li>)}</ol>
      )}
      {layout === 'long_text' && x.longText && (
        <details className="pv-long"><summary>{t('Texte long')}</summary><p className="pv-text">{x.longText}</p></details>
      )}
      {layout === 'thread' && x.thread.length > 0 && (
        <ol className="pv-thread" aria-label={t('Suite du fil')}>
          {x.thread.map((s, i) => <li key={i}><span className="pv-thread-n" aria-hidden="true">{i + 2}/{x.thread.length + 1}</span><p className="pv-text">{s}</p></li>)}
        </ol>
      )}
      {!x.text && !x.choices.length && !x.longText && !x.thread.length && <p className="pv-text muted">{t('Sans texte')}</p>}
    </article>
  )
}

/** Aperçu par nature. `stream` : vidéo lue ailleurs que sur le serveur (bibliothèque). Nature inconnue : son fichier
 *  selon son type, sinon son texte, avec une étiquette. */
export function PostPreview({ post, layout, title, stream, thumbnail, platformThumbnail, account, onOpen, onThumbnail }: {
  post: Post; layout: PreviewLayout; title: string; stream?: string | null
  /** Miniatures de repli d'une vidéo : celle de la bibliothèque, puis celle de la plateforme qui l'a publiée. */
  thumbnail?: string | null; platformThumbnail?: string | null
  account: { platform: Platform; name: string | null } | null
  onOpen: (slides: LightboxSlide[], start: number) => void; onThumbnail?: (ok: boolean) => void
}) {
  const [measured, setMeasured] = useState<Size | null>(null)
  const ratio = previewRatio(layout, { preview: post.preview, measured })
  const media = { post, title, ratio, onMeasure: setMeasured, onOpen }
  const has = mediaAvailable(post)
  const videoSrc = isMediaRemoved(post) ? null : stream || (has ? postMediaPath(post.id) : null)
  if (isTextLayout(layout)) return <TextPreview post={post} layout={layout} account={account} />
  if (layout === 'video') return <VideoPreview {...media} stream={videoSrc} thumbnail={thumbnail} platformThumbnail={platformThumbnail} onThumbnail={onThumbnail} />
  if (layout === 'image') return <ImagePreview {...media} />
  if (layout === 'carousel') return <CarouselPreview {...media} />
  if (layout === 'audio') return <AudioPreview post={post} title={title} ratio={ratio} />
  const family = (post.mime_type || '').split('/')[0]
  return (
    <div className="pv-generic">
      <span className="chip chip-sm">{t('Autre format')}</span>
      {family === 'video' ? <VideoPreview {...media} stream={videoSrc} thumbnail={thumbnail} platformThumbnail={platformThumbnail} />
        : family === 'audio' ? <AudioPreview post={post} title={title} ratio={ratio} />
        : has || post.preview ? <ImagePreview {...media} />
        : <TextPreview post={post} layout="text" account={account} />}
    </div>
  )
}
