// Administration de la boutique : /api/admin/music/* (admin de music, 2FA en production) et les membres
// (/api/music/admin/members). Chargé avec les pages d'administration seulement.
import { call } from '../api'
import type { Activity } from './activity'

const send = <T>(method: string, path: string, body?: unknown) =>
  call<T>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) })

const qs = (o: Record<string, string | number | undefined | null>) => {
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(o)) if (v !== undefined && v !== null && v !== '') p.set(k, String(v))
  return p.toString()
}

export interface Page<T> { total: number; next_offset: number | null; items: T[] }

const A = '/api/admin/music'

export interface Pricing {
  unit_price_cents: number; bundle_price_cents: number | null; sub_weekly_cents: number
  sub_monthly_cents: number; sub_yearly_cents: number; currency: string
}
export interface AbGroup { links: number; visited: number; orders: number; orders_cents: number; subscriptions: Record<string, number> }
export interface Overview {
  sheets: { total: number; published: number; private: number }
  orders: { paid: number; paid_30d: number; by_status: Record<string, number> }
  revenue_cents: { total: number; last_30d: number }
  accounts: { using_music: number; signed_up_on_music: number }
  reviews: number
  pricing: Pricing
  subscriptions: Record<string, number>
  ab: Record<'sheet' | 'sub', AbGroup>
  top_sheets: { id: number; title: string; sales: number; revenue_cents: number }[]
}
export const getOverview = () => call<Overview>(`${A}/overview`)

export interface AdminSheet {
  id: number; source_ref: string; piece_slug: string; piece_title: string; composer: string | null
  instrument: string; instrument_label: string; rights: string | null; public_domain: boolean; published: boolean
  pages: number; reel_url: string | null; price_cents: number | null; effective_price_cents: number
  released_at: string | null; sales: number; revenue_cents: number; url: string; preview: string
  likes: number | null; has_notes: boolean; owners: number; cover: string | null; videos: SheetVideo[]; level: number | null
}
export interface SheetVideo { platform: 'instagram' | 'youtube' | 'tiktok'; url: string }
export const getSheets = (o: { q?: string; status?: string; offset: number }) =>
  call<{ total: number; next_offset: number | null; sheets: AdminSheet[] }>(`${A}/sheets?${qs({ ...o, limit: 50 })}`)
    .then(d => ({ total: d.total, next_offset: d.next_offset, items: d.sheets }))
export const patchSheet = (id: number, body: { published?: boolean; price_cents?: number; reset_price?: boolean; videos?: string[] }) =>
  send<{ id: number; published: boolean; price_cents: number | null; videos: SheetVideo[] }>('PATCH', `${A}/sheets/${id}`, body)

export const uploadCover = (id: number, file: File) => {
  const fd = new FormData()
  fd.append('file', file)
  return call<{ id: number; cover: string | null }>(`${A}/sheets/${id}/cover`, { method: 'POST', body: fd })
}

export interface Owner {
  order_id: number; item_id: number; email: string | null; user_id: number | null; name: string | null
  has_account: boolean; source: 'grant' | 'purchase'; amount_cents: number; at: string | null
}
export const getOwners = (id: number) => call<{ owners: Owner[] }>(`${A}/sheets/${id}/owners`).then(d => d.owners)
export const grantSheet = (id: number, email: string, send_email: boolean) =>
  send<{ email: string; has_account: boolean; emailed: boolean }>('POST', `${A}/sheets/${id}/grant`, { email, send_email })
export const revokeGrant = (id: number, orderId: number) => send<{ revoked: boolean }>('DELETE', `${A}/sheets/${id}/grant/${orderId}`)

export const getPricing = () => call<Pricing>(`${A}/pricing`)
export const putPricing = (body: Omit<Pricing, 'currency'>) => send<Pricing>('PUT', `${A}/pricing`, body)

export type PromoKind = 'percent' | 'amount' | 'trial'
export type PromoScope = 'sheet' | 'sub' | 'both'
export interface Promo {
  id: number; code: string; kind: PromoKind; value: number; active: boolean; max_uses: number | null; uses: number
  expires_at: string | null; note: string | null; usable: boolean; trial_days: number | null; applies_to: PromoScope
}
export const getPromos = () => call<{ promos: Promo[] }>(`${A}/promos`).then(d => d.promos)
export const createPromo = (body: { code: string; kind: PromoKind; value: number; max_uses: number | null
  expires_at: string | null; note: string | null; trial_days: number | null; applies_to: PromoScope }) =>
  send<Promo>('POST', `${A}/promos`, body)
export const patchPromo = (id: number, body: { active: boolean }) => send<Promo>('PATCH', `${A}/promos/${id}`, body)

export interface AdminOrder {
  id: number; public_id: string; status: string; email: string | null; amount_cents: number; discount_cents: number
  promo_code: string | null; created_at: string; paid_at: string | null; emailed_at: string | null
  instagram_username: string | null; instagram_status: string | null; user_id: number | null; granted: boolean
  item_links: { label: string; url: string }[]
}
export const getOrders = (o: { status?: string; offset: number }) =>
  call<{ total: number; next_offset: number | null; orders: AdminOrder[] }>(`${A}/orders?${qs({ ...o, limit: 50 })}`)
    .then(d => ({ total: d.total, next_offset: d.next_offset, items: d.orders }))
