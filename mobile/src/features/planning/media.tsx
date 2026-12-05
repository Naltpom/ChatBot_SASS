// Média 9:16 d'une publication : vignette, puis lecture de la vidéo (expo-video) avec la session de l'app ; image,
// carrousel ou texte (Threads, Facebook) : l'image ou un aperçu du texte, jamais l'icône vidéo (mediaPreview). Choix
// d'un fichier son (publication « Son » d'un podcast).
import { File } from 'expo-file-system'
import { Image } from 'expo-image'
import { useVideoPlayer, VideoView } from 'expo-video'
import { useEffect, useState } from 'react'
import { Linking, Modal, Pressable, StatusBar, View, type StyleProp, type ViewStyle } from 'react-native'
import { useSafeAreaInsets } from 'react-native-safe-area-context'
import type { MediaPreview } from '../../core/planning-actions.ts'
import { AUDIO_PICKER_TYPES, chooseSound, type PickedFile } from '../podcasts/logic.ts'
import type { Platform } from '../../lib/api'
import { API_URL, authHeaders } from '../../lib/http'
import { t } from '../../lib/i18n'
import { Icon, PlatformLogo, Txt } from '../../ui/kit'
import { radius, useTheme } from '../../ui/theme'
import { showDialog } from '../../ui/dialog'

