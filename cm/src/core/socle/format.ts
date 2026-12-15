// FICHIER COPIÉ depuis shared/cm-core/socle/format.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Mise en forme dans la langue choisie et libellés communs (en français : t() à l'affichage).
import type { Translate } from './planning-actions.ts'
import type { TargetStatus } from './types-accounts.ts'

export { dayKey, toLocalInput } from './dates.ts'

export const STATUS: Record<TargetStatus, { label: string; tone: 'ok' | 'warn' | 'danger' | 'muted' }> = {
  DRAFT: { label: 'Envoi de la vidéo…', tone: 'muted' },
  SCHEDULED: { label: 'Programmée', tone: 'muted' },
  DISPATCHING: { label: 'Envoi en cours', tone: 'warn' },
  PUBLISHING: { label: 'Publication en cours', tone: 'warn' },
  AWAITING_ROUTINE: { label: 'À publier par la routine', tone: 'warn' },
  ROUTINE_CLAIMED: { label: 'Routine en cours', tone: 'warn' },
  PUBLISHED: { label: 'Publiée', tone: 'ok' },
  INBOX: { label: 'Brouillon TikTok', tone: 'ok' },
  FAILED: { label: 'Échec', tone: 'danger' },
  CANCELLED: { label: 'Annulée', tone: 'muted' },
  MANUAL: { label: 'À publier à la main', tone: 'warn' },
  PAUSED: { label: 'En pause : droits', tone: 'warn' },
}

export const TIKTOK_PRIVACY: Record<string, string> = {
  PUBLIC_TO_EVERYONE: 'Tout le monde',
  MUTUAL_FOLLOW_FRIENDS: 'Amis',
  FOLLOWER_OF_CREATOR: 'Abonnés',
  SELF_ONLY: 'Moi uniquement',
}
export const TIKTOK_MUSIC_URL = 'https://www.tiktok.com/legal/page/global/music-usage-confirmation/en'
export const TIKTOK_BC_URL = 'https://www.tiktok.com/legal/page/global/bc-policy/en'

export const METRIC_LABEL: Record<string, string> = {
  followers: 'Abonnés', views: 'Vues', likes: "J'aime", comments: 'Commentaires', shares: 'Partages', saves: 'Enregistrements',
}

export function startOfWeek(d: Date): Date {
  const x = new Date(d.getFullYear(), d.getMonth(), d.getDate())
  x.setDate(x.getDate() - ((x.getDay() + 6) % 7))
  return x
}
/** Majuscule à la première lettre seulement (« Dimanche 29 nov. ») : `text-transform: capitalize` mettrait
 *  aussi « Nov. » en majuscule, alors que les mois s'écrivent en minuscules en français. */
export const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)
export const addDays = (d: Date, n: number) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n)
export const sameDay = (a: Date, b: Date) => a.toDateString() === b.toDateString()

/** Formats liés à la langue de l'app : `locale` est relue à chaque appel, les formats de nombres sont refaits quand
 *  elle change. */
export function createFormat(locale: () => string, t: Translate) {
  let fmts: { loc: string; nf: Intl.NumberFormat; compact: Intl.NumberFormat } | null = null
  const numFmts = () => {
    const loc = locale()
    if (!fmts || fmts.loc !== loc) fmts = { loc, nf: new Intl.NumberFormat(loc), compact: new Intl.NumberFormat(loc, { notation: 'compact', maximumFractionDigits: 1 }) }
    return fmts
  }
  return {
    num: (v: number | null | undefined) => (v == null ? '—' : numFmts().nf.format(v)),
    short: (v: number | null | undefined) => (v == null ? '—' : v < 10000 ? numFmts().nf.format(v) : numFmts().compact.format(v)),
    signed: (v: number | null | undefined) => (v == null ? '—' : (v > 0 ? '+' : '') + numFmts().nf.format(v)),
    fmtTime: (iso: string) => new Date(iso).toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' }),
    fmtDate: (iso: string) => new Date(iso).toLocaleDateString(locale(), { weekday: 'short', day: 'numeric', month: 'short' }),
    fmtDateTime: (iso: string) =>
      new Date(iso).toLocaleString(locale(), { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }),
    /** Date et heure d'un commentaire : « 23 nov. 14:32 » (l'année si ce n'est pas celle-ci). */
    fmtDayTime: (iso: string | null | undefined) => {
      if (!iso) return ''
      const d = new Date(iso)
      const year = d.getFullYear() !== new Date().getFullYear()
      return `${d.toLocaleDateString(locale(), { day: 'numeric', month: 'short', ...(year ? { year: 'numeric' } : {}) })} ${d.toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' })}`
    },
    fmtDuration: (s: number | null | undefined) => {
      if (s == null) return '—'
      const m = Math.floor(s / 60), r = Math.round(s % 60)
      return m ? t('{m} min {s}', { m, s: String(r).padStart(2, '0') }) : t('{s} s', { s: r })
    },
    fmtSize: (b: number) => (b >= 1024 ** 3 ? t('{n} Go', { n: (b / 1024 ** 3).toFixed(1) }) : t('{n} Mo', { n: Math.max(1, Math.round(b / 1024 ** 2)) })),
    relDay: (iso: string): string => {
      const d = new Date(iso), today = new Date()
      const start = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime()
      const diff = Math.round((start(d) - start(today)) / 86400000)
      if (diff === 0) return t("aujourd'hui")
      if (diff === 1) return t('demain')
      if (diff === -1) return t('hier')
      return d.toLocaleDateString(locale(), { weekday: 'short', day: 'numeric', month: 'short' })
    },
    pct: (v: number | null | undefined, digits = 1) =>
      v == null ? '—' : t('{n} %', { n: (v * 100).toLocaleString(locale(), { maximumFractionDigits: digits, minimumFractionDigits: v < 0.1 ? digits : 0 }) }),
    /** « à l'instant », « il y a 2 h », « hier », puis la date. */
    fmtAgo: (iso: string | null | undefined) => {
      if (!iso) return ''
      const s = (Date.now() - new Date(iso).getTime()) / 1000
      if (s < 60) return t('à l’instant')
      if (s < 3600) return t('il y a {n} min', { n: Math.floor(s / 60) })
      if (s < 86400) return t('il y a {n} h', { n: Math.floor(s / 3600) })
      if (s < 172800) return t('hier')
      return new Date(iso).toLocaleDateString(locale(), { day: 'numeric', month: 'short' })
    },
  }
}
