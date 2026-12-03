// FICHIER COPIÉ depuis shared/cm-core/i18n-en.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { mock, test } from 'node:test'
import assert from 'node:assert/strict'
import { EN_SHARED } from './i18n-en.ts'
import commun from './i18n-en-commun.ts'
import publication from './i18n-en-publication.ts'
import planning from './i18n-en-planning.ts'
import bibliotheque from './i18n-en-bibliotheque.ts'
import comptes from './i18n-en-comptes.ts'
import commentaires from './i18n-en-commentaires.ts'
import stats from './i18n-en-stats.ts'
import reglages from './i18n-en-reglages.ts'
import lancement from './i18n-en-lancement.ts'
import notifications from './i18n-en-notifications.ts'
import { PLANNING_TEXTS } from './planning-actions.ts'
import { CALENDAR_TEXTS } from './planning-calendar.ts'
import { AGENT_ACTION_LABEL } from './references.ts'
import { insights, periodText, slotText } from './stats.ts'
import { deletionDone, deletionFallback, deletionSsoHint, deletionWarning } from './account-deletion.ts'
import { makeFormat, METRIC_LABEL, STATUS } from './format.ts'
import { apiErrorOf } from './api-base.ts'
import { RIGHTS_LABEL, RIGHTS_WARNING } from './rights.ts'
import { STATUS_LABEL } from './comments.ts'
import { COMPOSER_TEXTS } from './composer.ts'
import { DATE_PART_LABEL } from './compose-dates.ts'
import { unavailable } from './compose-flow.ts'
import { BETA_ACCOUNTS, BETA_PRICES, BETA_ROLES, handleError } from './waitlist.ts'
import { RESERVED, ROLE_NAME, ROLES, STATUS_NAME } from './sharing.ts'
import { appLabel } from './security.ts'
import { stateOf, type AccountLike } from './accounts.ts'
import { COLOR_LABEL } from './groups.ts'
import type { Translate } from './i18n.ts'

// Les textes du module commun s'affichent sur le site ET dans l'app : leur anglais doit être dans le dictionnaire
// COMMUN, sinon l'un des deux projets les montrerait en français. Un seul test pour les deux projets (recopié par
// sync.mjs) ; les tests propres ne vérifient plus que leurs textes d'interface.

// Traducteur espion : relève chaque clé demandée (pas nommé `t` : i18n:check lirait ses appels comme des textes).
const asked = new Set<string>()
const spy: Translate = (k, p = {}) => { asked.add(k); return k.replace(/\{(\w+)\}/g, (_, n) => String(p[n] ?? '')) }
const fmt = (v: number | null | undefined) => String(v ?? '—')

// Chaque branche des fonctions qui traduisent : periodText, slotText (7 jours), insights, suppression du compte, format.
for (const days of [30, 365]) for (const posts of [0, 1, 3]) for (const networks of [1, 2]) {
  periodText(spy, fmt, days, { posts, views: 10, followers_delta: 5 }, networks)
}
for (let d = 0; d < 7; d++) slotText(spy, { d, s: 1, avg: 1 })
insights(spy, fmt, fmt, {
  days: 30, top: { id: 1, title: null, account_name: 'a', platform: 'tiktok', views: 9 },
  slots: { grid: [], best: { d: 0, s: 0, avg: 10 }, mean: 1, count: 10, empty: false },
  gains: { tiktok: { views: 90, followers: 1 }, youtube: { views: 10, followers: 1 } }, gainedTotal: 100,
  accounts: [{ name: 'a', posts: 0, followers_delta: 3 }, { name: 'b', posts: 0, followers_delta: 1 }], platformLabel: p => p,
})
insights(spy, fmt, fmt, {
  days: 30, top: null, slots: { grid: [], best: null, mean: 0, count: 0, empty: true }, gains: {}, gainedTotal: 0,
  accounts: [{ name: 'a', posts: 0, followers_delta: 0 }, { name: 'b', posts: 1, followers_delta: 0 }], platformLabel: p => p,
})
deletionWarning(spy); deletionDone(spy); deletionFallback('a@b.fr', spy); deletionSsoHint('apple', spy)
// Replis des erreurs de l'API (api-base.ts) : champ invalide, réseau, 429, 5xx, autre statut.
for (const [status, body] of [[422, { detail: [{ msg: 'x' }] }], [0, null], [429, null], [502, null], [404, null]] as const) apiErrorOf(status, body, spy)
// Horloge figée : « aujourd'hui / demain / hier », « il y a… » et la salutation dépendent de l'heure.
mock.timers.enable({ apis: ['Date'], now: new Date(2026, 11, 3, 12, 0).getTime() })
const f = makeFormat({ locale: () => 'fr-FR', t: spy })
const now = Date.now()
f.fmtDuration(42); f.fmtDuration(125); f.fmtSize(5e6); f.fmtSize(5e9); f.pct(0.5)
for (const d of [0, 1, -1]) f.relDay(new Date(now + d * 86400000).toISOString())
for (const s of [10, 600, 7200, 100000]) f.fmtAgo(new Date(now - s * 1000).toISOString())
f.endText(new Date(now + 30 * 60000).toISOString(), now); f.endText(new Date(now + 26 * 3600000).toISOString(), now)
for (const h of [3, 10, 20]) { mock.timers.setTime(new Date(2026, 11, 3, h).getTime()); f.greeting() }
mock.timers.reset()

