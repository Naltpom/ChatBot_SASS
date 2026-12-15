// Aperçu d'une publication en pleine largeur, adapté à sa nature : vidéo et son lus sur place, image et carrousel
// ouverts en plein écran (carrousel glissable), texte et sondage rendus comme un post. Cadre au ratio de la miniature
// en base dès l'ouverture (pas de saut de mise en page), sinon au ratio mesuré au chargement.
import { Image, type ImageLoadEventData } from 'expo-image'
import { useState, type ReactNode } from 'react'
import { Pressable, ScrollView, useWindowDimensions, View, type ViewStyle } from 'react-native'
import { isTextLayout, PREVIEW_RATIO_MAX, previewRatio, type PreviewLayout } from '../../../core/socle/post-preview.ts'
import type { Post } from '../../../lib/api'
import { t } from '../../../lib/i18n'
import { Icon, SCREEN_MAX_WIDTH, Txt, type IconName } from '../../../ui/kit'
import { radius, space, useTheme } from '../../../ui/theme'
import { frameLayout, frameSize } from './download-logic'
import { apiUrl, isApi, MediaPlayer, useAuthHeaders } from './media'
import { openLink } from '../../../ui/open-link'
import { MediaViewer, type Slide } from './MediaViewer'
import { PostTextPreview } from './PostTextPreview'

const AUDIO_BAR_HEIGHT = 80
const FILL = { position: 'absolute', top: 0, left: 0, right: 0, bottom: 0 } as const
type Size = { width: number; height: number }
type Headers = Record<string, string> | null

function AuthedImage({ uri, headers, placeholder, onLoad, onError }: {
  uri: string; headers: Headers; placeholder?: string | null; onLoad?: (e: ImageLoadEventData) => void; onError?: () => void
}) {
  if (isApi(uri) && !headers) return null
  const auth = (u: string) => ({ uri: u, headers: isApi(u) ? headers ?? undefined : undefined })
  return <Image key={uri} source={auth(uri)} placeholder={placeholder ? auth(placeholder) : undefined} placeholderContentFit="contain"
    onLoad={onLoad} onError={onError} style={FILL} contentFit="contain" accessible={false} />
}

function Frame({ size, onPress, label, children }: { size: Size; onPress?: () => void; label: string; children: ReactNode }) {
  const { c } = useTheme()
  const box: ViewStyle = { width: size.width, height: size.height, borderRadius: radius.md, overflow: 'hidden', backgroundColor: c.surface2,
    alignItems: 'center', justifyContent: 'center' }
  return (
    <Pressable onPress={onPress} disabled={!onPress} accessibilityRole={onPress ? 'button' : 'image'} accessibilityLabel={label}
      style={({ pressed }) => [box, { opacity: pressed ? 0.85 : 1 }]}>{children}</Pressable>
  )
}

function RoundIcon({ name }: { name: IconName }) {
  return (
    <View style={{ width: 52, height: 52, borderRadius: 26, backgroundColor: 'rgba(0,0,0,0.55)', alignItems: 'center', justifyContent: 'center' }}>
      <Icon name={name} size={24} color="#fff" strokeWidth={2.4} />
    </View>
  )
}

function Note({ text, corner = 'left' }: { text: string; corner?: 'left' | 'right' }) {
  return (
    <View style={{ position: 'absolute', bottom: 8, ...(corner === 'left' ? { left: 8 } : { right: 8 }), maxWidth: '80%', borderRadius: 999, paddingHorizontal: 10, paddingVertical: 3, backgroundColor: 'rgba(0,0,0,0.6)' }}>
      <Txt size={12} bold color="#fff" numberOfLines={1}>{text}</Txt>
    </View>
  )
}

/** Vidéo : image (miniature, sinon miniature en base, sinon celle de la plateforme), puis lecture sur place avec plein
 *  écran ; vidéo relevée hors Chapote : ouverte sur la plateforme. */
