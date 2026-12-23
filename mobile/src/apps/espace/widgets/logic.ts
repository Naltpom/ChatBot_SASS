// Widgets de l'écran d'accueil, sans React Native (testé : logic.test.ts). Un widget tourne hors de l'app, sans
// traduction ni mise en forme : l'app lui envoie des textes prêts à afficher, calculés ici à partir de
// GET /api/cm/widgets (api/src/cm/apps/content/widgets/service.py).
import type { Platform } from '../../../core/socle/types.ts'
import type { Translate } from '../../../core/socle/planning-actions.ts'
import { createFormat } from '../../../core/socle/format.ts'
import { PLATFORM_LABEL } from '../../../core/socle/platforms.ts'

export const WIDGET_NAMES = ['UpcomingPosts', 'Comments', 'Audience', 'LastVideo', 'NewPost'] as const
export type WidgetName = typeof WIDGET_NAMES[number]
/** Widgets dont les comptes se choisissent (« Nouvelle publication » n'affiche aucun chiffre). */
export const DATA_WIDGETS: WidgetName[] = ['UpcomingPosts', 'Comments', 'Audience', 'LastVideo']

export type Verdict = 'better' | 'worse' | 'usual'
export interface WidgetAccount {
  key: string; platform: Platform; id: number; name: string | null; avatar_url: string | null; needs_reconnect: boolean
  followers: number | null; followers_delta: number | null; views: number | null; views_delta: number | null; likes: number | null
}
export interface WidgetData {
  generated_at: string
  accounts: WidgetAccount[]
  totals: { followers: number | null; followers_delta: number | null; views: number | null; views_delta: number | null; likes: number | null }
  upcoming: { id: number; post_id: number; platform: Platform; account_id: number; account_name: string | null; title: string; kind: string; scheduled_at: string }[]
  upcoming_count: number
  comments: { unread: number; latest: { id: number; platform: Platform; account_id: number; account_name: string | null; author: string | null; text: string; published_at: string | null }[] }
  failed: number
  last_video: null | {
    id: number; platform: Platform; account_id: number; account_name: string | null; title: string | null; thumbnail_url: string | null
    published_at: string; views: number | null; likes: number | null; comments: number | null
    compare: null | { hours: number; sample: number; views_usual: number | null; views_ratio: number | null; views_verdict: Verdict | null; likes_usual: number | null; likes_ratio: number | null; likes_verdict: Verdict | null }
  }
}

/** Compte choisi pour un widget, avec son espace (`org_id` des listes de comptes : null = le mien, -N partagé). */
export interface AccountRef { org: number | null; platform: Platform; id: number }
/** Choix de l'écran Widgets : `accounts` null = tous les comptes de mon espace ; par widget, absent = comme les autres,
 *  liste vide = tous les comptes de mon espace. */
export interface WidgetPrefs { accounts: AccountRef[] | null; perWidget: Partial<Record<WidgetName, AccountRef[]>> }
export const DEFAULT_PREFS: WidgetPrefs = { accounts: null, perWidget: {} }

export const refKey = (a: Pick<AccountRef, 'platform' | 'id'>) => `${a.platform}:${a.id}`

export function parsePrefs(raw: string | null): WidgetPrefs {
  if (!raw) return DEFAULT_PREFS
  try {
    const p = JSON.parse(raw) as Partial<WidgetPrefs>
    const clean = (list: unknown): AccountRef[] | null => Array.isArray(list)
      ? list.filter((a): a is AccountRef => !!a && typeof a.platform === 'string' && Number.isInteger(a.id)).map(a => ({ org: a.org ?? null, platform: a.platform, id: a.id }))
      : null
    const perWidget: WidgetPrefs['perWidget'] = {}
    for (const name of DATA_WIDGETS) {
      const list = clean(p.perWidget?.[name])
      if (list) perWidget[name] = list
    }
    return { accounts: clean(p.accounts), perWidget }
  } catch {
    return DEFAULT_PREFS
  }
}

/** Comptes d'un widget : les siens, sinon ceux de tous les widgets ; null ou vide = tous les comptes de mon espace. */
export const accountsFor = (prefs: WidgetPrefs, name: WidgetName): AccountRef[] | null => prefs.perWidget[name] ?? prefs.accounts

