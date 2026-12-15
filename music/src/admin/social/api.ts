// Modération et morceau du jour du réseau social de l'app Ghost Hands (/api/admin/music/social).
import { call } from '../../api'
import type { Page } from '../api'

const S = '/api/admin/music/social'
const send = <T>(method: string, path: string, body?: unknown) =>
  call<T>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) })

export type ReportStatus = 'open' | 'hidden' | 'dismissed'
export interface Report {
  id: number; kind: 'post' | 'comment' | 'message' | 'profile'; target_id: number; reason: string; status: ReportStatus
  created_at: string; resolved_at: string | null; reporter: string | null; author: string | null
  target: { gone?: boolean; title?: string; credit_name?: string; body?: string; handle?: string; display_name?: string; bio?: string }
}
export const getReports = (status: ReportStatus, offset: number) =>
  call<{ items: Report[]; counts: Record<string, number>; next_offset: number | null }>(`${S}/reports?status=${status}&offset=${offset}`)
    .then(d => ({ ...d, total: d.counts[status] ?? 0 }) as Page<Report> & { counts: Record<string, number> })
export const resolveReport = (id: number, action: 'hide' | 'dismiss') => send<Report>('PATCH', `${S}/reports/${id}`, { action })

export interface Video { platform: string; url: string }
export interface Pick { day: string; submission_id: number; piece_slug: string | null; auto: boolean; videos: Video[] }
export interface Candidate {
  id: number; title: string; credit_name: string; author: { handle: string } | null; piece: { title: string } | null
  votes: number; recent_votes: number
}
export interface Daily { settings: { daily_auto: boolean; daily_hour: number }; today: string; picks: Pick[]; candidates: Candidate[] }
export const getDaily = () => call<Daily>(`${S}/daily`)
export const putDailySettings = (body: Daily['settings']) => send<Daily['settings']>('PUT', `${S}/daily/settings`, body)
export const pickToday = (submission_id: number) => send<Pick>('POST', `${S}/daily/pick`, { submission_id })
export const unpick = (day: string) => send<void>('DELETE', `${S}/daily/${day}`)
export const putVideos = (day: string, videos: Video[]) => send<Pick>('PUT', `${S}/daily/${day}/videos`, { videos })
export const getPickNotes = (day: string) => call<Record<string, unknown>>(`${S}/daily/${day}/notes.json`)
