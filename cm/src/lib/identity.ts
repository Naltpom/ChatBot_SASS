// Identité du nouvel utilisateur (prénom, nom, date de naissance, conditions) : même route que l'app.
import { call } from './http'
import type { Identity } from '../core/socle/types-accounts.ts'
export type { Identity }

export const getIdentity = () => call<Identity>('/api/cm/mobile/identity')
export const putIdentity = (body: { first_name: string; last_name: string; birth_date: string; accept_terms: boolean }) =>
  call<Identity>('/api/cm/mobile/identity', { method: 'PUT', body: JSON.stringify(body) })
