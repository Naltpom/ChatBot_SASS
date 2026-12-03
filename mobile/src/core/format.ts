// FICHIER COPIÉ depuis shared/cm-core/format.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Mise en forme (dans la langue choisie) et libellés communs au site (cm/src/format.ts) et à l'app
// (mobile/src/lib/format.ts). Ne modifiez que shared/cm-core/ : `node shared/sync.mjs` recopie ce fichier dans
// cm/src/core/ et mobile/src/core/.
//
// Une fabrique plutôt que des fonctions toutes faites : la locale et la traduction appartiennent à chaque projet
// (navigateur et rechargement sur le site, téléphone et clé de rendu dans l'app). Chaque projet garde un format.ts
// d'une ligne, `export const { num, … } = makeFormat({ locale, t })`, et ses écrans n'importent rien d'autre.
// Les textes restent des appels littéraux de t (texte français entre guillemets) : les vérifications i18n des deux
// projets les lisent dans leur copie de ce fichier et exigent leur traduction anglaise dans le dictionnaire commun.
import type { Translate } from './i18n.ts'
import type { TargetStatus } from './types.ts'

export interface FormatDeps {
  /** Locale des dates et nombres, relue à chaque appel (l'app change de langue sans recharger). */
  locale: () => string
  /** Traduction du projet. */
  t: Translate
}

/** Fin d'une maintenance : quand (« aujourd'hui à 14:30 », « jeudi 4 décembre à 9:00 ») et le temps restant. */
export interface EndText { when: string; left: string | null; late: boolean }

