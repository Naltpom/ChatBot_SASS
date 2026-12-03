// En-tête des pages (même rangement que le site) : le titre de la page, avec sous lui la puce « Afficher : … »
// (Tous, un ou plusieurs groupes, un seul compte) seulement sur Planning, Stats, Commentaires et À valider ; à
// droite la cloche (Activité) et l'avatar, qui ouvre la feuille « Moi » (Mes réseaux, Partage, Brouillons,
// Réglages, Aide et avis ; Bibliothèque seulement si elle n'est pas dans la barre du bas). Plus d'« espaces » (docs/CM_ROUTINES.md §10).
import { useRouter } from 'expo-router'
import { useEffect, useState } from 'react'
import { Pressable, View } from 'react-native'
import { acceptInvitation, declineInvitation, PLATFORM_LABEL, type Invitation } from '../lib/api'
import { listTools, SECTION_PAGE } from '../features/accounts/logic'
import { FEATURES } from '../lib/features'
import { avatarBadge, BADGE_KEYS, type Waiting } from '../lib/nav-logic'
import { assistantAvailable } from '../lib/assistant'
import { useCounters } from '../lib/counters'
import { groupToken, useSession } from '../lib/session'
import { Avatar, Button, Card, Chip, Icon, IconButton, Label, Row, SearchField, Sheet, Txt, type IconName } from './kit'
import { space, useTheme } from './theme'
import { showDialog } from './dialog'
import { t } from '../lib/i18n'
import { GroupAvatar, GroupAvatarOf } from './GroupAvatar'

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
  return t('{n} groupes', { n: sel.length })
}

/** Titre de la page ; `scoped` : avec la puce « Afficher : … » dessous, qui ouvre le choix de ce qui est affiché. */
export function PageTitle({ title, scoped }: { title: string; scoped?: boolean }) {
  const { c } = useTheme()
  const { sel, groups } = useSession()
  const [open, setOpen] = useState(false)
  const label = useSelLabel()
  if (!scoped) return <Txt bold size={17} numberOfLines={1} accessibilityRole="header">{title}</Txt>
  const one = sel.length === 1 ? groups.find(g => groupToken(g) === sel[0]) : null
  return (
    <>
      <Pressable onPress={() => setOpen(true)} accessibilityRole="button" accessibilityLabel={t('{titre}. Afficher : {label}. Changer', { titre: title, label })}
        style={{ minHeight: 44, justifyContent: 'center', maxWidth: 260 }}>
        <Txt bold size={17} numberOfLines={1}>{title}</Txt>
        <Row gap={4}>
          {one ? <GroupAvatar group={one} size={14} /> : null}
          <Txt size={13} muted numberOfLines={1} style={{ flexShrink: 1 }}>{t('Afficher : {label}', { label })}</Txt>
          <Icon name="down" size={14} color={c.muted} />
        </Row>
      </Pressable>
      <ScopeSheet visible={open} onClose={() => setOpen(false)} />
    </>
  )
}

/** Feuille « Moi » : ce qui n'est pas dans la barre du bas (Bibliothèque y est quand l'assistant n'est pas
 *  proposé : elle n'est alors pas répétée ici). Mêmes libellés que le site. */
const ME: { to: string; label: string; icon: IconName; wait?: keyof Waiting; hint?: string }[] = [
  { to: '/accounts', label: 'Mes réseaux', icon: 'users', wait: 'reconnect' },
  { to: '/people', label: 'Partage', icon: 'share', wait: 'invitations' },
  ...(assistantAvailable ? [{ to: '/library', label: 'Bibliothèque', icon: 'folder' as IconName }] : []),
  { to: '/drafts', label: 'Brouillons', icon: 'clock', wait: 'drafts' },
  { to: '/settings', label: 'Réglages', icon: 'settings' },
  ...(FEATURES.whatsNew ? [{ to: '/whats-new', label: 'Quoi de neuf', icon: 'star' as IconName, wait: 'news' as const }] : []),
  { to: '/settings/help', label: 'Aide et avis', icon: 'info' },
]
const waitLabel = (k: keyof Waiting, n: number) => k === 'invitations' ? (n > 1 ? t('{n} invitations', { n }) : t('{n} invitation', { n }))
  : k === 'reconnect' ? (n > 1 ? t('{n} comptes à reconnecter', { n }) : t('{n} compte à reconnecter', { n }))
  : k === 'news' ? (n > 1 ? t('{n} nouveautés', { n }) : t('{n} nouveauté', { n }))
  : (n > 1 ? t('{n} brouillons', { n }) : t('{n} brouillon', { n }))

