// FICHIER COPIÉ depuis shared/cm-core/socle/networks.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  NETWORK_IDS, PAUSE_EXPIRED_TEXT, STATUSES_HEADER, STATUSES_HEADER_VALUE, canPost, filterNetworkRows, mergeTwitch,
  networkAccess, networkChips, networkClosed, networkLabel, networkRows, pausedReason, pausedRights, platformOffMessage,
  platformOffOf, postBlockedLabel, postBlockedReason, publishableAccounts, splitNetworks, twitchCanReconnect, twitchFromRow,
  twitchOffer,
} from './networks.ts'
import type { TwitchAccount } from './twitch.ts'

const acc = (platform: string, id: number, o: Record<string, unknown> = {}) =>
  ({ platform, id, name: `${platform}${id}`, needs_reconnect: false, can_publish: true, ...o }) as {
    platform: 'tiktok'; id: number; name: string; needs_reconnect: boolean; can_publish: boolean; can_post?: boolean; blocked_reason?: string
  }
const chan = (id: number, o: Partial<TwitchAccount> = {}): TwitchAccount => ({
  id, twitch_user_id: String(id), login: `chaine${id}`, display_name: `Chaîne ${id}`, profile_image_url: null, broadcaster_type: '',
  scopes: [], status: 'ok', connected_at: null, checked_at: null, ...o,
})

test('réseaux : registre puis Twitch, nom affiché', () => {
  assert.equal(NETWORK_IDS.at(-1), 'twitch')
  assert.equal(NETWORK_IDS[0], 'tiktok')
  assert.equal(networkLabel('twitch'), 'Twitch')
  assert.equal(networkLabel('youtube'), 'YouTube')
})

test('accès : platform_access, puis platform_<réseau>, sinon inconnu', () => {
  const cfg = { features: { platform_access: { tiktok: true, twitch: false } } }
  assert.equal(networkAccess(cfg, 'tiktok'), true)
  assert.equal(networkAccess(cfg, 'twitch'), false)
  assert.equal(networkAccess(cfg, 'youtube'), null)
  assert.equal(networkAccess({ features: { platform_youtube: false } }, 'youtube'), false)
  assert.equal(networkAccess({ platform_access: { threads: true } }, 'threads'), true)
  assert.equal(networkAccess(null, 'tiktok'), null)
  assert.equal(networkClosed(cfg, 'twitch'), true)
  assert.equal(networkClosed(cfg, 'youtube'), false)
})

test('Twitch à la connexion : fermé caché, ouvert proposé, serveur sans Twitch grisé, sans annonce selon Clip Maker', () => {
  const on = { features: { platform_access: { twitch: true } } }
  const off = { features: { platform_access: { twitch: false } } }
  assert.equal(twitchOffer(off, { enabled: true }, null), 'hidden')
  assert.equal(twitchOffer(on, { enabled: true }, null), 'open')
  assert.equal(twitchOffer(on, null, null), 'open')
  assert.equal(twitchOffer(on, { enabled: false }, null), 'unavailable')
  assert.equal(twitchOffer(on, null, { status: 403 }), 'hidden')
  assert.equal(twitchOffer(on, null, { status: 403, data: { code: 'platform_off', platform: 'twitch' } }), 'hidden')
  assert.equal(twitchOffer(null, null, { status: 403, data: { code: 'platform_off', platform: 'twitch' } }), 'hidden')
  assert.equal(twitchOffer(null, { enabled: true }, null), 'open')
  assert.equal(twitchOffer(null, { enabled: false }, null), 'hidden')
  assert.equal(twitchOffer(null, null, { status: 403 }), 'hidden')
  assert.equal(twitchOffer(null, null, null), 'hidden')
})

test('publication d’un compte : can_post absent = publie ; motifs', () => {
  assert.equal(canPost({}), true)
  assert.equal(canPost({ can_post: false }), false)
  assert.equal(postBlockedLabel({}), null)
  assert.equal(postBlockedLabel({ can_post: false, blocked_reason: 'platform_off' }), 'Publication fermée')
  assert.equal(postBlockedLabel({ can_post: false, blocked_reason: 'no_publishing' }), 'Ne publie pas (Clip Maker)')
  assert.equal(postBlockedLabel({ can_post: false, blocked_reason: 'nouveau' }), 'Publication fermée')
  assert.equal(postBlockedReason({ can_post: false, blocked_reason: 'platform_off' }), 'Réseau fermé pour ce compte')
  assert.equal(postBlockedReason({ can_post: true }), null)
})