// Listes de libellés (clés françaises) : liste d'attente, partage, sécurité, état d'un compte. Ce qui se lit pareil
// dans toutes les langues (« 1 », noms de domaine) n'a pas d'entrée.
const SAME = new Set(['1', 'music.chapote.fr', 'chapote.fr', 'emails.chapote.fr'])
const acc = (extra: Partial<AccountLike>): AccountLike => ({ platform: 'tiktok', id: 1, name: 'a', needs_reconnect: false, ...extra })
const LISTS = [
  ...[...BETA_ROLES, ...BETA_ACCOUNTS, ...BETA_PRICES].map(r => r[1]), handleError('youtube'), handleError('instagram'),
  ...ROLES.flatMap(r => [r[1], r[2]]), ...Object.values(ROLE_NAME), ...RESERVED, ...Object.values(STATUS_NAME), ...Object.values(COLOR_LABEL),
  ...[null, 'cm-mobile', 'cm', 'music', 'chapote', 'emails'].map(app => appLabel(app, 'web')).filter(Boolean),
  ...[{ status: 'disconnected' as const }, { needs_reconnect: true }, { missing_scopes: ['x'] }, { mode: 'routine' }, { stats: { error: 'x' } }, {}]
    .map(x => stateOf(acc(x)).label),
  // Nouvelle publication : listes et valeurs des réglages, cases de date, comptes qu'on ne peut pas choisir.
  ...COMPOSER_TEXTS, ...Object.values(DATE_PART_LABEL),
  ...[[false, true], [false, false], [true, false]].flatMap(([can_publish, needs_reconnect]) => unavailable({ can_publish, needs_reconnect, role: 'viewer' }) ?? []),
].filter(k => !SAME.has(k))

test('textes du module commun : tous dans le dictionnaire commun', () => {
  const texts = [...PLANNING_TEXTS, ...CALENDAR_TEXTS, ...Object.values(AGENT_ACTION_LABEL), ...asked,
    ...Object.values(STATUS).map(s => s.label), ...Object.values(METRIC_LABEL), ...Object.values(RIGHTS_LABEL), RIGHTS_WARNING,
    ...Object.values(STATUS_LABEL), '{n} mots au plus par mot-clé.', ...LISTS]
  assert.ok(asked.size >= 40, `espion : ${asked.size} textes seulement`)
  assert.deepEqual([...new Set(texts)].filter(k => !(k in EN_SHARED)), [])
})

test('dictionnaire commun : une clé dans un seul fichier, tous étalés dans EN_SHARED', () => {
  const parts = { commun, publication, planning, bibliotheque, comptes, commentaires, stats, reglages, lancement, notifications }
  const seen = new Map<string, string>(), twice: string[] = []
  for (const [name, part] of Object.entries(parts)) for (const k of Object.keys(part)) {
    if (seen.has(k)) twice.push(`${k} (${seen.get(k)} et ${name})`)
    else seen.set(k, name)
  }
  assert.deepEqual(twice, [])
  assert.equal(Object.keys(EN_SHARED).length, seen.size)
})

test('choix tranchés entre le site et l’app', () => {
  assert.equal(EN_SHARED['Bonjour'], 'Hello')                    // greeting() dit « Bonjour » jusqu'à 18 h
  assert.equal(EN_SHARED['Publié sur {name}'], 'Posting to {name}')
  assert.equal(EN_SHARED['Envoi…'], 'Sending…')
  assert.equal(EN_SHARED['Déconnecter'], 'Disconnect')
  assert.equal(EN_SHARED['Effacer'], 'Erase')
  assert.equal(EN_SHARED['étiqueté'], 'labeled')
})
