import type { AdminNews } from '../../../lib/admin-public-api'
import type { Tone } from '../shared'

export type State = AdminNews['state']
export type Platform = AdminNews['platform']
export const LIST = '/admin/nouveautes'
export const STATES: State[] = ['draft', 'scheduled', 'published']
export const STATE_LABEL: Record<State, string> = { draft: 'Brouillon', scheduled: 'Programmée', published: 'Publiée' }
export const STATE_TONE: Record<State, Tone> = { draft: 'muted', scheduled: 'info', published: 'ok' }
export const PLATFORM_LABEL: Record<Platform, string> = { all: 'Site et app', web: 'Site', app: 'App' }
