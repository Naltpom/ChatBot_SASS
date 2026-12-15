// Heure de publication trop proche (Nouvelle publication) : messages bloquants à un instant donné. Les textes sont des
// clés françaises traduites par `t` (le dictionnaire du site n'est pas chargeable hors de Vite).
import type { Platform } from '../../../lib/api'

export type Tr = (fr: string, vars?: Record<string, string | number | null | undefined>) => string
export interface TimeAccount { platform: Platform; id: number; name: string | null }
export interface TimeInput { when: 'now' | 'at'; at: string; sameTime: boolean; times: Record<string, string>; chosen: readonly TimeAccount[] }

export function timeProblems(ref: number, { when, at, sameTime, times, chosen }: TimeInput, t: Tr): string[] {
  if (when !== 'at') return []
  const soon = (d: string) => new Date(d).getTime() < ref + 14 * 60000
  if (sameTime) return soon(at) ? [t('Choisissez une heure au moins 15 minutes plus tard.')] : []
  const own = (a: TimeAccount) => times[`${a.platform}:${a.id}`]
  return chosen.filter(a => own(a) && soon(own(a))).map(a => t('{account} : choisissez une heure au moins 15 minutes plus tard.', { account: a.name }))
}
