// Haut de « Nouveau » : limites du jour d'un invité (à sa limite, la raison et ce qui reste possible), champ « lien ou
// sujet », tuiles de source.
import { useState } from 'react'
import { Pressable, StyleSheet, View } from 'react-native'
import { looksLikeUrl } from '../../../../core/apps/clip/jobs/clip.ts'
import type { QuotaLine } from '../../../../core/apps/clip/jobs/clip-access.ts'
import { NEW_SOURCE_LABEL, type NewSource, type NewSourceView } from '../../../../core/apps/clip/jobs/clip-home.ts'
import { t } from '../../../../lib/i18n'
import { Button, Field, Icon, Msg, Row, Txt } from '../../../../ui/kit'
import { radius, space, useTheme } from '../../../../ui/theme'
import { TOUCH_MIN } from '../parts/Choice'
import { SourceLogo } from '../parts/SourceLogo'

/** Ce qui bloque en message, en tête ; ce qui reste en une ligne discrète. */
export function QuotaBanner({ lines }: { lines: QuotaLine[] }) {
  const { c } = useTheme()
  if (!lines.length) return null
  const quiet = lines.filter(l => l.tone === 'muted')
  return (
    <View style={{ gap: space.sm }}>
      {lines.filter(l => l.tone !== 'muted').map(l => (
        <Msg key={l.text} kind={l.tone === 'danger' ? 'err' : 'warn'}>
          <Txt small bold color={l.tone === 'danger' ? c.danger : c.warn}>{t(l.text, l.vars)}</Txt>
          {l.tone === 'danger' ? <Txt size={12} muted>{t('Vous pouvez encore parcourir les vidéos ; le lancement reprend demain.')}</Txt> : null}
        </Msg>
      ))}
      {quiet.length ? (
        <Row gap={6} style={{ alignItems: 'flex-start' }}>
          <Icon name="info" size={16} color={c.muted} />
          <Txt size={12} muted style={{ flex: 1 }}>{quiet.map(l => t(l.text, l.vars)).join(' · ')}</Txt>
        </Row>
      ) : null}
    </View>
  )
}

/** Un lien s'ouvre tout de suite (sauf à la limite du jour) ; un mot lance une recherche YouTube. */
export function LinkField({ initial, blocked, onSubmit }: { initial: string; blocked: boolean; onSubmit(text: string): void }) {
  const [q, setQ] = useState(initial)
  const text = q.trim()
  const isUrl = looksLikeUrl(text)
  const off = !text || (isUrl && blocked)
  const go = () => { if (!off) onSubmit(text) }
  return (
    <View style={{ gap: 6 }}>
      <Txt small bold>{t('Lien d’une vidéo ou sujet à chercher')}</Txt>
      <Row gap={space.sm} style={{ alignItems: 'flex-start' }}>
        <Field value={q} onChangeText={setQ} placeholder={t('https://… ou « podcast business »')} accessibilityLabel={t('Lien d’une vidéo ou sujet à chercher')}
          returnKeyType={isUrl ? 'go' : 'search'} onSubmitEditing={go} autoCapitalize="none" autoCorrect={false} keyboardType="default"
          style={{ flex: 1 }} />
        <Button kind="primary" title={isUrl ? t('Ouvrir') : t('Chercher')} onPress={go} disabled={off} />
      </Row>
      <Txt size={12} muted>{t('Un lien s’ouvre tout de suite ; un mot lance une recherche YouTube.')}</Txt>
    </View>
  )
}

/** Tuiles de source : YouTube et Twitch changent la vue ; Fichier ouvre le sélecteur du téléphone. */
export function SourceTiles({ sources, view, blocked, onChoose }: {
  sources: NewSource[]; view: NewSourceView | null; blocked: boolean; onChoose(s: NewSource): void
}) {
  const { c } = useTheme()
  return (
    <View accessibilityRole="radiogroup" accessibilityLabel={t('Source de la vidéo')} style={{ flexDirection: 'row', gap: space.sm }}>
      {sources.map(s => {
        const on = s !== 'file' && view === s
        const off = s === 'file' && blocked
        return (
          <Pressable key={s} onPress={() => onChoose(s)} disabled={off}
            accessibilityRole={s === 'file' ? 'button' : 'radio'} accessibilityState={s === 'file' ? { disabled: off } : { checked: on }}
            accessibilityHint={s === 'file' ? t('Ouvre les vidéos du téléphone') : undefined}
            style={({ pressed }) => ({ flex: 1, minHeight: TOUCH_MIN + 20, alignItems: 'center', justifyContent: 'center', gap: 4, padding: space.sm,
              borderRadius: radius.md, borderWidth: on ? 2 : StyleSheet.hairlineWidth * 2, borderColor: on ? c.primary : c.borderStrong,
              backgroundColor: on ? c.infoBg : c.surface, opacity: off ? 0.45 : pressed ? 0.7 : 1 })}>
            <SourceLogo source={s} size={22} />
            <Txt small bold={on}>{t(NEW_SOURCE_LABEL[s])}</Txt>
          </Pressable>
        )
      })}
    </View>
  )
}