/** Une lecture de l'API par espace : `null` = mon espace entier. Clé stable pour ne lire qu'une fois la même chose. */
export function requestsFor(refs: AccountRef[] | null): { key: string; queries: { org: number | null; accounts: string | null }[] } {
  if (refs === null || refs.length === 0) return { key: 'all', queries: [{ org: null, accounts: null }] }
  const byOrg = new Map<number | null, string[]>()
  for (const r of refs) byOrg.set(r.org, [...(byOrg.get(r.org) ?? []), refKey(r)])
  const queries = [...byOrg.entries()].sort(([a], [b]) => (a ?? 0) - (b ?? 0))
    .map(([org, keys]) => ({ org, accounts: [...keys].sort().join(',') }))
  return { key: queries.map(q => `${q.org ?? ''}=${q.accounts}`).join('|'), queries }
}

const add = (a: number | null, b: number | null) => (a == null ? b : b == null ? a : a + b)

/** Réponses de plusieurs espaces réunies en une seule, comme si un seul espace contenait tous les comptes. */
export function mergeData(parts: WidgetData[]): WidgetData | null {
  if (!parts.length) return null
  if (parts.length === 1) return parts[0]
  const totals = { ...parts[0].totals }
  for (const p of parts.slice(1)) for (const k of Object.keys(totals) as (keyof typeof totals)[]) totals[k] = add(totals[k], p.totals[k])
  const by = <T>(list: T[], at: (x: T) => string | null, desc: boolean) =>
    [...list].sort((x, y) => (desc ? -1 : 1) * ((at(x) ?? '').localeCompare(at(y) ?? '')))
  const videos = parts.map(p => p.last_video).filter(v => v != null)
  return {
    generated_at: parts.map(p => p.generated_at).sort()[0],
    accounts: parts.flatMap(p => p.accounts),
    totals,
    upcoming: by(parts.flatMap(p => p.upcoming), u => u.scheduled_at, false).slice(0, 6),
    upcoming_count: parts.reduce((s, p) => s + p.upcoming_count, 0),
    comments: {
      unread: parts.reduce((s, p) => s + p.comments.unread, 0),
      latest: by(parts.flatMap(p => p.comments.latest), c => c.published_at, true).slice(0, 5),
    },
    failed: parts.reduce((s, p) => s + p.failed, 0),
    last_video: by(videos, v => v.published_at, true)[0] ?? null,
  }
}

export type Tone = 'good' | 'bad' | 'neutral'

export interface UpcomingProps { title: string; empty: string; more: string | null; items: { when: string; title: string; account: string }[]; url: string; newUrl: string; newLabel: string }
export interface CommentsProps { title: string; count: string; countLabel: string; empty: string; items: { author: string; text: string; account: string }[]; url: string }
export interface AudienceProps { title: string; subtitle: string; rows: { label: string; value: string; delta: string | null; tone: Tone }[]; url: string }
export interface LastVideoProps { title: string; name: string; account: string; headline: string; sentence: string; tone: Tone; detail: string; url: string }
export interface NewPostProps { label: string; hint: string; url: string }
export interface AllProps { UpcomingPosts: UpcomingProps; Comments: CommentsProps; Audience: AudienceProps; LastVideo: LastVideoProps; NewPost: NewPostProps }

export interface Ctx { t: Translate; locale: string; now: Date; link: (path: string) => string }

const accountLabel = (platform: Platform, name: string | null) => `${name || ''}${name ? ' · ' : ''}${PLATFORM_LABEL[platform] ?? platform}`
const clip = (s: string, n: number) => (s.length > n ? `${s.slice(0, n - 1).trimEnd()}…` : s)

/** « 18:30 » aujourd'hui, « demain 9:00 », « lun. 18:30 » dans la semaine, sinon « 3 janv. 18:30 » : jamais faux
 *  entre deux actualisations, au pire moins précis. */
export function whenLabel(iso: string, ctx: Ctx): string {
  const d = new Date(iso)
  const time = d.toLocaleTimeString(ctx.locale, { hour: '2-digit', minute: '2-digit' })
  const start = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime()
  const days = Math.round((start(d) - start(ctx.now)) / 86400000)
  if (days <= 0) return time
  if (days === 1) return ctx.t('demain {heure}', { heure: time })
  if (days < 7) return `${d.toLocaleDateString(ctx.locale, { weekday: 'short' })} ${time}`
  return `${d.toLocaleDateString(ctx.locale, { day: 'numeric', month: 'short' })} ${time}`
}