test('comptes publiables : can_post faux → can_publish faux ; plateformes inconnues et Twitch écartées', () => {
  const list = [acc('tiktok', 1), acc('youtube', 2, { can_post: false, blocked_reason: 'platform_off' }), acc('twitch', 3), acc('mastodon', 4)]
  const out = publishableAccounts(list)
  assert.deepEqual(out.map(a => [a.platform, a.id, a.can_publish]), [['tiktok', 1, true], ['youtube', 2, false]])
  assert.equal(list[1].can_publish, true, 'la liste reçue n’est pas modifiée')
})

test('chaîne Twitch dans la liste des comptes : lue comme une chaîne, déconnectée ignorée', () => {
  const c = twitchFromRow({ platform: 'twitch', id: 7, name: 'Ma Chaîne', username: 'machaine', avatar_url: 'https://x/a.png', needs_reconnect: true })
  assert.equal(c.display_name, 'Ma Chaîne')
  assert.equal(c.login, 'machaine')
  assert.equal(c.profile_image_url, 'https://x/a.png')
  assert.equal(c.status, 'reconnect')
  assert.equal(twitchFromRow({ platform: 'twitch', id: 8, login: 'l' }).status, 'ok')
  assert.equal(twitchFromRow({ platform: 'twitch', id: 8, login: 'l', status: 'expired' }).status, 'reconnect')
  const split = splitNetworks([acc('tiktok', 1), { platform: 'twitch', id: 7, name: 'A' }, { platform: 'twitch', id: 9, name: 'B', status: 'disconnected' }])
  assert.deepEqual(split.accounts.map(a => a.id), [1])
  assert.deepEqual(split.twitch.map(a => a.id), [7])
})

test('chaînes des deux sources : une fois chacune, la première source gagne', () => {
  const merged = mergeTwitch([chan(1, { login: 'a' })], [chan(1, { login: 'b' }), chan(2)], null)
  assert.deepEqual(merged.map(c => [c.id, c.login]), [[1, 'a'], [2, 'chaine2']])
})

test('« Reconnecter » d’une chaîne : caché si le choix Twitch l’est ou si la ligne dit can_reconnect faux', () => {
  const row = twitchFromRow({ platform: 'twitch', id: 1, login: 'a', needs_reconnect: true, can_reconnect: false })
  assert.equal(row.can_reconnect, false)
  assert.equal('can_reconnect' in twitchFromRow({ platform: 'twitch', id: 2, login: 'b' }), false)
  const merged = mergeTwitch([chan(1)], [row])
  assert.equal(merged[0].can_reconnect, false)
  assert.equal(merged[0].login, 'chaine1')
  assert.equal(twitchCanReconnect('open', merged[0]), false)
  assert.equal(twitchCanReconnect('open', chan(1)), true)
  assert.equal(twitchCanReconnect('unavailable', chan(1)), true)
  assert.equal(twitchCanReconnect('hidden', chan(1)), false)
  assert.equal(twitchCanReconnect('open', { ...chan(1), can_reconnect: true }), true)
})

test('liste unique : à traiter d’abord (Twitch compris), puis réseaux, Twitch en dernier', () => {
  const ok = acc('tiktok', 1), bad = acc('youtube', 2, { needs_reconnect: true })
  const rows = networkRows([bad, ok], [chan(5), chan(6, { status: 'reconnect' })])
  assert.deepEqual(rows.map(r => r.key), ['youtube:2', 'twitch:6', 'tiktok:1', 'twitch:5'])
})

