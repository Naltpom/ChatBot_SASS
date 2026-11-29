// En-tête des onglets : ce qui est affiché (Tous, un ou plusieurs groupes, un seul compte), invitations reçues,
// accès aux comptes et réglages. Plus d'« espaces » (docs/CM_ROUTINES.md §10).
import { useRouter } from 'expo-router'
import { useEffect, useState } from 'react'
import { AppState, Pressable, View } from 'react-native'
import { acceptInvitation, declineInvitation, getNotifications, PLATFORM_LABEL, type Invitation } from '../lib/api'
import { onNotification } from '../lib/push'
import { onNotificationsRead } from '../lib/notifBus'
import { groupToken, useSession } from '../lib/session'
import { Avatar, Button, Card, Chip, GroupDot, Icon, IconButton, Label, Row, SearchField, Sheet, Txt, type IconName } from './kit'
import { space, useTheme } from './theme'
import { showDialog } from './dialog'
import { t } from '../lib/i18n'

/** Texte de la sélection : « Tous », nom du groupe, « 3 groupes », nom du compte. */
function useSelLabel(): string {
  const { sel, groups, accounts } = useSession()
  if (!sel.length || sel[0] === 'all') return t('Tous')
  if (sel.length === 1 && sel[0].startsWith('acc:')) {
    const a = accounts.find(x => `acc:${x.platform}:${x.id}` === sel[0])
    return a ? a.name || a.username || PLATFORM_LABEL[a.platform] : t('Un compte')
  }
  const gs = groups.filter(g => sel.includes(groupToken(g)))
  if (gs.length === 1) return gs[0].name
  if (sel[0] === 'perso') return t('Mes comptes')
  return t('{n} groupes', { n: sel.length })
}

export function ScopeTitle() {
  const { c } = useTheme()
  const { invitations, sel, groups } = useSession()
  const [open, setOpen] = useState(false)
  const label = useSelLabel()
  const one = sel.length === 1 ? groups.find(g => groupToken(g) === sel[0]) : null
  return (
    <>
      <Pressable onPress={() => setOpen(true)} accessibilityRole="button" accessibilityLabel={t('Affiché : {label}. Changer', { label })}
        style={{ minHeight: 44, justifyContent: 'center', maxWidth: 260 }}>
        <Row gap={6}>
          {one ? <GroupDot color={one.color} /> : null}
          <Txt bold size={17} numberOfLines={1}>{label}</Txt>
          <Icon name="down" size={16} color={c.muted} />
          {invitations.length ? <View style={{ minWidth: 18, height: 18, borderRadius: 9, backgroundColor: c.danger, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 4 }}>
            <Txt size={11} bold color="#fff">{invitations.length}</Txt></View> : null}
        </Row>
      </Pressable>
      <ScopeSheet visible={open} onClose={() => setOpen(false)} />
    </>
  )
}

/** Menu de la roue crantée : trois blocs, du plus utilisé au moins utilisé (même rangement que le site). */
const MENU: { title: string; items: { to: string; label: string; hint: string; icon: IconName }[] }[] = [
  { title: 'Contenu', items: [
    { to: '/library', label: 'Bibliothèque', hint: 'Vidéos, couvertures', icon: 'folder' },
    { to: '/drafts', label: 'À valider', hint: 'Brouillons proposés par l’équipe', icon: 'check' },
    { to: '/storage', label: 'Stockage Google Drive', hint: 'Où sont gardées les vidéos', icon: 'layers' },
  ] },
  { title: 'Comptes', items: [
    { to: '/accounts', label: 'Comptes connectés', hint: 'TikTok, Instagram, YouTube, groupes', icon: 'users' },
    { to: '/people', label: 'Personnes et partage', hint: 'Équipe, invitations, accès', icon: 'share' },
  ] },
  { title: 'Préférences', items: [
    { to: '/settings', label: 'Réglages', hint: 'Notifications, apparence, langue, sécurité', icon: 'settings' },
  ] },
]