const toneOf = (v: number | null | undefined): Tone => (v == null || v === 0 ? 'neutral' : v > 0 ? 'good' : 'bad')
const VERDICT_TONE: Record<Verdict, Tone> = { better: 'good', worse: 'bad', usual: 'neutral' }

export function buildProps(data: Partial<Record<WidgetName, WidgetData | null>>, ctx: Ctx): AllProps {
  const { t } = ctx
  const f = createFormat(() => ctx.locale, t)
  const up = data.UpcomingPosts
  const cm = data.Comments
  const au = data.Audience
  const lv = data.LastVideo?.last_video ?? null
  const more = up && up.upcoming_count > 3 ? t('+ {n} autres', { n: up.upcoming_count - 3 }) : null

  const compare = lv?.compare ?? null
  const ratio = compare?.views_ratio ?? null
  let headline = lv ? f.short(lv.views) : '—'
  let sentence = lv ? t('vues pour l’instant') : t('Pas encore de vidéo publiée')
  let tone: Tone = 'neutral'
  if (lv && compare && ratio != null && compare.views_verdict) {
    const gap = Math.round((ratio - 1) * 100)
    headline = compare.views_verdict === 'usual' ? t('Comme d’habitude') : `${gap > 0 ? '+' : '−'}${Math.abs(gap)} %`
    sentence = compare.views_verdict === 'usual'
      ? t('à {heures} h : dans la moyenne de vos vidéos', { heures: compare.hours })
      : t('de vues que d’habitude à {heures} h', { heures: compare.hours })
    tone = VERDICT_TONE[compare.views_verdict]
  } else if (lv && compare && compare.sample < 3) {
    sentence = t('vues : pas encore assez de vidéos pour comparer')
  }

  return {
    UpcomingPosts: {
      title: t('Prochaines publications'),
      empty: t('Rien de programmé'),
      more,
      items: (up?.upcoming ?? []).slice(0, 3).map(u => ({ when: whenLabel(u.scheduled_at, ctx), title: clip(u.title, 60), account: accountLabel(u.platform, u.account_name) })),
      url: ctx.link('/'),
      newUrl: ctx.link('/new'),
      newLabel: t('Programmer'),
    },
    Comments: {
      title: t('Commentaires'),
      count: f.short(cm?.comments.unread ?? 0),
      countLabel: t('à traiter'),
      empty: t('Tout est traité'),
      items: (cm?.comments.latest ?? []).slice(0, 3).map(c => ({ author: c.author || t('Quelqu’un'), text: clip(c.text.replaceAll(/\s+/g, ' ').trim(), 90), account: accountLabel(c.platform, c.account_name) })),
      url: ctx.link('/comments'),
    },
    Audience: {
      title: t('Audience'),
      subtitle: au ? (au.accounts.length === 1 ? accountLabel(au.accounts[0].platform, au.accounts[0].name) : t('{n} comptes', { n: au.accounts.length })) : '',
      rows: [
        { label: t('Abonnés'), value: f.short(au?.totals.followers), delta: au?.totals.followers_delta != null ? f.signed(au.totals.followers_delta) : null, tone: toneOf(au?.totals.followers_delta) },
        { label: t('Vues'), value: f.short(au?.totals.views), delta: au?.totals.views_delta != null ? f.signed(au.totals.views_delta) : null, tone: toneOf(au?.totals.views_delta) },
        { label: t("J'aime"), value: f.short(au?.totals.likes), delta: null, tone: 'neutral' },
      ],
      url: ctx.link('/stats'),
    },
    LastVideo: {
      title: t('Dernière vidéo'),
      name: lv ? clip((lv.title || '').split('\n')[0].trim() || t('Sans titre'), 70) : '',
      account: lv ? accountLabel(lv.platform, lv.account_name) : '',
      headline,
      sentence,
      tone,
      detail: lv ? t('{vues} vues · {jaime} j’aime', { vues: f.short(lv.views), jaime: f.short(lv.likes) }) : '',
      url: lv ? ctx.link(`/video/${lv.id}`) : ctx.link('/stats'),
    },
    NewPost: { label: t('Nouvelle publication'), hint: t('Programmer une vidéo'), url: ctx.link('/new') },
  }
}
