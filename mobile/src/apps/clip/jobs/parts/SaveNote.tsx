// Retour d'enregistrement d'un réglage, affiché juste sous le contrôle concerné.
import { View } from 'react-native'
import { Icon, Txt } from '../../../../ui/kit'
import { useTheme } from '../../../../ui/theme'

export type Notice = { kind: 'ok' | 'err'; text: string }

export function SaveNote({ note }: { note: Notice | null | undefined }) {
  const { c } = useTheme()
  if (!note) return null
  const color = note.kind === 'ok' ? c.ok : c.danger
  return (
    <View accessibilityRole={note.kind === 'err' ? 'alert' : 'text'} accessibilityLiveRegion="polite"
      style={{ flexDirection: 'row', alignItems: 'center', gap: 4 }}>
      {note.kind === 'ok' ? <Icon name="check" size={14} color={color} /> : null}
      <Txt size={12} color={color} style={{ flexShrink: 1 }}>{note.text}</Txt>
    </View>
  )
}
