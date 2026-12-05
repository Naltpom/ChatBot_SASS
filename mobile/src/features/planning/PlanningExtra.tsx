// Carte générique d'une publication hors réseaux dans le planning (GET /calendar → extras), comme
// cm/src/components/PlanningExtra.tsx. Titre, sous-titre, heure, état, icône et page à ouvrir viennent du serveur :
// une source nouvelle s'y affiche sans rien changer ici.
import * as Haptics from 'expo-haptics'
import { useRouter } from 'expo-router'
import * as WebBrowser from 'expo-web-browser'
import { Pressable, StyleSheet, View } from 'react-native'
import type { CalendarExtra } from '../../lib/api'
import { fmtTime } from '../../lib/format'
import { API_URL } from '../../lib/http'
import { t } from '../../lib/i18n'
import { appPathFor } from '../../lib/web-route'
import { Icon, Txt, type IconName } from '../../ui/kit'
import { PATHS } from '../../ui/icons'
import { radius, space, useTheme } from '../../ui/theme'
import { extraStateLabel } from './calendar'

const iconOf = (name: string): IconName => (Object.hasOwn(PATHS, name) ? (name as IconName) : 'calendar')

export function PlanningExtra({ x }: { x: CalendarExtra }) {
  const { c } = useTheme()
  const router = useRouter()
  const state = extraStateLabel(x.state)
  const meta = `${x.at ? `${fmtTime(x.at)} · ` : ''}${t(x.kind_label)}${x.subtitle ? ` · ${x.subtitle}` : ''}${state ? ` · ${t(state)}` : ''}`
  const detail = x.state === 'failed' && x.detail ? x.detail : null
  const tint = x.state === 'failed' ? c.danger : x.state === 'done' ? c.ok : c.text
  const open = () => {
    Haptics.selectionAsync().catch(() => {})
    const path = appPathFor(x.href)
    if (path) router.push(path as never)
    else WebBrowser.openBrowserAsync(`${API_URL}${x.href}`).catch(() => {})
  }
  return (
    <Pressable onPress={open} accessibilityRole="button" accessibilityLabel={`${x.title}, ${meta}${detail ? `, ${detail}` : ''}`} accessibilityHint={t('Ouvre le détail')}
      style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 64, paddingVertical: space.md,
        paddingHorizontal: space.md, backgroundColor: pressed ? c.surface2 : c.surface, borderRadius: radius.md,
        borderWidth: StyleSheet.hairlineWidth * 2, borderColor: c.border })}>
      <View style={{ width: 36, height: 36, borderRadius: radius.sm, alignItems: 'center', justifyContent: 'center', backgroundColor: c.surface3 }}>
        <Icon name={iconOf(x.icon)} size={18} color={tint} />
      </View>
      <View style={{ flex: 1, minWidth: 0, gap: 4 }}>
        <Txt bold numberOfLines={1}>{x.title}</Txt>
        <Txt size={12} muted numberOfLines={2}>{meta}</Txt>
        {detail ? <Txt size={12} color={c.danger} numberOfLines={3}>{detail}</Txt> : null}
      </View>
      <Icon name="right" size={16} color={c.faint} />
    </Pressable>
  )
}
