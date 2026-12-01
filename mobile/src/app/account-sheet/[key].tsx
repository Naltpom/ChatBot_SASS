// Fiche d'un compte (comme cm/src/pages/AccountSheet.tsx), key = « <platform>:<id> » : état et reconnexion,
// chiffres, raccourcis, réglages de publication, groupes (gérés dans Partage), lien vers ses notifications,
// puis, pour le propriétaire du compte seulement (la personne à qui il appartient ; le serveur le dit par
// `can_manage`), « Changer de propriétaire » et « Déconnecter le compte ». Le serveur applique la même règle.
// Compte déconnecté (gardé, statut « disconnected ») : « Reconnecter » et, pour le propriétaire, « Supprimer les données ».
// Chaque action vise le tiroir du compte (a.org_id : null = le mien, -N = celui de la personne N), jamais celui
// de la sélection.
import { Stack, useLocalSearchParams, useRouter } from 'expo-router'
import { useEffect, useState } from 'react'
import { AppState, Linking, Pressable, StyleSheet, Switch, View } from 'react-native'
import { disconnect, openAuthorize, setYoutubeAccount, startOAuth, syncAccount, PLATFORM_LABEL, type Platform } from '../../lib/api'
import { canManage, canReconnect, getAllAccounts, isSuperadmin } from '../../lib/api-comptes'
import { fmtDateTime, short } from '../../lib/format'
import { useLoad, useSession } from '../../lib/session'
import { Avatar, Button, Card, Delta, Empty, Icon, Label, Msg, Row, Screen, Skeleton, Stat, Txt } from '../../ui/kit'
import { space, useTheme } from '../../ui/theme'
import { showDialog } from '../../ui/dialog'
import { ChangeOwnerSheet } from '../../features/accounts/components'
import { EraseSheet } from '../../features/accounts/erase'
import { BROWSER_HINT, accountKind, akey, groupsOf, isDisconnected, parseAccountKey, profileUrl, stateOf } from '../../features/accounts/logic'
import { accountAccess, type AccountAccessPerson } from '../../lib/api-partage'
import { FEATURES } from '../../lib/features'
import { t } from '../../lib/i18n'
import { GroupAvatar } from '../../ui/GroupAvatar'
import { GroupEditor } from '../../features/people/components'

const ROLE_LABEL = { admin: 'Admin', editor: 'Peut publier', viewer: 'Lecture seule' } as const
type Flash = { kind: 'err' | 'ok' | 'info'; text: string } | null