/** Adresse complète d'un chemin de l'API (« /api/cm/assets/3/stream »), avec l'espace. */
export function apiUrl(path: string, org: number | null): string {
  if (/^https?:\/\//.test(path)) return path
  const sep = path.includes('?') ? '&' : '?'
  return `${API_URL}${path}${org != null ? `${sep}org_id=${org}` : ''}`
}
const isApi = (uri: string) => uri.startsWith(API_URL)

/** En-têtes de session (cookie) pour les images et vidéos servies par l'API. */
export function useAuthHeaders(): Record<string, string> | null {
  const [h, setH] = useState<Record<string, string> | null>(null)
  useEffect(() => { let alive = true; authHeaders().then(x => { if (alive) setH(x) }).catch(() => {}); return () => { alive = false } }, [])
  return h
}

/** Ouvre un lien externe (la publication sur la plateforme, le dossier Drive). */
export async function openLink(url: string) {
  try { await Linking.openURL(url) } catch { showDialog(t('Lien impossible à ouvrir'), url) }
}

/** Son MP3 ou M4A choisi dans les fichiers du téléphone : le fichier accepté, null si rien n'est choisi, ou le refus
 *  (clé i18n). */
export async function pickSound(): Promise<{ file: PickedFile & { name: string }; error?: undefined } | { error: string } | null> {
  const r = await File.pickFileAsync({ mimeTypes: AUDIO_PICKER_TYPES })
  if (!r || r.canceled) return null
  const picked: PickedFile = { uri: r.result.uri, name: r.result.name, size: r.result.size, type: r.result.type }
  const ok = chooseSound(picked)
  if (ok.error !== undefined) return { error: ok.error }
  return { file: { ...picked, name: ok.name, size: ok.size } }
}

function Player({ uri, headers, style }: { uri: string; headers: Record<string, string>; style: StyleProp<ViewStyle> }) {
  const player = useVideoPlayer({ uri, headers }, p => { p.play() })
  return <VideoView player={player} style={style} nativeControls contentFit="contain" fullscreenOptions={{ enable: true }} accessibilityLabel={t('Vidéo')} />
}

/** Vidéo en plein écran (fond noir, commandes du système), fermée par ✕ ou le bouton retour. */
function FullScreenPlayer({ uri, headers, onClose }: { uri: string; headers: Record<string, string>; onClose: () => void }) {
  const insets = useSafeAreaInsets()
  return (
    <Modal visible animationType="fade" onRequestClose={onClose} supportedOrientations={['portrait', 'landscape']} statusBarTranslucent>
      <StatusBar hidden />
      <View style={{ flex: 1, backgroundColor: '#000' }}>
        <Player uri={uri} headers={headers} style={{ flex: 1 }} />
        <Pressable onPress={onClose} accessibilityRole="button" accessibilityLabel={t('Fermer')} hitSlop={12}
          style={{ position: 'absolute', top: insets.top + 8, right: 12, width: 44, height: 44, borderRadius: 22, backgroundColor: 'rgba(0,0,0,0.55)', alignItems: 'center', justifyContent: 'center' }}>
          <Icon name="close" size={22} color="#fff" />
        </Pressable>
      </View>
    </Modal>
  )
}

export function PostMedia({ stream, thumb, poster, externalUrl, width = 120, fullscreen, preview, platform, itemCount }: {
  stream: string | null; thumb: string | null; externalUrl?: string | null; width?: number
  /** Image montrée en premier (miniature choisie) ; si elle ne charge pas : `thumb`. */
  poster?: string | null
  /** Lecture en plein écran au lieu de dans la vignette. */
  fullscreen?: boolean
  /** Aperçu par nature (mediaPreview) ; absent : vidéo. */
  preview?: MediaPreview
  /** Plateforme (logo quand il n'y a ni image ni texte). */
  platform?: Platform | null
  /** Carrousel : nombre d'éléments (badge). */
  itemCount?: number | null
}) {
  const { c } = useTheme()
  const headers = useAuthHeaders()
  const [playing, setPlaying] = useState(false)
  const [posterFailed, setPosterFailed] = useState(false)
  if (preview && preview.look !== 'video') {
    return <StillMedia preview={preview} sources={[poster, thumb]} externalUrl={externalUrl} width={width} platform={platform} itemCount={itemCount} headers={headers} />
  }
  const box: ViewStyle = { width, aspectRatio: 9 / 16, borderRadius: radius.md, overflow: 'hidden', backgroundColor: '#000' }
  if (playing && stream && headers && !fullscreen) return <View style={box}><Player uri={stream} headers={isApi(stream) ? headers : {}} style={{ flex: 1 }} /></View>
  const can = !!stream || !!externalUrl
  const shown = poster && !posterFailed ? poster : thumb
  return (
    <Pressable onPress={() => (stream ? setPlaying(true) : externalUrl ? openLink(externalUrl) : undefined)} disabled={!can}
      accessibilityRole="button" accessibilityLabel={stream ? t('Lire la vidéo') : externalUrl ? t('Voir la vidéo sur la plateforme') : t('Aperçu indisponible')}
      style={({ pressed }) => [box, { backgroundColor: c.surface2, opacity: pressed ? 0.8 : 1, alignItems: 'center', justifyContent: 'center' }]}>
      {shown && (!isApi(shown) || headers)
        ? <Image key={shown} source={{ uri: shown, headers: isApi(shown) ? headers || undefined : undefined }} onError={() => { if (shown === poster) setPosterFailed(true) }}
            style={{ position: 'absolute', top: 0, left: 0, right: 0, bottom: 0 }} contentFit="cover" accessibilityLabel={t('Miniature')} />
        : <Icon name="video" size={28} color={c.faint} />}
      {can ? (
        <View style={{ width: 44, height: 44, borderRadius: 22, backgroundColor: 'rgba(0,0,0,0.55)', alignItems: 'center', justifyContent: 'center' }}>
          <Icon name={stream ? 'right' : 'external'} size={22} color="#fff" strokeWidth={2.4} />
        </View>
      ) : null}
      {fullscreen && playing && stream && headers ? <FullScreenPlayer uri={stream} headers={isApi(stream) ? headers : {}} onClose={() => setPlaying(false)} /> : null}
    </Pressable>
  )
}

/** Publication sans lecture (image, carrousel, texte, ou rien à montrer) : l'image ; à défaut le début du texte ;
 *  à défaut le logo de la plateforme. Badge de nature en bas à gauche, petite flèche si la publication s'ouvre chez
 *  la plateforme. */
function StillMedia({ preview, sources, externalUrl, width, platform, itemCount, headers }: {
  preview: MediaPreview; sources: (string | null | undefined)[]; externalUrl?: string | null; width: number
  platform?: Platform | null; itemCount?: number | null; headers: Record<string, string> | null
}) {
  const { c } = useTheme()
  const [failed, setFailed] = useState<string[]>([])
  const images = preview.look === 'image' ? sources.filter((u): u is string => !!u && !failed.includes(u)) : []
  const shown = images[0] ?? null
  const badge = preview.badge ? t(preview.badge, { n: itemCount ?? '' }) : null
  const what = badge ?? (preview.look === 'text' ? t('Texte') : t('Image'))
  const box: ViewStyle = { width, aspectRatio: 9 / 16, borderRadius: radius.md, overflow: 'hidden', backgroundColor: c.surface2 }
  return (
    <Pressable onPress={externalUrl ? () => openLink(externalUrl) : undefined} disabled={!externalUrl}
      accessibilityRole={externalUrl ? 'link' : 'image'}
      accessibilityLabel={externalUrl ? `${what}, ${t('Voir la publication sur la plateforme')}` : preview.look === 'text' && preview.excerpt ? `${what} : ${preview.excerpt}` : what}
      style={({ pressed }) => [box, { opacity: pressed ? 0.8 : 1, alignItems: 'center', justifyContent: 'center' }]}>
      {shown ? (
        !isApi(shown) || headers
          ? <Image key={shown} source={{ uri: shown, headers: isApi(shown) ? headers || undefined : undefined }} onError={() => setFailed(f => [...f, shown])}
              style={{ position: 'absolute', top: 0, left: 0, right: 0, bottom: 0 }} contentFit="cover" accessible={false} />
          : null
      ) : preview.excerpt ? (
        <View style={{ position: 'absolute', top: 0, left: 0, right: 0, bottom: 0, padding: 8, paddingBottom: badge ? 28 : 8 }}>
          <Txt size={12} color={c.text} numberOfLines={11}>{preview.excerpt}</Txt>
        </View>
      ) : platform ? <PlatformLogo platform={platform} size={32} /> : null}
      {badge ? (
        <View style={{ position: 'absolute', left: 6, bottom: 6, maxWidth: width - 12, borderRadius: 999, paddingHorizontal: 8, paddingVertical: 2, backgroundColor: 'rgba(0,0,0,0.6)' }}>
          <Txt size={11} bold color="#fff" numberOfLines={1}>{badge}</Txt>
        </View>
      ) : null}
      {externalUrl ? (
        <View style={{ position: 'absolute', top: 6, right: 6, width: 28, height: 28, borderRadius: 14, backgroundColor: 'rgba(0,0,0,0.55)', alignItems: 'center', justifyContent: 'center' }}>
          <Icon name="external" size={14} color="#fff" strokeWidth={2.4} />
        </View>
      ) : null}
    </Pressable>
  )
}