export function HeaderActions() {
  const router = useRouter()
  const { c } = useTheme()
  const { invitations } = useSession()
  const [open, setOpen] = useState(false)
  const go = (to: string) => { setOpen(false); router.push(to as never) }
  // Pastille de la cloche : notifications non lues (relu toutes les 60 s, au retour dans l'app, à chaque notification).
  const [unread, setUnread] = useState(0)
  useEffect(() => {
    let alive = true
    const load = () => { if (AppState.currentState === 'active') getNotifications().then(r => { if (alive) setUnread(r.unread) }).catch(() => {}) }
    load()
    const timer = setInterval(load, 60000)
    const app = AppState.addEventListener('change', s => { if (s === 'active') load() })
    const notif = onNotification(load)
    const seen = onNotificationsRead(load)
    return () => { alive = false; clearInterval(timer); app.remove(); notif.remove(); seen() }
  }, [])
  return (
    <Row gap={0} style={{ marginRight: 4 }}>
      <View>
        <IconButton icon="bell" label={unread ? t('Activité ({n} non lues)', { n: unread }) : t('Activité')} onPress={() => router.push('/activity')} />
        {unread ? (
          <View pointerEvents="none" style={{ position: 'absolute', top: 6, right: 4, minWidth: 18, height: 18, paddingHorizontal: 4, borderRadius: 9,
            backgroundColor: c.primary, alignItems: 'center', justifyContent: 'center' }}>
            <Txt size={11} bold color={c.onPrimary}>{unread > 99 ? '99+' : unread}</Txt>
          </View>
        ) : null}
      </View>
      <View>
        <IconButton icon="settings" label={invitations.length ? t('Menu ({n} à voir)', { n: invitations.length }) : t('Menu')} onPress={() => setOpen(true)} />
        {invitations.length ? <View pointerEvents="none" style={{ position: 'absolute', top: 8, right: 8, width: 9, height: 9, borderRadius: 5, backgroundColor: c.primary }} /> : null}
      </View>
      <Sheet visible={open} title={t('Menu')} onClose={() => setOpen(false)}>
        <View style={{ gap: space.md }}>
          {MENU.map(g => (
            <View key={g.title} style={{ gap: 2 }}>
              <Txt size={11} bold muted style={{ letterSpacing: 0.6, textTransform: 'uppercase', marginLeft: 4 }} accessibilityRole="header">{t(g.title)}</Txt>
              {g.items.map(it => (
                <Pressable key={it.to} onPress={() => go(it.to)} accessibilityRole="button" accessibilityLabel={`${t(it.label)}. ${t(it.hint)}`}
                  style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 56, paddingHorizontal: 4, borderRadius: 12, opacity: pressed ? 0.6 : 1 })}>
                  <View style={{ width: 36, height: 36, borderRadius: 10, backgroundColor: c.surface2, alignItems: 'center', justifyContent: 'center' }}>
                    <Icon name={it.icon} size={18} color={c.text} />
                  </View>
                  <View style={{ flex: 1, minWidth: 0 }}>
                    <Txt bold>{t(it.label)}</Txt>
                    <Txt small muted numberOfLines={1}>{t(it.hint)}</Txt>
                  </View>
                  {it.to === '/people' && invitations.length ? <Txt small bold color={c.primary}>{invitations.length}</Txt> : null}
                  <Icon name="right" size={16} color={c.faint} />
                </Pressable>
              ))}
            </View>
          ))}
        </View>
      </Sheet>
    </Row>
  )
}