export const resendOrder = (id: number) => send<{ sent: boolean }>('POST', `${A}/orders/${id}/resend`)

export interface AdminReview { id: number; rating: number; comment: string | null; hidden: boolean; date: string; user: string; sheet: string }
export const getReviews = (o: { offset: number }) =>
  call<{ total: number; next_offset: number | null; reviews: AdminReview[] }>(`${A}/reviews?${qs({ ...o, limit: 50 })}`)
    .then(d => ({ total: d.total, next_offset: d.next_offset, items: d.reviews }))
export const patchReview = (id: number, hidden: boolean) => send<{ id: number; hidden: boolean }>('PATCH', `${A}/reviews/${id}`, { hidden })

export interface TrackRow {
  code: string; instagram: string | null; source: string | null; sheet: { title: string; url: string } | null
  sent_at: string | null; first_at: string | null; last_at: string | null; events: number; visits: number
  kinds: Record<string, number>; orders: number; revenue_cents: number; variant: string | null; subscription: string | null
}
export const getTracking = (o: { offset: number }) =>
  call<{ links_sent: number; links_with_visits: number; next_offset: number | null; rows: TrackRow[] }>(`${A}/tracking?${qs({ ...o, limit: 50 })}`)
export interface TrackDetail {
  code: string
  events: { at: string; visit: string; kind: string; path: string | null }[]
  orders: { public_id: string; status: string; amount_cents: number; created_at: string; promo_code: string | null }[]
}
export const getTrackDetail = (code: string) => call<TrackDetail>(`${A}/tracking/${encodeURIComponent(code)}`)

export type GiftPlan = 'player' | 'creator'
export interface Gift { plan: GiftPlan; ends_at: string | null; since: string | null }
export interface AdminMember {
  id: number; email: string; name: string; nickname: string | null; handle: string | null; avatar_url: string | null
  created_at: string | null; last_login: string | null; status: 'active' | 'blocked'; role: 'member' | 'admin'
  owner: boolean; signup_app: string | null; orders: number; spent_cents: number; gift: Gift | null
  activity: Activity[]
}
export const getMembers = (o: { q?: string; role?: 'admin' }) =>
  call<{ total: number; items: AdminMember[] }>(`/api/music/admin/members?${qs(o)}`)
export const putMember = (id: number, body: { status?: 'active' | 'blocked'; role?: 'member' | 'admin'; gift?: { plan: GiftPlan | null; ends_at?: string | null } }) =>
  send<AdminMember>('PUT', `/api/music/admin/members/${id}`, body)

export type BetaPlatform = 'android' | 'ios'
export type BetaStatus = 'pending' | 'invited'
export interface BetaSignup {
  id: number; user_id: number; email: string; name: string; platform: BetaPlatform; play_email: string | null
  lang: string; status: BetaStatus; created_at: string | null
  notified_at: string | null; reminded_at: string | null; connected: boolean; can_notify: boolean
}
export const getBeta = (o: { platform?: BetaPlatform; status?: BetaStatus; q?: string; offset: number }) =>
  call<Page<BetaSignup> & { counts: Record<string, number> }>(`${A}/beta?${qs({ ...o, limit: 50 })}`)
export const getPlayEmails = () => call<{ emails: string[] }>(`${A}/beta/play-emails`).then(d => d.emails)
export const patchBeta = (id: number, status: BetaStatus) => send<BetaSignup>('PATCH', `${A}/beta/${id}`, { status })
export interface BetaEmail { to: string; subject: string; text: string }
export const getBetaEmail = (id: number) => call<BetaEmail>(`${A}/beta/${id}/email`)
export const sendBetaEmail = (id: number, body: { subject: string; text: string }) =>
  send<{ notified_at: string }>('POST', `${A}/beta/${id}/email`, body)

export type SubmissionStatus = 'pending' | 'selected' | 'declined'
export interface Submission {
  id: number; status: SubmissionStatus; title: string; instrument: string; bpm: number; beats_per_bar: number
  steps_per_beat: number; bars: number; notes: number[][]; credit_name: string; user_id: number; email: string
  name: string; consent_terms: string; consent_at: string; created_at: string; reviewed_at: string | null; votes: number
}
export const getSubmissions = (o: { status?: SubmissionStatus; sort?: 'new' | 'votes'; offset: number }) =>
  call<Page<Submission> & { counts: Record<string, number> }>(`${A}/submissions?${qs({ ...o, limit: 20 })}`)
export const patchSubmission = (id: number, status: SubmissionStatus) => send<Submission>('PATCH', `${A}/submissions/${id}`, { status })
export const getSubmissionNotes = (id: number) => call<Record<string, unknown>>(`${A}/submissions/${id}/notes.json`)

export interface Health {
  days: number
  funnel: { name: string; installs: number }[]
  active: { day: string; installs: number }[]
  crashes: { id: number; message: string; stack: string; fatal: boolean; count: number; version: string; platform: string; first_at: string; last_at: string }[]
}
export const getHealth = (days: number) => call<Health>(`${A}/telemetry?days=${days}`)

export type Store = 'android' | 'ios'
export type Releases = Partial<Record<Store, { build: number; version: string }>>
export const getReleases = () => call<Releases>(`${A}/release`)
export const putRelease = (store: Store, build: number, version: string) => send<Releases>('PUT', `${A}/release/${store}`, { build, version })
