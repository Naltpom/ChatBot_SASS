// Réglages de YouTube Studio saisis dans le Composer : date d'enregistrement et playlists écrites une par ligne.
import type { YouTubePlaylistRef } from '../../../core/socle/youtube.ts'

/** Date d'enregistrement AAAA-MM-JJ qui existe au calendrier. */
export function isRecordingDate(v: string): boolean {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(v)
  if (!m) return false
  const d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]))
  return d.getUTCFullYear() === +m[1] && d.getUTCMonth() === +m[2] - 1 && d.getUTCDate() === +m[3]
}

// Identifiant de playlist YouTube : « PL » puis au moins 16 caractères (même règle que le site).
const PLAYLIST_ID = /^PL[\w-]{16,}$/

/** Playlists → une ligne chacune (identifiant ou titre). */
export const playlistLines = (refs: readonly YouTubePlaylistRef[]): string => refs.map(p => ('id' in p ? p.id : p.title)).join('\n')

/** Lignes saisies → playlists : un identifiant reconnu, sinon un titre ; lignes vides ignorées. */
export const playlistRefs = (text: string): YouTubePlaylistRef[] => text.split('\n').map(s => s.trim()).filter(Boolean)
  .map(s => (PLAYLIST_ID.test(s) ? { id: s } : { title: s }))
