// Cadre de l'app sur le web (v2.cm.chapote.fr). À partir de 1 024 px (ordinateur, tablette en paysage dans le
// navigateur) : barre latérale à gauche, comme le site (cm/src/components/Layout.tsx), et la pile d'écrans à droite ;
// la barre d'onglets du bas est alors masquée ((tabs)/_layout.tsx). En dessous : exactement l'app du téléphone.
// Pas d'écran recopié pour l'ordinateur : chaque écran s'élargit par la brique commune (ui/layout.ts).
//
// Android et iOS gardent leurs onglets, tablette comprise (AppFrame.tsx) : une barre latérale native demanderait de
// gérer les marges de l'encoche en paysage, les feuilles modales d'iPad et le retour Android sans barre d'onglets,
// et se testerait sur appareil ; « le natif prime », donc pas de changement côté natif.
import { usePathname, useRouter, useSegments } from 'expo-router'
import type { ReactNode } from 'react'
import { Pressable, ScrollView, StyleSheet, View } from 'react-native'
import { FEATURES } from '../lib/features'
import { assistantAvailable } from '../lib/assistant'
import { useCounters } from '../lib/counters'
import { t } from '../lib/i18n'
import { activeSide, showsSidebar, sideItems, sideMove, type SideItem, type SideKey } from '../lib/layout-logic'
import { useRole, useSession } from '../lib/session'
import { useUnread } from '../lib/unread'
import { Button, Icon, Txt, type IconName } from '../ui/kit'
import { SIDEBAR_W, useWide } from '../ui/layout'
import { Logo } from '../ui/Logo'
import { space, useTheme } from '../ui/theme'

const ICON: Record<SideKey, IconName> = {
  planning: 'calendar', stats: 'chart', comments: 'comment', assistant: 'star', drafts: 'clock', accounts: 'users',
  people: 'share', library: 'folder', settings: 'settings', 'whats-new': 'star', help: 'info',
}
const ITEMS = sideItems({ comments: FEATURES.comments, assistant: assistantAvailable, whatsNew: FEATURES.whatsNew })
const ALL = [...ITEMS.main, ...ITEMS.manage, ...ITEMS.foot]
// Écrans posés au-dessus des onglets qui sont des entrées de la barre latérale : pas de flèche de retour (comme le site).
const ROOTS = new Set(['drafts', 'accounts', 'people', 'settings/index', 'settings/help', 'whats-new'])

export function AppFrame({ children }: { children: ReactNode }) {
  const wide = useWide()
  const { me } = useSession()
  const segments = useSegments() as readonly string[]
  const on = wide && showsSidebar(segments, !!me)
  // Toujours la même forme d'arbre (la pile n'est pas remontée quand la fenêtre passe le seuil).
  return (
    <View style={{ flex: 1, flexDirection: 'row' }}>
      {on ? <SideNav onTabs={segments[0] === '(tabs)'} /> : null}
      <View style={{ flex: 1, minWidth: 0 }}>{children}</View>
    </View>
  )
}

/** Options d'en-tête d'un écran de la pile en mise en page large : sans flèche de retour pour les entrées de la
 *  barre latérale (on y arrive par la barre, pas en descendant d'un écran). */
export function useWideScreenOptions(): (routeName: string) => object | null {
  const wide = useWide()
  return name => (wide && ROOTS.has(name) ? { headerBackVisible: false, headerLeft: () => null } : null)
}

