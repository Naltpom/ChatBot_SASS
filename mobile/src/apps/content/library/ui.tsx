// Petites briques tactiles des écrans Bibliothèque, Brouillons, Comptes et Personnes :
// liste de choix dépliable (à la place des <select> du site), cases, interrupteurs, tri, miniature protégée.
import { Image } from 'expo-image'
import { Pressable, StyleSheet, View } from 'react-native'
import type { Order } from '../../../lib/api'
import { API_URL } from '../../../lib/http'
import { t } from '../../../lib/i18n'
import { Select } from '../../../ui/choices'
import { Icon, Row, Txt } from '../../../ui/kit'
import { radius, space, useTheme } from '../../../ui/theme'
import { mediaUrl } from './logic'

/** Tri : critère (liste dépliable) et sens. */
export function SortBar<S extends string>({ sort, order, options, onSort, onOrder }:
  { sort: S; order: Order; options: [S, string][]; onSort: (s: S) => void; onOrder: (o: Order) => void }) {
  return (
    <Row gap={space.sm} style={{ alignItems: 'flex-end' }}>
      <View style={{ flex: 1 }}><Select label="" value={sort} options={options} onChange={onSort} /></View>
      <OrderButton order={order} onPress={() => onOrder(order === 'asc' ? 'desc' : 'asc')} />
    </Row>
  )
}

function OrderButton({ order, onPress }: { order: Order; onPress: () => void }) {
  const { c } = useTheme()
  const label = order === 'asc' ? t('Ordre croissant') : t('Ordre décroissant')
  return (
    <Pressable onPress={onPress} accessibilityRole="button" accessibilityLabel={t('{label}. Inverser', { label })}
      style={({ pressed }) => ({ width: 48, height: 48, borderRadius: radius.md, borderWidth: StyleSheet.hairlineWidth * 2, borderColor: c.borderStrong,
        backgroundColor: c.surface, alignItems: 'center', justifyContent: 'center', opacity: pressed ? 0.7 : 1 })}>
      <View style={{ transform: [{ rotate: order === 'asc' ? '180deg' : '0deg' }] }}><Icon name="down" size={20} /></View>
    </Pressable>
  )
}

/** Miniature servie par l'API (avec le cookie de session). */
export function AuthImage({ path, headers, style, accessibilityLabel }:
  { path: string | null | undefined; headers: Record<string, string> | null; style: object; accessibilityLabel?: string }) {
  const { c } = useTheme()
  const uri = mediaUrl(API_URL, path)
  if (!uri || !headers) return <View style={[{ backgroundColor: c.surface2 }, style]} />
  return <Image source={{ uri, headers }} recyclingKey={uri} style={[{ backgroundColor: c.surface2 }, style]} contentFit="cover" transition={150}
    accessibilityLabel={accessibilityLabel} accessible={!!accessibilityLabel} />
}

/** Pastille sur une miniature. */
export function Badge({ label, accent }: { label: string; accent?: boolean }) {
  const { c } = useTheme()
  return (
    <View style={{ position: 'absolute', left: 8, top: 8, borderRadius: 999, paddingHorizontal: 9, paddingVertical: 2,
      backgroundColor: accent ? c.accent : 'rgba(0,0,0,0.55)' }}>
      <Txt size={12} bold color={accent ? c.onPrimary : '#fff'}>{label}</Txt>
    </View>
  )
}

