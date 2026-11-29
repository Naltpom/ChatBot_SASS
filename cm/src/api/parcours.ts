// Parcours du nouvel utilisateur : identité (prénom, nom, date de naissance, conditions) — même route que l'app.
import { call } from '../api'

export interface Identity {
  done: boolean; first_name: string | null; last_name: string | null; birth_date: string | null
  blocked_until: string | null; min_age: number
  legal: { cgu: string; cgv: string; privacy: string }
}
export const getIdentity = () => call<Identity>('/api/cm/mobile/identity')
export const putIdentity = (body: { first_name: string; last_name: string; birth_date: string; accept_terms: boolean }) =>
  call<Identity>('/api/cm/mobile/identity', { method: 'PUT', body: JSON.stringify(body) })
