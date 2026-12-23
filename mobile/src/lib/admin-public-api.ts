// Partie publique des appels d'administration : nouveautés, textes légaux à accepter et re-vérification du téléphone.
import type { NewsItem, NewsUnseen } from '../core/socle/news.ts'
import type { PendingLegal } from '../core/socle/types-admin.ts'
import { call } from './http'

const send = <T>(method: string, path: string, body?: unknown) =>
  call<T>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) })

export const getNews = () => call<NewsItem[]>('/api/cm/changelog?platform=app')
export const getNewsUnseen = () => call<NewsUnseen>('/api/cm/changelog/unseen?platform=app')
export const markNewsSeen = () => call<{ ok: boolean }>('/api/cm/changelog/seen', { method: 'POST' })
export const getLegalPending = () => call<{ pending: PendingLegal[] }>('/api/cm/legal/pending')
export const acceptLegal = (ids: number[]) =>
  call<{ pending: PendingLegal[] }>('/api/cm/legal/accept', { method: 'POST', body: JSON.stringify({ ids }) })
// Re-vérification du téléphone (api/src/cm/apps/espace/mobile/router.py, POST /step-up) : défi de /api/auth/2fa/step-up,
// puis code ou empreinte ; rend une session `mfa` d'une heure.
export interface StepUpChallenge { twofa_required: true; challenge: string; methods: { totp: boolean; passkey: boolean; recovery: boolean } }
export const stepUpChallenge = () => send<StepUpChallenge>('POST', '/api/auth/2fa/step-up')
export const stepUpVerify = (body: { challenge: string; method: 'totp' | 'recovery' | 'biometric'; code?: string; key_id?: number; secret?: string }) =>
  send<{ session: string; expires_in: number }>('POST', '/api/cm/mobile/step-up', body)