export default function AccountSheet() {
  const { c } = useTheme()
  const router = useRouter()
  const { key } = useLocalSearchParams<{ key: string }>()
  const { me, config, groups, setAccount, reloadGroups } = useSession()
  const accounts = useLoad(() => getAllAccounts(), [], 'accounts.all')
  const [msg, setMsg] = useState<Flash>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [owner, setOwner] = useState(false)
  const [newGroup, setNewGroup] = useState(false)
  const [erasing, setErasing] = useState(false)
  const [browserHint, setBrowserHint] = useState(false)
  const ref = parseAccountKey(key)
  const a = ref ? accounts.data?.find(x => x.platform === ref.platform && x.id === ref.id) : undefined

  // Retour dans l'app après la reconnexion dans le navigateur : l'état du compte est relu.
  useEffect(() => {
    const sub = AppState.addEventListener('change', s => { if (s === 'active') accounts.reload() })
    return () => sub.remove()
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  if (!a) {
    return (
      <Screen>
        <Stack.Screen options={{ title: t('Compte') }} />
        {!accounts.data ? <Skeleton h={120} n={3} /> : (
          <Empty title={t('Compte introuvable')} icon="users" action={<Button title={t('Voir les comptes')} onPress={() => router.replace('/accounts')} />}>
            {t('Ses données ont été supprimées, ou il n’est plus partagé avec vous.')}
          </Empty>
        )}
      </Screen>
    )
  }

  const name = a.name || a.username || PLATFORM_LABEL[a.platform]
  const st = stateOf(a)
  const tone = { ok: c.ok, warn: c.warn, danger: c.danger, muted: c.muted }[st.tone]
  const manage = canManage(a)
  const org = a.org_id ?? null
  const gone = isDisconnected(a)
  const upgrade = !gone && !a.needs_reconnect && (a.missing_scopes?.length ?? 0) > 0
  const stats = a.stats_available && a.stats ? a.stats : null
  // Seulement les chiffres connus : pas de tuiles « — » (même fiche pour toutes les plateformes, comme le site).
  const kpis = (stats ? [
    { label: t('Abonnés'), value: stats.followers, delta: stats.delta_followers },
    { label: t('Vues'), value: stats.views, delta: stats.delta_views },
    { label: t('J’aime'), value: stats.likes, delta: null },
    { label: t('Vidéos'), value: stats.videos, delta: null },
  ] : []).filter(k => k.value != null)
  // Déconnecté : ses groupes viennent de la liste des comptes (les groupes n'exposent que les comptes actifs).
  const mine = gone ? groups.filter(g => a.groups?.includes(g.id)) : groupsOf(groups, a)
  const run = async (id: string, fn: () => Promise<unknown>, ok: string, after?: () => void) => {
    setBusy(id); setMsg(null)
    try {
      const r = await fn() as { warning?: string | null } | undefined
      setMsg(r && typeof r === 'object' && r.warning ? { kind: 'info', text: r.warning } : { kind: 'ok', text: ok })
      accounts.reload(); reloadGroups(); after?.()
    } catch (e) { setMsg({ kind: 'err', text: (e as Error).message }) } finally { setBusy(null) }
  }
  const reconnect = async () => {
    setBusy('reconnect'); setMsg(null); setBrowserHint(true)
    try { await openAuthorize((await startOAuth(a.platform, org)).authorize_url) }
    catch (e) { setMsg({ kind: 'err', text: (e as Error).message }) }
    finally { setBusy(null); accounts.reload() }
  }
  const remove = () => {
    const routine = a.mode === 'routine'
    showDialog(routine ? t('Retirer {nom} ?', { nom: name }) : t('Déconnecter {nom} ?', { nom: name }),
      t('Chapote oublie seulement l’accès au compte. Il reste dans vos comptes et ses groupes ; ses publications à venir sont mises en attente et reprendront si vous le reconnectez.'), [
      { text: t('Annuler'), style: 'cancel' },
      { text: routine ? t('Retirer') : t('Déconnecter'), style: 'destructive', onPress: () => run('remove', () => disconnect(org, a),
        routine ? t('{account} est retiré.', { account: name }) : t('{account} est déconnecté.', { account: name })) },
    ])
  }
  const goTo = (path: '/' | '/stats' | '/comments') => { setAccount(akey(a.platform, a.id)); router.navigate(path) }
  const row = (icon: 'calendar' | 'chart' | 'bell' | 'comment', label: string, onPress: () => void, first = false) => (
    <Pressable onPress={onPress} accessibilityRole="link" style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 48,
      borderTopWidth: first ? 0 : StyleSheet.hairlineWidth, borderColor: c.border, opacity: pressed ? 0.6 : 1 })}>
      <Icon name={icon} size={20} color={c.muted} /><Txt style={{ flex: 1 }}>{label}</Txt><Icon name="right" size={18} color={c.muted} />
    </Pressable>
  )

  return (
    <Screen refreshing={false} onRefresh={() => accounts.reload()}>
      <Stack.Screen options={{ title: name }} />
      <Row gap={space.md}>
        <Avatar src={a.avatar_url} name={name} platform={a.platform} size={48} />
        <View style={{ flex: 1 }}>
          <Txt bold size={18} numberOfLines={1}>{name}</Txt>
          <Txt small muted numberOfLines={1}>
            {accountKind(a) ? t(accountKind(a)!) : PLATFORM_LABEL[a.platform]}{a.platform === 'facebook' && a.category ? ` · ${a.category}` : ''}{a.owner && a.mine === false ? ` · ${t('De {owner}', { owner: a.owner })} · ${t(ROLE_LABEL[a.role || 'viewer'])}` : ''}
          </Txt>
        </View>
      </Row>
      {profileUrl(a) ? (
        <Txt small bold color={c.primary} accessibilityRole="link" onPress={() => { Linking.openURL(profileUrl(a)!).catch(() => {}) }}>
          {t('Voir sur {platform}', { platform: PLATFORM_LABEL[a.platform] })} ↗
        </Txt>
      ) : null}
      {msg ? <Msg kind={msg.kind}>{msg.text}</Msg> : null}

      <Card>
        <Row style={{ justifyContent: 'space-between' }} wrap>
          <Txt bold color={tone}>{t(st.label)}</Txt>
          {stats?.updated_at && kpis.length ? <Txt small muted>{t('Chiffres du {date}', { date: fmtDateTime(stats.updated_at) })}</Txt> : null}
        </Row>
        {gone ? <Txt small>{t('Déconnecté le {date}. Ses publications à venir sont en attente : elles reprendront si vous le reconnectez. « Supprimer les données » l’efface de Chapote.', { date: a.disconnected_at ? fmtDateTime(a.disconnected_at) : '—' })}</Txt>
          : a.needs_reconnect ? <Txt small>{t('La connexion a expiré ou a été retirée : les publications sur ce compte sont en pause jusqu’à la reconnexion.')}</Txt>
          : upgrade ? <Txt small>{a.platform === 'youtube'
            ? t('Google peut maintenant donner à Chapote l’accès aux commentaires de cette chaîne. Reconnectez-la et acceptez la nouvelle permission : rien d’autre ne change.')
            : a.platform === 'instagram' ? t('Instagram peut maintenant donner à Chapote l’accès aux commentaires et aux messages de ce compte. Reconnectez-le et acceptez les nouvelles permissions : rien d’autre ne change.')
            : a.platform === 'facebook' ? t('Facebook demande de nouvelles permissions pour cette Page (publications, commentaires ou messages). Reconnectez-la et acceptez-les : rien d’autre ne change.')
            : t('Threads demande de nouvelles permissions pour ce profil (publications ou réponses). Reconnectez-le et acceptez-les : rien d’autre ne change.')}</Txt> : null}
        {/* Une seule ligne d'état : l'erreur du relevé (« Compte à reconnecter. ») redirait le titre. */}
        {a.stats?.error && !gone && !a.needs_reconnect && !upgrade ? <Txt small color={c.warn}>{a.stats.error}</Txt> : null}
        {gone || a.needs_reconnect || upgrade ? (canReconnect(a)
          ? <Button kind="primary" title={gone || a.needs_reconnect ? t('Reconnecter') : t('Activer')} loading={busy === 'reconnect'} onPress={reconnect} />
          : <Txt small muted>{a.owner ? t('Demandez à {owner} de le reconnecter.', { owner: a.owner }) : t('Demandez au propriétaire de le reconnecter.')}</Txt>) : null}
        {browserHint ? <Txt small muted>{t(BROWSER_HINT)}</Txt> : null}
        {a.role !== 'viewer' && a.mode !== 'routine' && !a.needs_reconnect && !gone ? (
          <Button small icon="refresh" title={a.stats_available ? t('Actualiser les chiffres') : t('Actualiser le nom et la photo')} loading={busy === 'sync'}
            style={{ alignSelf: 'flex-start' }}
            onPress={() => run('sync', () => syncAccount(org, a), a.stats_available ? t('Chiffres actualisés.') : t('Nom et photo du compte actualisés.'))} />
        ) : null}
        {a.platform === 'tiktok' && config && !config.tiktok_stats
          ? <Txt small muted>{t('Statistiques TikTok : elles s’afficheront après la validation de l’accès aux chiffres par TikTok, puis une reconnexion des comptes.')}</Txt> : null}
      </Card>

      {kpis.length && !gone ? (
        <Card>
          <Row gap={space.md} wrap>
            {kpis.map(k => (
              <Stat key={k.label} label={k.label} value={short(k.value)} sub={k.delta != null ? <Row gap={4}><Delta value={k.delta} /><Txt small muted>{t('en 7 jours')}</Txt></Row> : undefined} />
            ))}
          </Row>
        </Card>
      ) : null}

      {gone ? null : <Card style={{ paddingVertical: space.xs }}>
        {row('calendar', t('Planning de ce compte'), () => goTo('/'), true)}
        {row('chart', t('Statistiques de ce compte'), () => goTo('/stats'))}
        {FEATURES.comments && a.platform !== 'tiktok' ? row('comment', t('Commentaires de ce compte'), () => goTo('/comments')) : null}
        {row('bell', t('Notifications de ce compte'), () => router.push({ pathname: '/settings/notifications', params: { account: akey(a.platform, a.id) } }))}
      </Card>}

      {!gone && (a.platform === 'tiktok' || a.platform === 'youtube') ? (
        <Card>
          <Label>{t('Publication')}</Label>
          {a.platform === 'tiktok' ? (
            <Txt small>{t('Publication directe : {v}', { v: a.can_direct ? t('oui') : t('non') })} · {t('Brouillons : {v}', { v: a.can_draft ? t('oui') : t('non') })}</Txt>
          ) : (
            <Row style={{ justifyContent: 'space-between' }}>
              <View style={{ flex: 1 }}>
                <Txt small bold>{t('N’accepter que le domaine public')}</Txt>
                <Txt small muted>{t('Refuse les vidéos marquées « Œuvre protégée » ou « Droits inconnus », pour éviter les réclamations de droits d’auteur.')}</Txt>
              </View>
              <Switch value={!!a.public_domain_only} disabled={!manage || busy === 'pd'} trackColor={{ true: c.primary }}
                accessibilityLabel={t('N’accepter que le domaine public')}
                onValueChange={v => run('pd', () => setYoutubeAccount(org, a.id, { public_domain_only: v }),
                  v ? t('Cette chaîne n’accepte plus que des œuvres du domaine public.') : t('Réglage « domaine public seulement » retiré.'))} />
            </Row>
          )}
        </Card>
      ) : null}

      <Card>
        <Label>{t('Groupes')}</Label>
        {mine.length ? (
          <Row gap={6} wrap>
            {mine.map(g => (
              <Pressable key={g.id} onPress={() => router.push({ pathname: '/people', params: { group: String(g.id) } })} accessibilityRole="link"
                style={{ flexDirection: 'row', alignItems: 'center', gap: 6, paddingHorizontal: 12, minHeight: 36, borderRadius: 999, backgroundColor: c.surface2 }}>
                <GroupAvatar group={g} /><Txt small>{g.name}</Txt>
              </Pressable>
            ))}
          </Row>
        ) : <Txt small muted>{t('Dans aucun groupe.')}</Txt>}
        {/* Partager = ajouter quelqu'un à un groupe : un compte seul se partage en créant un groupe avec lui (titre et
            photo du compte proposés). Seulement pour mes comptes : un groupe ne contient que ceux de sa propriétaire. */}
        {a.mine !== false && !gone ? <Button small icon="plus" title={t('Nouveau groupe avec ce compte')} style={{ alignSelf: 'flex-start' }} onPress={() => setNewGroup(true)} /> : null}
        <Txt small bold color={c.primary} onPress={() => router.push('/people')}>{t('Organiser en groupes et partager : Partage')}</Txt>
      </Card>
      {newGroup ? <GroupEditor group={null} initialAccounts={[`${a.platform}:${a.id}`]} onClose={() => setNewGroup(false)}
        onSaved={async g => { setNewGroup(false); await reloadGroups(); router.push({ pathname: '/people', params: { group: String(g.id) } }) }} /> : null}

      {gone ? null : <WhoHasAccess platform={a.platform} id={a.id} org={a.org_id ?? null} />}

      {isSuperadmin(me) && a.mode === 'routine' ? <Txt small muted>{t('Équipe Chapote : compte géré par la routine Claude (sans connexion officielle).')}</Txt> : null}

      {manage && gone ? (
        <View style={{ gap: space.sm, marginTop: space.md, paddingTop: space.lg, borderTopWidth: StyleSheet.hairlineWidth, borderColor: c.border }}>
          <Button kind="danger" icon="trash" title={t('Supprimer les données…')} onPress={() => setErasing(true)} />
          <Txt small muted>{t('Publications, chiffres et réglages de ce compte dans Chapote. Votre Google Drive n’est pas touché, sauf si vous le demandez.')}</Txt>
        </View>
      ) : manage ? (
        <View style={{ gap: space.sm, marginTop: space.md, paddingTop: space.lg, borderTopWidth: StyleSheet.hairlineWidth, borderColor: c.border }}>
          <Button title={t('Changer de propriétaire…')} onPress={() => setOwner(true)} />
          <Button kind="danger" title={a.mode === 'routine' ? t('Retirer le compte') : t('Déconnecter le compte')} loading={busy === 'remove'} onPress={remove} />
        </View>
      ) : null}
      {gone && manage ? <EraseSheet a={a} visible={erasing} onClose={() => setErasing(false)}
        onDone={text => { setErasing(false); accounts.reload(); reloadGroups(); router.back(); setTimeout(() => showDialog(t('Données supprimées'), text), 300) }} /> : null}
      <ChangeOwnerSheet a={a} visible={owner} onClose={() => setOwner(false)} onDone={text => { setOwner(false); setMsg({ kind: 'ok', text }) }} />
    </Screen>
  )
}