function VideoFrame({ size, sources, stream, externalUrl, missing, headers, onLoad, onSourceError, onStripTouch }: {
  size: Size; sources: (string | null | undefined)[]; stream: string | null; externalUrl?: string | null; missing: string | null
  headers: Headers; onLoad: (e: ImageLoadEventData) => void; onSourceError: (uri: string) => void; onStripTouch?: () => void
}) {
  const { c } = useTheme()
  const [playing, setPlaying] = useState(false)
  const [failed, setFailed] = useState<string[]>([])
  if (playing && stream && headers) {
    return <View onTouchStart={onStripTouch} style={{ ...size, borderRadius: radius.md, overflow: 'hidden', backgroundColor: '#000' }}><MediaPlayer uri={stream} headers={headers} style={{ flex: 1 }} label={t('Vidéo')} /></View>
  }
  const shown = sources.find((u): u is string => !!u && !failed.includes(u)) ?? null
  const open = stream ? () => setPlaying(true) : externalUrl ? () => { openLink(externalUrl) } : undefined
  return (
    <Frame size={size} onPress={open} label={stream ? t('Lire la vidéo') : externalUrl ? t('Voir la vidéo sur la plateforme') : t('Vidéo')}>
      {shown ? <AuthedImage uri={shown} headers={headers} onLoad={onLoad} onError={() => { setFailed(f => [...f, shown]); onSourceError(shown) }} />
        : <Icon name="video" size={32} color={c.faint} />}
      {open ? <RoundIcon name={stream ? 'right' : 'external'} /> : null}
      {missing && !externalUrl ? <Note text={t(missing)} /> : null}
    </Frame>
  )
}

/** Image (ou nature inconnue) : affichée en entier, plein écran au toucher. */
function ImageFrame({ size, uri, placeholder, missing, headers, onLoad }: {
  size: Size; uri: string | null; placeholder: string | null; missing: string | null; headers: Headers; onLoad: (e: ImageLoadEventData) => void
}) {
  const { c } = useTheme()
  const [failed, setFailed] = useState(false)
  const [open, setOpen] = useState(false)
  const src = uri && !failed ? uri : placeholder
  return (
    <Frame size={size} onPress={src && headers ? () => setOpen(true) : undefined} label={src ? t('Agrandir l’image') : t('Aperçu indisponible')}>
      {src ? <AuthedImage uri={src} headers={headers} placeholder={src === placeholder ? null : placeholder} onLoad={onLoad}
        onError={src === uri ? () => setFailed(true) : undefined} /> : <Icon name="layers" size={32} color={c.faint} />}
      {missing ? <Note text={t(missing)} /> : null}
      {open && src && headers ? <MediaViewer slides={[{ uri: src, video: false }]} start={0} headers={headers} onClose={() => setOpen(false)} /> : null}
    </Frame>
  )
}

/** Carrousel : toutes les diapos, glissables, « k / N » ; toucher ouvre la visionneuse sur la diapo touchée. */
function CarouselFrame({ size, slides, placeholder, headers, onLoad, onStripTouch }: {
  size: Size; slides: Slide[]; placeholder: string | null; headers: Headers; onLoad: (e: ImageLoadEventData) => void; onStripTouch?: () => void
}) {
  const { c } = useTheme()
  const [index, setIndex] = useState(0)
  const [viewerAt, setViewerAt] = useState<number | null>(null)
  return (
    <View style={{ ...size, borderRadius: radius.md, overflow: 'hidden', backgroundColor: c.surface2 }}>
      <ScrollView horizontal pagingEnabled showsHorizontalScrollIndicator={false} onTouchStart={onStripTouch}
        onMomentumScrollEnd={e => setIndex(Math.round(e.nativeEvent.contentOffset.x / size.width))}>
        {slides.map((s, k) => (
          <Frame key={`${k}-${s.uri}`} size={size} onPress={s.uri && headers ? () => setViewerAt(k) : undefined}
            label={t('Élément {k} sur {n}', { k: k + 1, n: slides.length })}>
            {!s.uri ? (k === 0 && placeholder ? <><AuthedImage uri={placeholder} headers={headers} /><Note text={t('Fichier plus disponible')} /></>
              : <Txt small muted>{t('Fichier plus disponible')}</Txt>)
              : s.video ? (k === 0 && placeholder ? <AuthedImage uri={placeholder} headers={headers} /> : <Icon name="video" size={32} color={c.faint} />)
                : <AuthedImage uri={s.uri} headers={headers} placeholder={k === 0 ? placeholder : null} onLoad={k === 0 ? onLoad : undefined} />}
            {s.uri && s.video ? <RoundIcon name="right" /> : null}
          </Frame>
        ))}
      </ScrollView>
      {slides.length > 1 ? <Note text={`${index + 1} / ${slides.length}`} corner="right" /> : null}
      {viewerAt != null && headers ? <MediaViewer slides={slides} start={viewerAt} headers={headers} onClose={() => setViewerAt(null)} /> : null}
    </View>
  )
}