export function HeaderActions() {
  const router = useRouter()
  const { c } = useTheme()
  const { me, invitations, accounts } = useSession()
  const [open, setOpen] = useState(false)
  const go = (to: string) => { setOpen(false); router.push(to as never) }
  // Pastille de la cloche, vidéos à valider, nouveautés : un seul relevé pour toute l'app (lib/counters.tsx).
  const { unread, drafts, news } = useCounters()
  // Comptes à reconnecter : seulement les miens (reconnecter est le geste du propriétaire).
  const waiting: Waiting = { invitations: invitations.length, reconnect: accounts.filter(a => a.needs_reconnect && a.mine !== false).length, drafts, news }
  const badge = avatarBadge(waiting)
  const what = BADGE_KEYS.filter(k => waiting[k] > 0).map(k => waitLabel(k, waiting[k])).join(', ')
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
      <Pressable onPress={() => setOpen(true)} accessibilityRole="button" accessibilityLabel={what ? t('Moi ({what})', { what }) : t('Moi')}
        style={({ pressed, hovered }) => [{ width: 44, height: 44, alignItems: 'center', justifyContent: 'center', opacity: pressed ? 0.6 : 1 },
          hovered && { backgroundColor: c.surface2, borderRadius: 22 }]}>
        <Avatar src={me?.avatar_url} name={me?.name || me?.email} size={30} />
        {badge?.kind === 'count' ? (
          <View pointerEvents="none" style={{ position: 'absolute', top: 2, right: 0, minWidth: 18, height: 18, paddingHorizontal: 4, borderRadius: 9,
            backgroundColor: c.primary, alignItems: 'center', justifyContent: 'center', borderWidth: 2, borderColor: c.bg }}>
            <Txt size={10} bold color={c.onPrimary}>{badge.n > 99 ? '99+' : badge.n}</Txt>
          </View>
        ) : badge?.kind === 'dot' ? (
          <View pointerEvents="none" style={{ position: 'absolute', top: 6, right: 4, width: 12, height: 12, borderRadius: 6, backgroundColor: c.primary, borderWidth: 2, borderColor: c.bg }} />
        ) : null}
      </Pressable>
      <Sheet visible={open} title={t('Moi')} onClose={() => setOpen(false)}>
        <View style={{ gap: 2 }}>
          {ME.map(it => {
            const n = it.wait ? waiting[it.wait] : 0
            const sub = it.wait && n > 0 ? waitLabel(it.wait, n) : it.hint ? t(it.hint) : null
            return (
              <Pressable key={it.to} onPress={() => go(it.to)} accessibilityRole="button" accessibilityLabel={sub ? `${t(it.label)}. ${sub}` : t(it.label)}
                style={({ pressed, hovered }) => [{ flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 56, paddingHorizontal: 4, borderRadius: 12, opacity: pressed ? 0.6 : 1 },
                  hovered && { backgroundColor: c.surface2 }]}>
                <View style={{ width: 36, height: 36, borderRadius: 10, backgroundColor: c.surface2, alignItems: 'center', justifyContent: 'center' }}>
                  <Icon name={it.icon} size={18} color={c.text} />
                </View>
                <View style={{ flex: 1, minWidth: 0 }}>
                  <Txt bold>{t(it.label)}</Txt>
                  {sub ? <Txt small muted numberOfLines={1}>{sub}</Txt> : null}
                </View>
                {n > 0 ? <View style={{ width: 9, height: 9, borderRadius: 5, backgroundColor: c.primary }} /> : null}
                <Icon name="right" size={16} color={c.faint} />
              </Pressable>
            )
          })}
        </View>
      </Sheet>
    </Row>
  )
}