/** « Qui a accès » à ce compte : son propriétaire et les membres de ses groupes (avec le nom du groupe), lus sur le
 *  serveur ; masqué si la liste n'est pas lisible. Gestion dans Partage. */
function WhoHasAccess({ platform, id, org }: { platform: Platform; id: number; org: number | null }) {
  const router = useRouter()
  const { c } = useTheme()
  const { groups } = useSession()
  const via = (p: AccountAccessPerson) => {
    if (p.owner) return t('Propriétaire')
    const names = p.scope.groups.map(gid => groups.find(g => g.id === gid)?.name).filter(Boolean) as string[]
    return names.length ? names.join(', ') : p.scope.groups.length ? t('Par un groupe') : null
  }
  const [list, setList] = useState<AccountAccessPerson[] | null>(null)
  useEffect(() => {
    let alive = true
    accountAccess(platform, id, org).then(l => { if (alive) setList(l) }).catch(() => { if (alive) setList(null) })
    return () => { alive = false }
  }, [platform, id, org])
  if (!list) return null
  return (
    <Card>
      <Label>{t('Qui a accès')}</Label>
      {list.map(p => (
        <Row key={p.email} gap={space.md}>
          <Avatar src={null} name={p.name || p.email} size={32} />
          <View style={{ flex: 1, minWidth: 0 }}>
            <Txt numberOfLines={1} bold>{p.you ? t('Vous') : p.name || p.email}</Txt>
            <Txt small muted numberOfLines={1}>{[t(ROLE_LABEL[p.role] || 'Lecture seule'), via(p), p.pending ? t('En attente') : null].filter(Boolean).join(' · ')}</Txt>
          </View>
        </Row>
      ))}
      <Txt small bold color={c.primary} onPress={() => router.push('/people')}>{t('Gérer dans Partage')}</Txt>
    </Card>
  )
}
