// Parcours du nouvel utilisateur : identité (prénom, nom, date de naissance, conditions) — même route que l'app.
// Parcours d'inscription cachés (api/src/routers/cm_journeys.py) : départ, compte provisoire, sa vidéo, finalisation.
import { call, type Account, type Platform } from '../api'
import type { Journey } from '../parcours'
import type { Answers } from '../parcours-discussion'
import type { PlatformLimits } from '../parcours-estimate'

export interface Identity {
  done: boolean; first_name: string | null; last_name: string | null; birth_date: string | null
  blocked_until: string | null; min_age: number
  legal: { cgu: string; cgv: string; privacy: string }
}
export const getIdentity = () => call<Identity>('/api/cm/mobile/identity')
export const putIdentity = (body: { first_name: string; last_name: string; birth_date: string; accept_terms: boolean }) =>
  call<Identity>('/api/cm/mobile/identity', { method: 'PUT', body: JSON.stringify(body) })

export type MissingStep = 'account' | 'identity' | 'age' | 'drive'
export interface JourneyTarget { platform: Platform; account_id: number; account_name: string | null; status: string; scheduled_at: string }
export interface JourneyVideo {
  post_id: number; title: string; caption: string | null; file_name: string | null; video_size: number
  received_bytes: number; status: string; duration_sec: number | null; scheduled: boolean; targets: JourneyTarget[]
}
export interface JourneyState {
  provisional: true; journey: Journey; now: string; expires_at: string; window_started_at: string | null
  window_minutes: number; planned_at: string | null; claimed: boolean; email: string | null; missing: MissingStep[]
  limits: { max_upload_bytes: number; part_size: number; min_lead_minutes: number }
  platforms: Record<Platform, boolean>; video: JourneyVideo | null; accounts: Account[]
}
export interface JourneyStart { journey?: Journey; redirect?: string; next?: string; state?: JourneyState }
export interface JourneyFunnel {
  journeys: { journey: Journey; steps: { step: string; count: number }[]; expired: number; plan_notify?: number; accounts: number; in_progress: number }[]
  temp: { used_bytes: number; pool_bytes: number }
}

const send = <T>(path: string, body?: unknown, method = 'POST') =>
  call<T>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) })

export const startJourney = (j: Journey) => send<JourneyStart>(`/api/cm/journeys/${j}/start`)
export const getJourney = () => call<JourneyState | { provisional: false; journey: Journey | null }>('/api/cm/journeys/me')
export const abandonJourney = () => send<{ ok: boolean }>('/api/cm/journeys/me', undefined, 'DELETE')
export const createJourneyVideo = (b: { file_name: string; video_size: number; title: string; caption: string; scheduled_at?: string }) =>
  send<{ post_id: number; part_size: number; part_count: number }>('/api/cm/journeys/video', b)
export const scheduleJourney = (b: { targets: { platform: Platform; account_id: number; options: Record<string, unknown> }[]; scheduled_at?: string }) =>
  send<JourneyState>('/api/cm/journeys/schedule', b)
export const claimJourneyAccount = (email: string, password: string) => send<JourneyState>('/api/cm/journeys/account', { email, password })
export const claimJourneyGoogle = (credential: string) => send<JourneyState>('/api/cm/journeys/account/google', { credential })
export const finaliseJourney = () => send<{ finalised: boolean; missing?: MissingStep[] }>('/api/cm/journeys/finalise')
export const getJourneyFunnel = (days?: number) => call<JourneyFunnel>(`/api/cm/journeys/admin${days ? `?days=${days}` : ''}`)
export const updateJourneyVideo = (b: { title?: string; caption?: string }) => send<JourneyState>('/api/cm/journeys/video', b, 'PATCH')

// ---- Parcours « discussion » (api/src/routers/cm_journeys_discussion.py)
export interface DiscussionTest {
  post_id: number; platform: Platform; account_id: number; status: string; scheduled_at: string | null
  published_at: string | null; url: string | null; sent: boolean; error: string | null; notice: string | null
}
export interface DiscussionState extends JourneyState {
  chat: { step: string; answers: Answers; at: string } | null
  test: DiscussionTest | null
  platform_limits: PlatformLimits
  plan_notify: boolean
  ai: { available: boolean; provider: string | null }
  test_lead_minutes: number
  comment_watch_minutes: number
}
export interface CaptionSuggestion { title: string; caption: string; hashtags: string[]; unchanged: boolean }
export interface TestComment { id: number; author: string | null; text: string; published_at: string | null; mine: boolean }
export interface TestComments {
  state: 'none' | 'waiting' | 'unsupported' | 'ready'; platform?: Platform; comments: TestComment[]; url?: string | null; watching?: boolean
}
export const getDiscussion = () => call<DiscussionState>('/api/cm/journeys/discussion/state')
export const saveDiscussionChat = (step: string, answers: Answers) =>
  send<{ ok: boolean }>('/api/cm/journeys/discussion/chat', { step, answers }, 'PUT')
export const captionHelp = (b: { mode: 'suggest' | 'spelling' | 'reword'; description?: string; title?: string; caption?: string; hashtags?: string[] }) =>
  send<CaptionSuggestion>('/api/cm/journeys/discussion/caption', b)
export const getTestComments = () => call<TestComments>('/api/cm/journeys/discussion/comments')
export const setPlanNotify = (on: boolean) => send<{ on: boolean }>('/api/cm/journeys/discussion/plan-notify', { on }, 'PUT')
