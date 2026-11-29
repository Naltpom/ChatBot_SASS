// Ce que l'administration de la plateforme publie pour tout le monde, côté app : « Quoi de neuf » (nouveautés de
// l'app) et les nouvelles versions des textes légaux à accepter. Contrats : api/src/routers/cm_admin_public.py.
import { call } from './http'

export interface NewsItem { id: number; title: string; body: string; platform: 'all' | 'web' | 'app'; date: string; new: boolean }
export const getNews = () => call<NewsItem[]>('/api/cm/changelog?platform=app')
export const getNewsUnseen = () => call<{ unseen: number }>('/api/cm/changelog/unseen?platform=app')
export const markNewsSeen = () => call<{ ok: boolean }>('/api/cm/changelog/seen', { method: 'POST' })

/** Version d'un texte légal à accepter (bandeau « Nos conditions évoluent ») ; `url` : page du site. */
export interface PendingLegal {
  id: number; kind: 'terms' | 'privacy' | 'sales'; version: number; title: string; summary: string | null
  published_at: string; effective_at: string; in_force: boolean; requires_acceptance: boolean; url: string
}
export const getLegalPending = () => call<{ pending: PendingLegal[] }>('/api/cm/legal/pending')
export const acceptLegal = (ids: number[]) =>
  call<{ pending: PendingLegal[] }>('/api/cm/legal/accept', { method: 'POST', body: JSON.stringify({ ids }) })