/** Son : image de l'épisode s'il y en a une, puis lecteur (lecture, position, durée) au toucher. */
function AudioFrame({ size, cover, stream, missing, headers, onStripTouch }: {
  size: Size; cover: string | null; stream: string | null; missing: string | null; headers: Headers; onStripTouch?: () => void
}) {
  const { c } = useTheme()
  const [playing, setPlaying] = useState(false)
  return (
    <Frame size={size} onPress={stream && !playing ? () => setPlaying(true) : undefined} label={stream ? t('Lire le son') : t('Son')}>
      {cover ? <AuthedImage uri={cover} headers={headers} /> : <Icon name="mic" size={36} color={c.faint} />}
      {stream && !playing ? <RoundIcon name="right" /> : null}
      {playing && stream && headers ? (
        <View onTouchStart={onStripTouch} style={{ position: 'absolute', left: 0, right: 0, bottom: 0, height: AUDIO_BAR_HEIGHT, backgroundColor: '#000' }}>
          <MediaPlayer uri={stream} headers={headers} style={{ flex: 1 }} label={t('Son')} />
        </View>
      ) : null}
      {missing ? <Note text={t(missing)} /> : null}
    </Frame>
  )
}

export function PostPreview({ post, layout, missing, stream, externalUrl, platformThumb, onThumbnailError, onStripTouch }: {
  post: Post; layout: PreviewLayout
  /** Motif d'un fichier absent (downloadPlan) : mention sur l'aperçu. */
  missing: string | null
  /** Lecture de la vidéo ou du son (null : fichier absent). */
  stream: string | null
  /** Vidéo relevée hors Chapote : ouverte sur la plateforme. */
  externalUrl?: string | null
  /** Miniature relevée sur la plateforme, en dernier repli. */
  platformThumb?: string | null
  /** La miniature ordinaire ne charge pas (le téléchargement prend alors la miniature en base). */
  onThumbnailError?: () => void
  /** Un toucher commence sur ce qui glisse de côté (diapos du carrousel, barre du lecteur) : il ne doit pas changer
   *  de publication. */
  onStripTouch?: () => void
}) {
  const win = useWindowDimensions()
  const headers = useAuthHeaders()
  const [measured, setMeasured] = useState<Size | null>(null)
  const items = [...(post.items ?? [])].sort((a, b) => a.index - b.index)
  const shown = frameLayout(layout, post.mime_type, items.length)
  if (isTextLayout(shown)) return <PostTextPreview post={post} layout={shown} />

  const ratio = shown === 'audio' && !post.preview ? PREVIEW_RATIO_MAX : previewRatio(shown, { preview: post.preview, measured }) ?? 1
  const size = frameSize(ratio, Math.min(win.width, SCREEN_MAX_WIDTH) - 2 * space.lg, win.height)
  const preview = post.preview ? apiUrl(post.preview.url, null) : null
  const file = apiUrl(`/api/cm/posts/${post.id}/video`, null)
  const thumbnail = apiUrl(`/api/cm/posts/${post.id}/thumbnail`, null)
  const measure = (e: ImageLoadEventData) => { if (!post.preview) setMeasured(m => m ?? { width: e.source.width, height: e.source.height }) }

  if (shown === 'video') {
    return <VideoFrame size={size} sources={[thumbnail, preview, platformThumb]} stream={stream} externalUrl={externalUrl} missing={missing}
      headers={headers} onLoad={measure} onSourceError={u => { if (u === thumbnail) onThumbnailError?.() }} onStripTouch={onStripTouch} />
  }
  if (shown === 'audio') return <AudioFrame size={size} cover={preview} stream={stream} missing={missing} headers={headers} onStripTouch={onStripTouch} />
  if (shown === 'carousel' && items.length) {
    const slides = items.map((i): Slide => ({ uri: i.available ? apiUrl(`/api/cm/posts/${post.id}/items/${i.index}`, null) : null, video: (i.mime || '').startsWith('video/') }))
    return <CarouselFrame size={size} slides={slides} placeholder={preview} headers={headers} onLoad={measure} onStripTouch={onStripTouch} />
  }
  const main = shown === 'image' && stream ? file : shown === 'carousel' ? thumbnail : null
  return <ImageFrame size={size} uri={main} placeholder={preview} missing={missing} headers={headers} onLoad={measure} />
}
