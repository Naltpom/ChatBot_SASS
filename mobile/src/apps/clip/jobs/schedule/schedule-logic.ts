// Programmer une série de clips : comptes retenus, cibles d'une publication, lignes de l'aperçu, sans interface.
import { planSeries, type Clip } from '../../../../core/apps/clip/jobs/clip.ts'
import { SERIES_MIN_RANGE_MIN, notBefore, orderClips, toMin, type SeriesPrefs } from '../../../../core/apps/clip/jobs/clip-jobs.ts'
import type { Platform } from '../../../../core/socle/types.ts'
import type { Account } from '../../../../lib/api'
import type { Opts } from '../../../../lib/platforms'

type Acc = Pick<Account, 'platform' | 'id' | 'name' | 'handle' | 'username'>

/** Réseaux qui publient une vidéo courte. */
export const VIDEO_PLATFORMS: readonly Platform[] = ['tiktok', 'youtube', 'instagram', 'facebook']

export const accountKey = (a: Pick<Account, 'platform' | 'id'>): string => `${a.platform}:${a.id}`

/** Comptes où l'on peut programmer une vidéo tout de suite (pas de reconnexion en attente). */
export function videoAccounts<A extends Pick<Account, 'platform' | 'can_publish' | 'needs_reconnect'>>(list: readonly A[]): A[] {
  return list.filter(a => VIDEO_PLATFORMS.includes(a.platform) && a.can_publish && !a.needs_reconnect)
}

export const accountName = (a: Acc, label: Readonly<Record<string, string>>): string =>
  a.name || (a.handle ? `@${a.handle}` : a.username ? `@${a.username}` : `${label[a.platform] ?? a.platform} ${a.id}`)

/** « TikTok Mon compte », un par compte : comptes retenus sur le clip programmé. */
export const accountsLabel = (chosen: readonly Acc[], label: Readonly<Record<string, string>>): string[] =>
  chosen.map(a => `${label[a.platform] ?? a.platform} ${accountName(a, label)}`)

export interface SeriesTarget { platform: Platform; account_id: number; scheduled_at: string; options: Record<string, unknown> }

/** Cibles d'une publication de clip, une par compte. Titre et texte du clip valent pour tous les réseaux, la miniature
 *  est laissée au réseau et le Reel d'essai n'a pas de version en plus : un texte, une image ou une version choisis
 *  pour un clip ne vaudraient pas pour les autres clips de la série. */
export function targetsFor(chosen: readonly Pick<Account, 'platform' | 'id'>[], opts: Readonly<Record<string, Opts | undefined>>, at: Date,
  toApi: (platform: Platform, o: Opts) => Record<string, unknown>): SeriesTarget[] {
  return chosen.map(a => {
    const o = { ...opts[accountKey(a)], text: '', title: '', description: '', coverMs: null, versions: [] } as unknown as Opts
    return { platform: a.platform, account_id: a.id, scheduled_at: at.toISOString(), options: toApi(a.platform, o) }
  })
}

/** Envoi de la vidéo d'une publication tout juste créée. En cas d'échec, la publication est annulée au mieux : restée
 *  en réception, elle garderait la référence du clip et chaque relance serait refusée comme doublon. */
export async function sendOrCancel(send: () => Promise<unknown>, cancel: () => Promise<unknown>): Promise<void> {
  try {
    await send()
  } catch (e) {
    await Promise.resolve().then(cancel).catch(() => {})
    throw e
  }
}

/** Heures déjà prévues sur chaque compte choisi (clé `plateforme:id`), d'après les cibles des publications à venir. */
export function plannedBy(posts: readonly { targets: readonly { platform: string; account_id: number; scheduled_at: string | null }[] }[],
  keys: readonly string[]): Record<string, Date[]> {
  const by: Record<string, Date[]> = Object.fromEntries(keys.map(k => [k, [] as Date[]]))
  for (const p of posts) {
    for (const tg of p.targets) {
      const k = `${tg.platform}:${tg.account_id}`
      if (by[k] && tg.scheduled_at) by[k].push(new Date(tg.scheduled_at))
    }
  }
  return by
}

export interface SeriesPlan {
  /** Premier jour de la série (heure ignorée). */
  start: Date
  /** Heures déjà prévues, une liste par compte choisi. */
  existing: Date[][]
  /** Heures choisies à la main (ms depuis l'epoch), par clip. */
  moved: Readonly<Record<string, number>>
  /** Clips retirés de la série. */
  skipped: ReadonlySet<string>
}
export interface SeriesRow<C> { clip: C; at: Date | null }

/** Lignes de l'aperçu : clips créés dans l'ordre choisi, sans les retirés, chacun à son créneau ou à l'heure choisie à la
 *  main ; aucun créneau proposé avant maintenant + 20 min ; plage horaire trop courte : aucun créneau. */
export function seriesRows<C extends Pick<Clip, 'id' | 'status' | 'score' | 'start'>>(prefs: SeriesPrefs, clips: readonly C[],
  planned: SeriesPlan, now: Date): SeriesRow<C>[] {
  const todo = orderClips(clips.filter(c => c.status === 'done'), prefs.order).filter(c => !planned.skipped.has(c.id))
  const from = toMin(prefs.from), to = toMin(prefs.to)
  const slots = to - from >= SERIES_MIN_RANGE_MIN
    ? planSeries(todo.length, { start: planned.start, from, to, perDay: prefs.perDay, mode: prefs.mode,
      existing: planned.existing.length ? planned.existing : [[]], notBefore: notBefore(now) })
    : []
  return todo.map((clip, i) => {
    const m = planned.moved[clip.id]
    return { clip, at: m != null ? new Date(m) : slots[i] ?? null }
  })
}

export interface NetworkProblem<A> { account: A; problem: string; clips: string[] }

/** Problèmes des réglages d'un réseau, évalués pour chaque clip (durée, taille) : un message par compte et par problème,
 *  avec les identifiants des clips concernés. */
export function networkProblems<A extends Pick<Account, 'platform' | 'id'>, C extends Pick<Clip, 'id'>>(chosen: readonly A[],
  clips: readonly C[], check: (a: A, clip: C) => string[]): NetworkProblem<A>[] {
  const out: NetworkProblem<A>[] = []
  for (const a of chosen) {
    const byProblem = new Map<string, NetworkProblem<A>>()
    for (const c of clips) {
      for (const problem of check(a, c)) {
        const hit = byProblem.get(problem)
        if (hit) hit.clips.push(c.id)
        else { const p = { account: a, problem, clips: [c.id] }; byProblem.set(problem, p); out.push(p) }
      }
    }
  }
  return out
}
