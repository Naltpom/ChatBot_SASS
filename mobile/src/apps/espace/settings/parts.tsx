// Pièces communes aux écrans des Réglages (app/settings/*) : ligne cliquable avec chevron et état en une ligne,
// bulle « Enregistré ». Hors de app/ : expo-router ferait sinon de ce fichier un écran.
import { useEffect, useState, type ReactNode } from 'react'
import { Pressable, View } from 'react-native'
import { Icon, Txt, type IconName } from '../../../ui/kit'
import { space, useTheme } from '../../../ui/theme'
import { t } from '../../../lib/i18n'

export function NavRow({ icon, label, value, dot, onPress }: { icon: IconName; label: string; value?: string | null; dot?: boolean; onPress: () => void }) {
  const { c } = useTheme()
  return (
    <Pressable onPress={onPress} accessibilityRole="button" accessibilityLabel={value ? t('{libelle}, {valeur}', { libelle: label, valeur: value }) : label}
      style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 52, opacity: pressed ? 0.6 : 1 })}>
      <Icon name={icon} size={20} color={c.muted} />
      <View style={{ flex: 1, minWidth: 0 }}>
        <Txt>{label}</Txt>
        {value ? <Txt size={12} muted numberOfLines={1}>{value}</Txt> : null}
      </View>
      {dot ? <View style={{ width: 9, height: 9, borderRadius: 5, backgroundColor: c.primary }} /> : null}
      <Icon name="right" size={16} color={c.muted} />
    </Pressable>
  )
}

/** `ok()` après un enregistrement : la bulle « Enregistré » s'affiche deux secondes (à placer après l'écran). */
export function useSaved(): [() => void, ReactNode] {
  const { c } = useTheme()
  const [saved, setSaved] = useState(0)
  useEffect(() => { if (!saved) return; const tm = setTimeout(() => setSaved(0), 1800); return () => clearTimeout(tm) }, [saved])
  const toast = saved ? (
    <View pointerEvents="none" style={{ position: 'absolute', bottom: 32, left: 0, right: 0, alignItems: 'center' }}>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: 6, backgroundColor: c.ink, borderRadius: 20, paddingHorizontal: 16, paddingVertical: 10 }}>
        <Icon name="check" size={16} color={c.onInk} /><Txt small bold color={c.onInk}>{t('Enregistré')}</Txt>
      </View>
    </View>
  ) : null
  return [() => setSaved(Date.now()), toast]
}