function SideNav({ onTabs }: { onTabs: boolean }) {
  const { c } = useTheme()
  const router = useRouter()
  const pathname = usePathname()
  const { canEdit } = useRole()
  const { invitations, accounts } = useSession()
  const { drafts, news } = useCounters()
  const unread = useUnread()
  const reconnect = accounts.filter(a => a.needs_reconnect && a.mine !== false).length
  const active = activeSide(pathname, ALL)
  const go = (it: SideItem) => {
    if (active === it.key && pathname === it.href) return
    const m = sideMove(it, onTabs)
    if (m.dismiss && router.canDismiss()) router.dismissAll()
    if (m.how === 'navigate') router.navigate(it.href as never)
    else router.push(it.href as never)
  }
  const count: Partial<Record<SideKey, { n: number; label: string }>> = {
    comments: { n: unread, label: unread > 1 ? t('{n} commentaires ou messages non lus', { n: unread }) : t('{n} commentaire ou message non lu', { n: unread }) },
    drafts: { n: drafts, label: drafts > 1 ? t('{n} brouillons', { n: drafts }) : t('{n} brouillon', { n: drafts }) },
    people: { n: invitations.length, label: invitations.length > 1 ? t('{n} invitations', { n: invitations.length }) : t('{n} invitation', { n: invitations.length }) },
  }
  const dot: Partial<Record<SideKey, string | null>> = {
    accounts: reconnect ? (reconnect > 1 ? t('{n} comptes à reconnecter', { n: reconnect }) : t('{n} compte à reconnecter', { n: reconnect })) : null,
    'whats-new': news ? (news > 1 ? t('{n} nouveautés', { n: news }) : t('{n} nouveauté', { n: news })) : null,
  }
  const entry = (it: SideItem) => {
    const on = active === it.key
    const n = count[it.key]?.n ?? 0
    const d = dot[it.key] ?? null
    const extra = n > 0 ? count[it.key]!.label : d
    return (
      <Pressable key={it.key} onPress={() => go(it)} accessibilityRole="link" accessibilityState={{ selected: on }}
        accessibilityLabel={extra ? `${t(it.label)}, ${extra}` : t(it.label)}
        style={({ pressed, hovered }) => ({ flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 42, paddingHorizontal: 12,
          borderRadius: 12, backgroundColor: on || hovered ? c.surface2 : 'transparent', opacity: pressed ? 0.7 : 1 })}>
        {({ hovered }) => (
          <>
            <Icon name={ICON[it.key]} size={20} color={on ? c.primary : hovered ? c.text : c.muted} />
            <Txt bold={on} color={on || hovered ? c.text : c.muted} numberOfLines={1} style={{ flex: 1 }}>{t(it.label)}</Txt>
            {n > 0 ? (
              <View style={{ minWidth: 20, height: 20, paddingHorizontal: 6, borderRadius: 10, backgroundColor: c.primary, alignItems: 'center', justifyContent: 'center' }}>
                <Txt size={11} bold color={c.onPrimary}>{n > 99 ? '99+' : n}</Txt>
              </View>
            ) : d ? <View style={{ width: 9, height: 9, borderRadius: 5, backgroundColor: it.key === 'accounts' ? c.danger : c.primary }} /> : null}
          </>
        )}
      </Pressable>
    )
  }
  const label = (text: string) => (
    <Txt size={11} bold color={c.faint} style={{ textTransform: 'uppercase', letterSpacing: 0.7, paddingHorizontal: 12, paddingTop: 18, paddingBottom: 6 }}>{text}</Txt>
  )
  return (
    <View accessibilityRole="navigation" accessibilityLabel={t('Navigation')}
      style={{ width: SIDEBAR_W, backgroundColor: c.surface, borderRightWidth: StyleSheet.hairlineWidth * 2, borderRightColor: c.border }}>
      <ScrollView contentContainerStyle={{ flexGrow: 1, paddingHorizontal: 14, paddingVertical: 20, gap: 2 }}>
        <Pressable onPress={() => go(ITEMS.main[0])} accessibilityRole="link" accessibilityLabel={t('Planning')}
          style={({ hovered }) => ({ flexDirection: 'row', alignItems: 'center', gap: 10, paddingHorizontal: 10, paddingTop: 4, paddingBottom: 14, opacity: hovered ? 0.85 : 1 })}>
          <Logo size={32} bg={c.logo} />
          <Txt bold size={18}>Chapote CM</Txt>
        </Pressable>
        {canEdit ? (
          <Button kind="primary" icon="plus" title={t('Nouvelle publication')} onPress={() => router.push('/new')} style={{ marginTop: 8, marginBottom: 10 }} />
        ) : null}
        {ITEMS.main.map(entry)}
        {label(t('Gérer'))}
        {ITEMS.manage.map(entry)}
        <View style={{ flexGrow: 1, minHeight: space.lg }} />
        <View style={{ borderTopWidth: StyleSheet.hairlineWidth * 2, borderTopColor: c.border, paddingTop: space.md, gap: 2 }}>
          {ITEMS.foot.map(entry)}
        </View>
      </ScrollView>
    </View>
  )
}