test('liste unique : filtres, recherche et pastilles', () => {
  const rows = networkRows([acc('tiktok', 1, { name: 'Élan' }), acc('youtube', 2)], [chan(5, { status: 'reconnect', display_name: 'Zèbre' })])
  assert.deepEqual(filterNetworkRows(rows, 'twitch', '').map(r => r.key), ['twitch:5'])
  assert.deepEqual(filterNetworkRows(rows, 'todo', '').map(r => r.key), ['twitch:5'])
  assert.deepEqual(filterNetworkRows(rows, 'all', 'elan').map(r => r.key), ['tiktok:1'])
  assert.deepEqual(filterNetworkRows(rows, 'all', 'zebre').map(r => r.key), ['twitch:5'])
  assert.deepEqual(networkChips(rows).map(c => [c.value, c.count, c.alert]),
    [['all', 3, false], ['todo', 1, true], ['tiktok', 1, false], ['youtube', 1, false], ['twitch', 1, true]])
  assert.deepEqual(networkChips(networkRows([acc('tiktok', 1)], [])).map(c => c.value), ['all'])
})

test('cible annulée par cm : réseau fermé, compte déconnecté ; annulation par la personne sans motif', () => {
  const now = Date.parse('2026-12-09T10:00:00Z')
  const target = (fail_reason: string | null, at = '2026-12-10T10:00:00Z', status = 'CANCELLED') => ({ status, fail_reason, scheduled_at: at })
  assert.equal(pausedReason(target('platform_off'), now), 'Réseau fermé pour ce compte : la publication reprendra s’il est rouvert avant son heure.')
  assert.equal(pausedReason(target('platform_off', '2026-12-08T10:00:00Z'), now), 'Réseau fermé pour ce compte : la publication n’est pas partie.')
  assert.equal(pausedReason(target('account_disconnected'), now), 'Compte déconnecté : la publication reprendra s’il est reconnecté avant son heure.')
  assert.equal(pausedReason(target(null), now), null)
  assert.equal(pausedReason(target('platform_off', undefined, 'SCHEDULED'), now), null)
})

test('refus platform_off : réseau lu dans l’erreur, message clair', () => {
  const e = (data: unknown, status = 403) => ({ status, data })
  assert.equal(platformOffOf(e({ code: 'platform_off', platform: 'twitch' })), 'twitch')
  assert.equal(platformOffOf(e({ code: 'platform_off', platform: 'myspace' })), 'unknown')
  assert.equal(platformOffOf(e({ code: 'clip_off' })), null)
  assert.equal(platformOffOf(e({ code: 'platform_off' }, 409)), null)
  assert.equal(platformOffOf(new Error('x')), null)
  assert.deepEqual(platformOffMessage(e({ code: 'platform_off', platform: 'facebook' })), ['{network} n’est pas ouvert pour votre compte.', { network: 'Facebook' }])
  assert.deepEqual(platformOffMessage(e({ code: 'platform_off' })), ['Ce réseau n’est pas ouvert pour votre compte.', {}])
  assert.equal(platformOffMessage(null), null)
})

test('en pause faute de droit : message par réseau ou par nature ; brouillon après une pause', () => {
  assert.deepEqual(pausedRights({ status: 'PAUSED', fail_reason: 'platform_off', platform: 'tiktok' }, 'video'),
    { text: 'Votre compte ne peut plus publier sur {network}.', network: 'TikTok', nature: null })
  assert.deepEqual(pausedRights({ status: 'PAUSED', fail_reason: 'kind_off', platform: 'instagram' }, 'story'),
    { text: 'Votre compte ne peut plus publier {nature} sur {network}.', network: 'Instagram', nature: 'de stories' })
  assert.equal(pausedRights({ status: 'PAUSED', fail_reason: 'kind_off', platform: 'threads' }, 'image')?.nature, 'd’images')
  assert.equal(pausedRights({ status: 'SCHEDULED', fail_reason: null, platform: 'tiktok' }, 'video'), null)
  assert.equal(pausedReason({ status: 'DRAFT', fail_reason: 'pause_expired', scheduled_at: '2026-01-01T00:00:00Z' }, 0), PAUSE_EXPIRED_TEXT)
  assert.equal(pausedReason({ status: 'DRAFT', fail_reason: null, scheduled_at: '2026-01-01T00:00:00Z' }, 0), null)
  assert.deepEqual([STATUSES_HEADER, STATUSES_HEADER_VALUE], ['X-Chapote-Statuses', 'PAUSED'])
})
