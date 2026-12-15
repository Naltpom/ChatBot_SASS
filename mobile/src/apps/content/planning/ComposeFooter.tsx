// Pied de la Nouvelle publication : suivi de l'envoi (fourni par l'écran), « Retour », bouton de l'étape (Suivant,
// réglages, Planifier ou Publier) et ce qui manque encore.
import type { ReactNode } from 'react'
import { StyleSheet, View } from 'react-native'
import { useSafeAreaInsets } from 'react-native-safe-area-context'
import { t } from '../../../lib/i18n'
import { Button, Row } from '../../../ui/kit'
import { Missing } from '../../../ui/Progress'
import { space, useTheme } from '../../../ui/theme'

export function ComposeFooter({ step, busy, when, canEdit, needSettings, hasAccounts, contentBlocked, targetsBlocked, blocking, onGo, onReview, children }: {
  step: 1 | 2 | 3
  busy: boolean
  when: 'now' | 'at'
  canEdit: boolean
  /** Un réseau choisi demande ses réglages avant de planifier. */
  needSettings: boolean
  hasAccounts: boolean
  contentBlocked: boolean
  targetsBlocked: boolean
  /** Problèmes de l'étape affichée, les deux premiers sont rappelés. */
  blocking: string[]
  onGo: (to: 1 | 2 | 3) => void
  onReview: () => void
  children?: ReactNode
}) {
  const { c } = useTheme()
  const insets = useSafeAreaInsets()
  const toSettings = <Button kind="primary" icon="right" title={t('Suivant · réglages')} disabled={targetsBlocked} onPress={() => onGo(3)} style={{ flex: 1 }} />
  const plan = <Button kind="primary" icon={when === 'now' ? 'bolt' : 'clock'} title={busy ? t('Envoi en cours…') : when === 'now' ? t('Publier') : t('Planifier')} loading={busy}
    disabled={!canEdit || targetsBlocked || contentBlocked} onPress={onReview} style={{ flex: 1 }} />
  const primary = step === 1
    ? <Button kind="primary" icon="right" title={t('Suivant')} disabled={contentBlocked} onPress={() => onGo(2)} style={{ flex: 1 }} />
    : step === 2 ? (needSettings ? toSettings : plan) : plan
  return (
    <View style={{ paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: insets.bottom + space.md, gap: space.sm,
      backgroundColor: c.surface, borderTopWidth: StyleSheet.hairlineWidth, borderColor: c.border }}>
      {children}
      <Row gap={space.sm}>
        {step > 1 ? <Button kind="ghost" icon="left" title={t('Retour')} disabled={busy} onPress={() => onGo((step - 1) as 1 | 2)} /> : null}
        {primary}
      </Row>
      {step === 2 && !needSettings && hasAccounts && !busy ? (
        <Button small kind="ghost" icon="settings" title={t('Régler chaque compte (facultatif)')} onPress={() => onGo(3)} />
      ) : null}
      {!busy ? <Missing items={blocking.slice(0, 2).map(p => t(p).replace(/\.$/, '').replace(/^./, x => x.toLowerCase()))} /> : null}
    </View>
  )
}