/** Invitation reçue, acceptée ou refusée sur place : utilisée par l'inscription (welcome). Ailleurs, les invitations
 *  se traitent dans Partage ; la feuille « Afficher » n'y renvoie que par un lien. */
export function InvitationCard({ inv }: { inv: Invitation }) {
  const { refresh, reloadGroups } = useSession()
  const n = Array.isArray(inv.accounts) ? inv.accounts.length : inv.accounts
  const done = async () => { await refresh(); await reloadGroups() }
  return (
    <Card>
      <Row gap={8}><GroupAvatarOf id={inv.group_id} name={inv.group_name} color={inv.group_color} avatar_url={inv.group_avatar_url} size={28} known /><Txt bold style={{ flex: 1 }}>{inv.group_name}</Txt></Row>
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
  const router = useRouter()
  const { sel, setSel, groups, accounts, invitations } = useSession()
  const [q, setQ] = useState('')
  const needle = q.trim().toLowerCase()
  const matching = accounts.filter(a => !needle || `${a.name || ''} ${a.username || ''} ${a.handle || ''} ${a.owner || ''} ${a.platform}`.toLowerCase().includes(needle))
  // Même règle que Comptes : recherche dès 15 comptes ; au-delà de 50, rendu par tranches de 50 (« Afficher plus »).
  const tools = listTools(accounts.length)
  const [limit, setLimit] = useState(SECTION_PAGE)
  useEffect(() => { setLimit(SECTION_PAGE) }, [needle, visible])
  const shown = matching.slice(0, limit)
  const isAll = !sel.length || sel[0] === 'all'
  const groupSel = sel.filter(t => t.includes('group:'))
  const toggleGroup = (t: string) => {
    const next = groupSel.includes(t) ? groupSel.filter(x => x !== t) : [...groupSel, t]
    setSel(next.length ? next : ['all'])
  }
  return (
    <Sheet visible={visible} title={t('Afficher')} onClose={onClose}>
      {invitations.length ? (
        <Card onPress={() => { onClose(); router.push('/people') }} accessibilityLabel={t('Voir les invitations dans Partage')}>
          <Row gap={8}>
            <View style={{ width: 9, height: 9, borderRadius: 5, backgroundColor: c.primary }} />
            <Txt bold style={{ flex: 1 }}>{invitations.length > 1 ? t('{n} invitations', { n: invitations.length }) : t('{n} invitation', { n: invitations.length })}</Txt>
            <Txt small color={c.primary}>{t('Voir dans Partage')}</Txt>
            <Icon name="right" size={16} color={c.faint} />
          </Row>
        </Card>
      ) : null}
      <Chip label={t('Tous mes comptes et groupes')} selected={isAll} onPress={() => { setSel(['all']); onClose() }} />
      {groups.length ? (
        <View style={{ gap: space.sm }}>
          <Label>{t('Groupes (plusieurs possibles)')}</Label>
          <Row wrap>
            {groups.map(g => {
              const t = groupToken(g)
              return <Chip key={t} label={g.name} selected={groupSel.includes(t)} left={<GroupAvatar group={g} />} onPress={() => toggleGroup(t)} />
            })}
          </Row>
        </View>
      ) : null}
      <View style={{ gap: space.sm }}>
        <Label>{t('Un seul compte')}</Label>
        {tools.search ? <SearchField value={q} onChangeText={setQ} placeholder={t('Chercher un compte')} /> : null}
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
        {matching.length > limit ? (
          <Button small kind="ghost" style={{ alignSelf: 'flex-start' }} title={t('Afficher {n} de plus', { n: Math.min(SECTION_PAGE, matching.length - limit) })}
            onPress={() => setLimit(l => l + SECTION_PAGE)} />
        ) : null}
      </View>
      {!isAll && groupSel.length ? <Button kind="primary" title={t('Valider')} onPress={onClose} /> : null}
    </Sheet>
  )
}
