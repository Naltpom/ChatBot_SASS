// Analytics YouTube d'une vidéo (fiche vidéo) : règles d'affichage sans React (testées : youtube-analytics.test.ts).
// Données : GET /api/cm/videos/{id}/analytics (api/src/cm/apps/content/calendar/router.py, permission yt-analytics.readonly).

export type RetentionPoint = [ratio: number, watch: number, relative: number | null]
export interface VideoAnalytics {
  available: boolean
  reason?: 'not_youtube' | 'disabled' | 'scope' | 'reconnect' | 'error'
  message?: string
  video_id?: string; duration_sec?: number | null; updated_at?: string
  period?: { start: string; end: string }
  totals?: Partial<Record<'views' | 'estimatedMinutesWatched' | 'averageViewDuration' | 'averageViewPercentage' | 'likes'
    | 'comments' | 'shares' | 'subscribersGained' | 'subscribersLost', number | null>>
  retention?: RetentionPoint[]
  traffic?: { source: string; views: number | null }[]
}

/** Libellés français des sources de trafic (insightTrafficSourceType). */
export const TRAFFIC_LABEL: Record<string, string> = {
  SHORTS: 'Flux Shorts', YT_SEARCH: 'Recherche YouTube', RELATED_VIDEO: 'Vidéos suggérées', SUBSCRIBER: 'Abonnés',
  EXT_URL: 'Sites externes', NO_LINK_OTHER: 'Accès direct', NO_LINK_EMBEDDED: 'Lecteurs intégrés', PLAYLIST: 'Playlists',
  YT_CHANNEL: 'Page de la chaîne', NOTIFICATION: 'Notifications', YT_OTHER_PAGE: 'Autres pages YouTube',
  END_SCREEN: 'Écrans de fin', HASHTAGS: 'Hashtags', SOUND_PAGE: 'Pages de son', ANNOTATION: 'Fiches', CAMPAIGN_CARD: 'Campagnes',
  ADVERTISING: 'Publicité', LIVE_REDIRECT: 'Redirection de direct', SHORTS_CONTENT_LINKS: 'Liens des Shorts',
}

/** Courbe de rétention en chemin SVG (aire), boîte w×h ; l'axe vertical va de 0 à max(1, plus haut point). */
export function retentionPath(points: RetentionPoint[], w: number, h: number): { d: string; top: number } {
  if (!points.length) return { d: '', top: 1 }
  const top = Math.max(1, ...points.map(p => p[1]))
  const x = (r: number) => +(r * w).toFixed(1)
  const y = (v: number) => +(h - (v / top) * (h - 2)).toFixed(1)
  const line = points.map(([r, v]) => `L${x(r)},${y(v)}`).join(' ')
  return { d: `M${x(points[0][0])},${h} ${line} L${x(points.at(-1)?.[0] ?? 0)},${h} Z`, top }
}

/** Plus forte chute de spectateurs entre deux points (hors 5 % du début, où tout le monde zappe un peu) :
 *  { at: position 0-1, drop: points de pourcentage perdus } ou null. */
export function biggestDrop(points: RetentionPoint[]): { at: number; drop: number } | null {
  let best: { at: number; drop: number } | null = null
  for (let i = 1; i < points.length; i++) {
    if (points[i][0] <= 0.05) continue
    const drop = points[i - 1][1] - points[i][1]
    if (drop > 0 && (!best || drop > best.drop)) best = { at: points[i][0], drop }
  }
  return best && best.drop >= 0.02 ? { at: best.at, drop: Math.round(best.drop * 100) } : null
}

/** Rétention comparée aux vidéos YouTube de même durée (moyenne de relativeRetentionPerformance, 0-1). */
export function relativeLevel(points: RetentionPoint[]): 'above' | 'average' | 'below' | null {
  const vals = points.map(p => p[2]).filter((v): v is number => v != null)
  if (!vals.length) return null
  const m = vals.reduce((a, b) => a + b, 0) / vals.length
  return m >= 0.6 ? 'above' : m <= 0.4 ? 'below' : 'average'
}

/** Durée en « 1 min 05 » / « 42 s ». */
export function fmtSeconds(s: number | null | undefined): string {
  if (s == null || !isFinite(s)) return '—'
  const t = Math.round(s)
  return t >= 60 ? `${Math.floor(t / 60)} min ${String(t % 60).padStart(2, '0')}` : `${t} s`
}