export function InvitationCard({ inv }: { inv: Invitation }) {
  const { refresh, reloadGroups } = useSession()
  const n = Array.isArray(inv.accounts) ? inv.accounts.length : inv.accounts
  const done = async () => { await refresh(); await reloadGroups() }
  return (
    <Card>
      <Row gap={8}><GroupDot color={inv.group_color} /><Txt bold style={{ flex: 1 }}>{inv.group_name}</Txt></Row>
      <Txt small muted>{t('{who} vous invite : {role}', { who: inv.invited_by || inv.owner || t('Quelqu’un'), role: inv.role_label ? t(inv.role_label) : '' })}{n ? ` · ${n > 1 ? t('{n} comptes', { n }) : t('{n} compte', { n })}` : ''}{inv.owner ? ` · ${t('chez {owner}', { owner: inv.owner })}` : ''}</Txt>
      <Row>
        <Button flex small kind="primary" title={t('Accepter')} onPress={async () => { try { await acceptInvitation(inv.id); await done() } catch (e: any) { showDialog(t('Erreur'), e?.message || '') } }} />
        <Button flex small kind="danger" title={t('Refuser')} onPress={async () => { try { await declineInvitation(inv.id); await done() } catch (e: any) { showDialog(t('Erreur'), e?.message || '') } }} />
      </Row>
    </Card>
  )
}

export function ScopeSheet({ visible, onClose }: { visible: boolean; onClose: () => void }) {
  const { c } = useTheme()
  const { sel, setSel, groups, accounts, invitations } = useSession()
  const [q, setQ] = useState('')
  const needle = q.trim().toLowerCase()
  const shown = accounts.filter(a => !needle || `${a.name || ''} ${a.username || ''} ${a.handle || ''} ${a.owner || ''} ${a.platform}`.toLowerCase().includes(needle))
  const isAll = !sel.length || sel[0] === 'all'
  const groupSel = sel.filter(t => t.includes('group:'))
  const toggleGroup = (t: string) => {
    const next = groupSel.includes(t) ? groupSel.filter(x => x !== t) : [...groupSel, t]
    setSel(next.length ? next : ['all'])
  }
  return (
    <Sheet visible={visible} title={t('Afficher')} onClose={onClose}>
      {invitations.length ? (
        <View style={{ gap: space.sm }}>
          <Label>{t('Invitations')}</Label>
          {invitations.map(inv => <InvitationCard key={inv.id} inv={inv} />)}
        </View>
      ) : null}
      <Chip label={t('Tous mes comptes et groupes')} selected={isAll} onPress={() => { setSel(['all']); onClose() }} />
      {groups.length ? (
        <View style={{ gap: space.sm }}>
          <Label>{t('Groupes (plusieurs possibles)')}</Label>
          <Row wrap>
            {groups.map(g => {
              const t = groupToken(g)
              return <Chip key={t} label={g.name} selected={groupSel.includes(t)} left={<GroupDot color={g.color} />} onPress={() => toggleGroup(t)} />
            })}
          </Row>
        </View>
      ) : null}
      <View style={{ gap: space.sm }}>
        <Label>{t('Un seul compte')}</Label>
        {accounts.length > 6 ? <SearchField value={q} onChangeText={setQ} placeholder={t('Chercher un compte')} /> : null}
        {shown.map(a => {
          const key = `acc:${a.platform}:${a.id}`
          const on = sel.length === 1 && sel[0] === key
          return (
            <Pressable key={key} onPress={() => { setSel(on ? ['all'] : [key]); onClose() }} accessibilityRole="button" accessibilityState={{ selected: on }}
              style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: 12, minHeight: 52, paddingVertical: 6, opacity: pressed ? 0.6 : 1 })}>
              <Avatar src={a.avatar_url} name={a.name} platform={a.platform} size={36} />
              <View style={{ flex: 1 }}>
                <Txt numberOfLines={1} bold={on}>{a.name || a.username || PLATFORM_LABEL[a.platform]}</Txt>
                <Txt small muted numberOfLines={1}>{PLATFORM_LABEL[a.platform]}{a.mine === false && a.owner ? ` · ${t('chez {owner}', { owner: a.owner })}` : ''}{a.role === 'viewer' ? ` · ${t('lecture seule')}` : ''}</Txt>
              </View>
              {on ? <Icon name="check" color={c.primary} /> : null}
            </Pressable>
          )
        })}
      </View>
      {!isAll && groupSel.length ? <Button kind="primary" title={t('Valider')} onPress={onClose} /> : null}
    </Sheet>
  )
}
