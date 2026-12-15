// Image d'une émission, ou un micro sur fond neutre tant qu'elle manque.
import { Image } from 'expo-image'
import { View } from 'react-native'
import { Icon } from '../../../../ui/kit'
import { radius, useTheme } from '../../../../ui/theme'

export function ShowCover({ url, size = 64 }: { url: string | null; size?: number }) {
  const { c } = useTheme()
  const box = { width: size, height: size, borderRadius: radius.sm, backgroundColor: c.surface2 }
  if (url) return <Image source={{ uri: url }} style={box} contentFit="cover" accessibilityIgnoresInvertColors />
  return (
    <View style={[box, { alignItems: 'center', justifyContent: 'center' }]}>
      <Icon name="mic" size={Math.round(size / 3)} color={c.muted} />
    </View>
  )
}
