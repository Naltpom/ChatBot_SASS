// Modération et morceau du jour du réseau social de l'app Ghost Hands (/api/admin/music/social).
import { call } from '../../api'
import type { Page } from '../api'

const S = '/api/admin/music/social'
const send = <T>(method: string, path: string, body?: unknown) =>
  call<T>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) })

export type ReportStatus = 'open' | 'hidden' | 'dismissed'
export type ReportKind = 'post' | 'comment' | 'message' | 'profile'
export type Motive = 'spam' | 'harassment' | 'hate' | 'sexual' | 'violence' | 'copyright' | 'impersonation' | 'other'
export interface Report {
  id: number; kind: ReportKind; target_id: number; motive: Motive; reason: string; status: ReportStatus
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

export interface MemberModeration {
  profile: { handle: string; display_name: string; bio: string; hidden: boolean; created_at: string } | null
  counts: { posts: number; comments: number; messages: number; friends: number; blocked_by: number; reports_open: number; reports: number; reports_made: number }
  posts: { id: number; title: string; credit_name: string; hidden: boolean; votes: number; comments: number; created_at: string }[]
  comments: { id: number; body: string; hidden: boolean; created_at: string; post: { id: number; title: string } }[]
  messages: { id: number; body: string; hidden: boolean; created_at: string; to: string | null; reports: number; reports_open: number }[]
}
export const getMemberModeration = (id: number) => call<MemberModeration>(`${S}/members/${id}`)
export const hideOfMember = (id: number, kind: ReportKind, target_id: number) => send<void>('POST', `${S}/members/${id}/hide`, { kind, target_id })
