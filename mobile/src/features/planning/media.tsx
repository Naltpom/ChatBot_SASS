// Médias d'une publication : adresses de l'API et en-têtes de session, lecteur vidéo ou son (expo-video), liens
// externes, choix d'un fichier son (publication « Son » d'un podcast).
import { File } from 'expo-file-system'
import { useVideoPlayer, VideoView } from 'expo-video'
import { useEffect, useState } from 'react'
import { Linking, type StyleProp, type ViewStyle } from 'react-native'
import { AUDIO_PICKER_TYPES, chooseSound, type PickedFile } from '../../apps/espace/accounts/podcasts/logic.ts'
import { API_URL, authHeaders } from '../../lib/http'
import { t } from '../../lib/i18n'
import { showDialog } from '../../ui/dialog'

/** Adresse complète d'un chemin de l'API (« /api/cm/assets/3/stream »), avec l'espace. */
export function apiUrl(path: string, org: number | null): string {
  if (/^https?:\/\//.test(path)) return path
  const sep = path.includes('?') ? '&' : '?'
  return `${API_URL}${path}${org != null ? `${sep}org_id=${org}` : ''}`
}
/** Adresse servie par l'API : lue avec les en-têtes de session. */
export const isApi = (uri: string) => uri.startsWith(API_URL)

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

/** Lecteur d'une vidéo ou d'un son (expo-video) avec les commandes du système ; lancé dès qu'il s'affiche. */
export function MediaPlayer({ uri, headers, style, label }: { uri: string; headers: Record<string, string>; style: StyleProp<ViewStyle>; label: string }) {
  const player = useVideoPlayer({ uri, headers: isApi(uri) ? headers : {} }, p => { p.play() })
  return <VideoView player={player} style={style} nativeControls contentFit="contain" fullscreenOptions={{ enable: true }} accessibilityLabel={label} />
}
