// Chrono du questionnaire de la liste d'attente (« une minute chrono* ») et petites phrases de fin selon la façon
// de répondre. Sans React, testé (waitlist-chrono.test.ts). Le site compte le temps actif (onglet visible) par écran ;
// l'API garde la référence et borne chaque envoi au temps réellement écoulé (routers/cm_launch.py, _merge_timing).
import type { BetaTiming } from '../api'
import type { Screen } from './waitlist-wizard'

export const CHRONO_MS = 60_000

const blank = (): BetaTiming => ({ active_ms: 0, steps: {}, backs: 0, resumes: 0, edits: 0 })

export class Chrono {
  t: BetaTiming
  screen: Screen | null = null
  private since = 0
  private running = false
  private now: () => number

  constructor(init?: Partial<BetaTiming> | null, now: () => number = () => performance.now()) {
    const b = blank()
    this.t = { ...b, ...(init || {}), steps: { ...(init?.steps || {}) } }
    for (const k of ['active_ms', 'backs', 'resumes', 'edits'] as const) this.t[k] = Number(this.t[k] || 0)
    this.now = now
  }

  private step(s: Screen) {
    return (this.t.steps[s] ||= { ms: 0, first_ms: null, visits: 0 })
  }

  /** Reporte le temps écoulé depuis le dernier point sur l'écran en cours (l'intro n'entre pas dans le chrono). */
  flush() {
    if (!this.running || !this.screen) return
    const at = this.now()
    const dt = Math.max(0, at - this.since)
    this.since = at
    this.step(this.screen).ms += dt
    if (this.screen !== 'intro') this.t.active_ms += dt
  }

  /** Arrivée sur un écran (`back` : retour en arrière). */
  enter(s: Screen, back = false) {
    this.flush()
    if (back) this.t.backs += 1
    this.screen = s
    this.step(s).visits += 1
    if (!this.running) { this.running = true }
    this.since = this.now()
  }

  /** Onglet caché, page quittée, demande finalisée. */
  pause() { this.flush(); this.running = false }

  /** Retour sur l'onglet : `count` = une vraie pause (pas un simple changement d'écran). */
  resume(count = true) {
    if (this.running || !this.screen) return
    this.running = true
    this.since = this.now()
    if (count) this.t.resumes += 1
  }

  /** Premier geste sur l'écran (choix, frappe, case) : le temps d'hésitation, une seule fois. */
  touch() {
    if (!this.screen) return
    this.flush()
    const st = this.step(this.screen)
    if (st.first_ms == null) st.first_ms = Math.round(st.ms)
  }

  /** Temps du chrono (sans l'intro), à l'instant. */
  elapsed(): number {
    const live = this.running && this.screen && this.screen !== 'intro' ? Math.max(0, this.now() - this.since) : 0
    return this.t.active_ms + live
  }

  /** Ce qu'on envoie à l'API (millisecondes entières). */
  snapshot(): BetaTiming {
    this.flush()
    const steps: BetaTiming['steps'] = {}
    for (const [k, v] of Object.entries(this.t.steps)) {
      if (v) steps[k as Screen] = { ms: Math.round(v.ms), first_ms: v.first_ms == null ? null : Math.round(v.first_ms), visits: v.visits }
    }
    return { active_ms: Math.round(this.t.active_ms), steps, backs: this.t.backs, resumes: this.t.resumes, edits: this.t.edits }
  }
}

/** « 0:42 » ; au-delà d'une heure, « 61:05 » (on ne s'attend pas à ce que ça arrive). */
export function clock(ms: number): string {
  const s = Math.max(0, Math.floor(ms / 1000))
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

/** Compte à rebours de la minute : temps restant, puis dépassement (« +0:07 »). */
export function countdown(ms: number): { text: string; over: boolean; left: number } {
  const left = CHRONO_MS - ms
  return left >= 0 ? { text: clock(left + 999), over: false, left: left / CHRONO_MS } : { text: `+${clock(-left)}`, over: true, left: 0 }
}

export interface Remark { key: string; vars?: Record<string, string | number> }
const sec = (ms: number | null | undefined) => Math.round((ms || 0) / 1000)

/** Les phrases de fin, en clés de traduction : une sur le temps total, puis jusqu'à deux sur la façon de répondre
 *  (les plus marquantes d'abord), et le classement s'il y a assez de monde. */
export function remarks(tm: BetaTiming | null | undefined, o: { nets: number; message: string; fasterThan?: number | null }): Remark[] {
  if (!tm || !tm.active_ms) return []
  const out: Remark[] = []
  const total = sec(tm.active_ms)
  const st = tm.steps || {}
  if (total < 40) out.push({ key: 'Bouclé en {s} secondes. Tu as lu les questions, au moins ?', vars: { s: total } })
  else if (total <= 60) out.push({ key: '{s} secondes : une minute chrono, comme promis.', vars: { s: total } })
  else if (total <= 120) out.push({ key: '{t}. L’astérisque, c’était un peu pour toi.', vars: { t: clock(tm.active_ms) } })
  else out.push({ key: '{m} minutes et quelques : tu as pris ton temps, et ça se voit dans tes réponses.', vars: { m: Math.floor(total / 60) } })

  const extra: Remark[] = []
  const intro = sec(st.intro?.ms)
  if (intro >= 25) extra.push({ key: '{s} secondes avant de cliquer sur « C’est parti » : lire, c’est pas ton fort ? (Je rigole.)', vars: { s: intro } })
  const role = sec(st.role?.first_ms)
  if (role >= 15) extra.push({ key: '{s} secondes pour dire qui tu es : la question existentielle du jour.', vars: { s: role } })
  const nets = sec(st.networks?.ms)
  if (nets >= 40 && o.nets >= 4) extra.push({ key: '{n} comptes notés en {s} secondes : tu en gères, du monde !', vars: { n: o.nets, s: nets } })
  else if (nets >= 40) extra.push({ key: '{s} secondes sur tes comptes : retrouver ses propres pseudos, c’est tout un sport.', vars: { s: nets } })
  else if (o.nets >= 6) extra.push({ key: '{n} comptes ? Tu n’as pas un peu trop de boulot ?', vars: { n: o.nets } })
  const price = sec(st.price?.first_ms)
  if (price >= 15) extra.push({ key: 'Le budget t’a fait réfléchir {s} secondes. C’est noté, promis.', vars: { s: price } })
  if (tm.backs >= 2) extra.push({ key: '{n} retours en arrière : j’aime les gens qui se relisent.', vars: { n: tm.backs } })
  if (tm.resumes >= 1) extra.push({ key: 'Une pause en route, et tu as fini quand même. Respect.' })
  if (o.message.trim().length >= 150) extra.push({ key: 'Et merci pour ton message : je le lirai en entier, promis.' })
  out.push(...extra.slice(0, 2))

  if (o.fasterThan != null) {
    out.push(o.fasterThan >= 50
      ? { key: 'Plus rapide que {p} % des inscrits.', vars: { p: o.fasterThan } }
      : { key: 'Plus posé que {p} % des inscrits.', vars: { p: 100 - o.fasterThan } })
  }
  return out
}
