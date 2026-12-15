// « Idées de l'IA » : Claude lit le titre, la description, les chapitres et la miniature, et propose des consignes ; une
// idée touchée remplit la consigne.
import { useState } from 'react'
import { ActivityIndicator, Pressable, StyleSheet, View } from 'react-native'
import { costUsd, fmtUsd, type Source, type SuggestCost } from '../../../../core/apps/clip/jobs/clip.ts'
import { ApiError } from '../../../../lib/http'
import { t } from '../../../../lib/i18n'
import { Button, Msg, Txt } from '../../../../ui/kit'
import { radius, space, useTheme } from '../../../../ui/theme'
import { clipError, suggest } from '../../api'

type Idea = { label: string; instruction: string }

export function Ideas({ source, jobId, onCost, onPick }: {
  source: Source; jobId?: string; onCost?(c: SuggestCost): void; onPick(instruction: string): void
}) {
  const { c } = useTheme()
  const [items, setItems] = useState<Idea[] | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [cost, setCost] = useState(0)
  const ask = async () => {
    setBusy(true); setErr('')
    try {
      const r = await suggest(source, jobId)
      setItems(r.items); setCost(n => n + (costUsd(r.cost) ?? 0)); onCost?.(r.cost)
    } catch (e) {
      setErr(e instanceof ApiError && e.status === 409 ? t('Ajoutez une clé Anthropic dans les réglages pour avoir des idées de consignes.') : clipError(e))
    } finally { setBusy(false) }
  }
  return (
    <View style={{ gap: space.sm }}>
      <Button title={busy ? t('Claude regarde la vidéo…') : items ? t('✨ Autres idées') : t('✨ Idées de l’IA pour cette vidéo')}
        onPress={ask} disabled={busy} style={{ alignSelf: 'flex-start' }} />
      {busy ? <ActivityIndicator color={c.muted} style={{ alignSelf: 'flex-start' }} /> : null}
      {err ? <Msg kind="err">{err}</Msg> : null}
      {cost > 0 ? <Txt size={12} muted>{t('Idées : {cost}', { cost: fmtUsd(cost) })}</Txt> : null}
      {items ? (
        <View accessibilityRole="list" accessibilityLabel={t('Idées de consignes')} style={{ gap: 6 }}>
          {items.map(i => (
            <Pressable key={i.instruction} onPress={() => onPick(i.instruction)} accessibilityRole="button" accessibilityHint={i.instruction}
              style={({ pressed }) => ({ gap: 2, minHeight: 44, padding: space.md, borderRadius: radius.md, borderWidth: StyleSheet.hairlineWidth * 2,
                borderColor: c.border, backgroundColor: pressed ? c.surface2 : c.surface })}>
              <Txt small bold>{i.label}</Txt>
              <Txt size={12} muted>{i.instruction}</Txt>
            </Pressable>
          ))}
        </View>
      ) : null}
    </View>
  )
}
