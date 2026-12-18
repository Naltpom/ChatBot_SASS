// Modération et morceau du jour du réseau social de l'app Ghost Hands (/api/admin/music/social).
import { call } from '../../api'
import type { Page } from '../api'

const S = '/api/admin/music/social'
const send = <T>(method: string, path: string, body?: unknown) =>
  call<T>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) })

export type ReportStatus = 'open' | 'hidden' | 'dismissed'
export type ReportKind = 'post' | 'image' | 'comment' | 'message' | 'profile'
export type Motive = 'spam' | 'harassment' | 'hate' | 'sexual' | 'violence' | 'copyright' | 'impersonation' | 'other'
export interface Report {
  id: number; kind: ReportKind; target_id: number; motive: Motive; reason: string; status: ReportStatus
  created_at: string; resolved_at: string | null; reporter: string | null; author: string | null
  target: { gone?: boolean; title?: string; credit_name?: string; body?: string; handle?: string; display_name?: string; bio?: string; image?: string | null }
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

/** Image d'une publication, servie par l'API de l'app. */
export const imageUrl = (name: string) => `/api/music/app/images/${encodeURIComponent(name)}`

export interface CheckGrid { title: string; instrument: string; bpm: number; beats_per_bar: number; steps_per_beat: number; bars: number; notes: number[][]; version: number; image: string | null }
export interface CheckItem {
  id: number; user_id: number; author: string | null; credit_name: string; status: string; current: CheckGrid; previous: CheckGrid | null
  changed: { notes: boolean; image: boolean } | null; checked_at: string | null; since: string; late: boolean; votes: number; comments: number
}
export const getChecks = (offset: number) => call<{ items: CheckItem[]; total: number; next_offset: number | null }>(`${S}/reviews?offset=${offset}`)
export const postCheck = (id: number, action: 'ok' | 'hide_post' | 'hide_image', motive: Motive = 'other') =>
  send<void>('POST', `${S}/reviews/${id}`, { action, motive })

export type AppealStatus = 'pending' | 'upheld' | 'reversed'
export interface Appeal {
  id: number; kind: ReportKind; target_id: number; motive: Motive; preview: Report['target']; created_at: string; appeal: string
  appeal_at: string; appeal_status: AppealStatus; decided_at: string | null; user_id: number; author: string | null
}
export const getAppeals = (status: AppealStatus, offset: number) =>
  call<{ items: Appeal[]; counts: Record<string, number>; next_offset: number | null }>(`${S}/appeals?status=${status}&offset=${offset}`)
    .then(d => ({ ...d, total: d.counts[status] ?? 0 }) as Page<Appeal> & { counts: Record<string, number> })
export const decideAppeal = (id: number, action: 'uphold' | 'reverse') => send<Appeal>('PATCH', `${S}/appeals/${id}`, { action })

export const MOTIVES_BY_KIND: Record<ReportKind, Motive[]> = {
  post: ['spam', 'sexual', 'hate', 'copyright', 'other'],
  image: ['sexual', 'violence', 'hate', 'copyright', 'impersonation', 'other'],
  comment: ['spam', 'harassment', 'hate', 'sexual', 'other'],
  message: ['spam', 'harassment', 'hate', 'sexual', 'other'],
  profile: ['impersonation', 'spam', 'hate', 'other'],
}
