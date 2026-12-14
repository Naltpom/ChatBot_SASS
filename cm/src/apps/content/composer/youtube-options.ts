// Réglages d'une cible YouTube dans la Nouvelle publication, sans React (testés avec Node) : le panneau est dans
// youtube.tsx, les règles communes au site et à l'app dans core/youtube.ts. Le site garde en plus la saisie libre des
// playlists, les fichiers de sous-titres (envoyés une fois la cible créée) et le relevé de la chaîne.
import {
  captionProblem, defaults, fromApi, isLongVideo, longVideosOn, toApi, youtubeProblems,
  type LongUploads, type YouTubeConfig, type YouTubeFormat, type YouTubeOpts as CoreOpts, type YouTubePlaylistRef,
} from '../../../core/socle/youtube.ts'

export interface CaptionPick { language: string; file: File }
export interface YouTubeOpts extends Omit<CoreOpts, 'playlists'> {
  /** Une playlist par ligne : son titre, ou son identifiant YouTube. */
  playlistText: string
  captions: CaptionPick[]
  longUploads: LongUploads
}

// Identifiant de playlist créée par une chaîne (« PL » + 16 ou 32 caractères) ; tout le reste est un titre.
const PLAYLIST_ID = /^PL[\w-]{16,}$/

export function parsePlaylists(text: string): YouTubePlaylistRef[] {
  return text.split('\n').map(s => s.trim()).filter(Boolean).map(s => (PLAYLIST_ID.test(s) ? { id: s } : { title: s }))
}
export const playlistsText = (refs: readonly YouTubePlaylistRef[]): string => refs.map(p => ('id' in p ? p.id : p.title)).join('\n')

export const youtubeDefaults = (longUploads: LongUploads | undefined): YouTubeOpts => {
  const d = defaults()
  return { ...d, playlistText: playlistsText(d.playlists), captions: [], longUploads: longUploads ?? null }
}

// Les fonctions de core ne lisent que leurs champs : les réglages propres au site passent sans gêne.
const toCore = (o: YouTubeOpts): CoreOpts => ({ ...o, playlists: parsePlaylists(o.playlistText) })

/** Options de l'API (brouillon de l'assistant) → réglages ; une option absente garde celle de `b`. */
export function youtubeFromApi(v: Record<string, unknown>, b: YouTubeOpts): YouTubeOpts {
  const c = fromApi(v, toCore(b))
  return { ...b, ...c, playlistText: playlistsText(c.playlists) }
}

export const youtubeToApi = (o: YouTubeOpts): Record<string, unknown> => toApi(toCore(o))

export interface YouTubeCtx { duration: number | null | undefined; config: YouTubeConfig | null | undefined }

/** Vidéo longue que le serveur accepte (choisie, ou imposée par la durée) : miniature choisie, libellé « Vidéo ». */
export const isLongUpload = ({ duration, config, format }: YouTubeCtx & { format?: YouTubeFormat }): boolean =>
  longVideosOn(config) && isLongVideo(duration, config, format)

/** Fichiers de sous-titres refusés : format et poids (core), langue absente ou en double. Clés françaises. */
export function captionsProblems(captions: readonly CaptionPick[]): string[] {
  const out = new Set<string>()
  const seen = new Set<string>()
  for (const c of captions) {
    const lang = c.language.trim().toLowerCase()
    if (!lang) out.add('indiquez la langue de chaque fichier de sous-titres.')
    else if (seen.has(lang)) out.add('un seul fichier de sous-titres par langue.')
    seen.add(lang)
    const p = captionProblem({ name: c.file.name, size: c.file.size })
    if (p) out.add(p)
  }
  return [...out]
}

/** Saisie refusée (core) et sous-titres refusés, en clés françaises. */
export const problemsOf = (o: YouTubeOpts, ctx: YouTubeCtx): string[] =>
  [...youtubeProblems(toCore(o), { ...ctx, longUploads: o.longUploads }), ...captionsProblems(o.captions)]