export function makeFormat({ locale, t }: FormatDeps) {
  // Formats de nombres refaits quand la locale change (l'app change de langue sans recharger ; sur le site, la
  // locale ne change qu'avec un rechargement, donc une seule fois).
  let fmts: { loc: string; nf: Intl.NumberFormat; compact: Intl.NumberFormat } | null = null
  const numFmts = () => {
    const loc = locale()
    if (!fmts || fmts.loc !== loc) fmts = { loc, nf: new Intl.NumberFormat(loc), compact: new Intl.NumberFormat(loc, { notation: 'compact', maximumFractionDigits: 1 }) }
    return fmts
  }
  const nf = (v: number) => numFmts().nf.format(v)

  const num = (v: number | null | undefined) => (v == null ? '—' : nf(v))
  /** Nombre court : entier jusqu'à 9 999, puis « 12,3 k ». */
  const short = (v: number | null | undefined) => (v == null ? '—' : v < 10000 ? nf(v) : numFmts().compact.format(v))
  const signed = (v: number | null | undefined) => (v == null ? '—' : (v > 0 ? '+' : '') + nf(v))

  const fmtTime = (iso: string) => new Date(iso).toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' })
  const fmtDate = (iso: string) => new Date(iso).toLocaleDateString(locale(), { weekday: 'short', day: 'numeric', month: 'short' })
  const fmtDateTime = (iso: string) =>
    new Date(iso).toLocaleString(locale(), { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
  /** Date et heure d'un commentaire : « 23 nov. 14:32 » (l'année si ce n'est pas celle-ci). */
  const fmtDayTime = (iso: string | null | undefined) => {
    if (!iso) return ''
    const d = new Date(iso)
    const year = d.getFullYear() !== new Date().getFullYear()
    return `${d.toLocaleDateString(locale(), { day: 'numeric', month: 'short', ...(year ? { year: 'numeric' } : {}) })} ${d.toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' })}`
  }
  /** Durée d'une vidéo : « 42 s », « 1 min 05 ». Arrondie à la seconde AVANT de séparer les minutes : 119,6 s donne
   *  « 2 min 00 », pas « 1 min 60 ». */
  const fmtDuration = (s: number | null | undefined) => {
    if (s == null || !Number.isFinite(s)) return '—'
    const r = Math.round(s), m = Math.floor(r / 60)
    return m ? t('{m} min {s}', { m, s: String(r % 60).padStart(2, '0') }) : t('{s} s', { s: r })
  }
  const fmtSize = (b: number) => (b >= 1024 ** 3 ? t('{n} Go', { n: (b / 1024 ** 3).toFixed(1) }) : t('{n} Mo', { n: Math.max(1, Math.round(b / 1024 ** 2)) }))

  /** « aujourd'hui », « demain », « hier », sinon la date courte. */
  function relDay(iso: string): string {
    const d = new Date(iso), today = new Date()
    const start = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime()
    const diff = Math.round((start(d) - start(today)) / 86400000)
    if (diff === 0) return t("aujourd'hui")
    if (diff === 1) return t('demain')
    if (diff === -1) return t('hier')
    return d.toLocaleDateString(locale(), { weekday: 'short', day: 'numeric', month: 'short' })
  }

  /** Taux (0,123 → « 12,3 % ») ; sous 10 %, toujours `digits` décimales (« 4,0 % » à côté de « 4,5 % »). */
  const pct = (v: number | null | undefined, digits = 1) =>
    v == null ? '—' : t('{n} %', { n: (v * 100).toLocaleString(locale(), { maximumFractionDigits: digits, minimumFractionDigits: v < 0.1 ? digits : 0 }) })

  const greeting = () => { const h = new Date().getHours(); return h < 5 ? t('Bonsoir') : h < 18 ? t('Bonjour') : t('Bonsoir') }

  /** « à l'instant », « il y a 2 h », « hier », puis la date. */
  const fmtAgo = (iso: string | null | undefined) => {
    if (!iso) return ''
    const s = (Date.now() - new Date(iso).getTime()) / 1000
    if (s < 60) return t('à l’instant')
    if (s < 3600) return t('il y a {n} min', { n: Math.floor(s / 60) })
    if (s < 86400) return t('il y a {n} h', { n: Math.floor(s / 3600) })
    if (s < 172800) return t('hier')
    return new Date(iso).toLocaleDateString(locale(), { day: 'numeric', month: 'short' })
  }

  /** Fin d'une maintenance (page « Maintenance » du site et de l'app) : null sans date lisible. Le temps restant n'est
   *  donné qu'en dessous de 48 h (au-delà, la date suffit). `loc` : la locale voulue, celle du projet par défaut. */
  function endText(iso: string | null | undefined, now: number, loc: string = locale()): EndText | null {
    if (!iso) return null
    const end = new Date(iso)
    if (Number.isNaN(end.getTime())) return null
    const time = end.toLocaleTimeString(loc, { hour: '2-digit', minute: '2-digit' })
    const day = end.toLocaleDateString(loc, { weekday: 'long', day: 'numeric', month: 'long' })
    const when = new Date(now).toDateString() === end.toDateString() ? t('aujourd’hui à {h}', { h: time }) : t('{d} à {h}', { d: day, h: time })
    const ms = end.getTime() - now
    if (ms <= 0) return { when, left: null, late: true }
    const min = Math.ceil(ms / 60000)
    const left = min < 60 ? t('dans {n} min', { n: min }) : min < 48 * 60 ? t('dans {h} h {m}', { h: Math.floor(min / 60), m: String(min % 60).padStart(2, '0') }) : null
    return { when, left, late: false }
  }

  return { num, short, signed, fmtTime, fmtDate, fmtDateTime, fmtDayTime, fmtDuration, fmtSize, relDay, pct, fmtAgo, greeting, endText }
}

// Libellés communs, en clés FRANÇAISES : chaque écran les passe à son t() à l'affichage.

/** État d'une publication sur une plateforme : libellé et couleur de la pastille. */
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
}

/** Visibilité d'une vidéo TikTok (privacy_level de l'API TikTok). */
export const TIKTOK_PRIVACY: Record<string, string> = {
  PUBLIC_TO_EVERYONE: 'Tout le monde',
  MUTUAL_FOLLOW_FRIENDS: 'Amis',
  FOLLOWER_OF_CREATOR: 'Abonnés',
  SELF_ONLY: 'Moi uniquement',
}
// Pages que TikTok exige de citer avant une publication (droits de la musique, contenu de marque).
export const TIKTOK_MUSIC_URL = 'https://www.tiktok.com/legal/page/global/music-usage-confirmation/en'
export const TIKTOK_BC_URL = 'https://www.tiktok.com/legal/page/global/bc-policy/en'

/** Noms des mesures (abonnés, vues…), en clés françaises. */
export const METRIC_LABEL: Record<string, string> = {
  followers: 'Abonnés', views: 'Vues', likes: "J'aime", comments: 'Commentaires', shares: 'Partages', saves: 'Enregistrements',
}
