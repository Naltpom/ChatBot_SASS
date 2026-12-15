// Carte d'une automatisation : phrase « Quand … · si … · alors … », état, raison, essai, interrupteur et « Réactiver ».
// Toucher la phrase ouvre le journal de l'automatisation.
import { useState } from 'react'
import { Pressable, View } from 'react-native'
import { t } from '../../../lib/i18n'
import { Button, Card, Icon, Msg, Row, Txt } from '../../../ui/kit'
import { space, useTheme } from '../../../ui/theme'
import { Pill, SwitchRow } from '../../../ui/pill'
import { ruleCard, type Catalog, type Rule } from '../../../core/apps/chain/rules/chain.ts'

export function RuleCard({ rule, catalog, onOpen, onToggle, onReactivate }: {
  rule: Rule
  catalog: Catalog
  onOpen: () => void
  onToggle: (enabled: boolean) => Promise<void>
  onReactivate: () => Promise<void>
}) {
  const { c } = useTheme()
  const card = ruleCard(rule, catalog, t)
  const summary = card.summary
  const [asked, setAsked] = useState<boolean | null>(null)
  const [err, setErr] = useState('')
  const run = (p: Promise<void>) => p.then(() => setErr('')).catch((e: Error) => setErr(e?.message || t('Erreur')))
  const toggle = (on: boolean) => {
    setAsked(on)
    run(onToggle(on)).finally(() => setAsked(null))
  }
  return (
    <Card>
      <Pressable onPress={onOpen} accessibilityRole="button" accessibilityLabel={`${rule.title}. ${card.label}. ${summary}`}
        style={({ pressed }) => ({ gap: space.xs, opacity: pressed ? 0.7 : 1 })}>
        <Row gap={space.sm}>
          <Txt bold size={17} numberOfLines={2} style={{ flex: 1, minWidth: 0 }}>{rule.title}</Txt>
          <Pill tone={card.tone} dot>{card.label}</Pill>
          <Icon name="right" size={18} color={c.muted} />
        </Row>
        <Txt small muted>{summary}</Txt>
        {card.reason ? <Txt small color={c.danger}>{card.reason}</Txt> : null}
        {card.muted ? <Txt size={12} muted>{card.muted}</Txt> : null}
        {card.trial ? <Txt size={12} muted>{card.trial}</Txt> : null}
        {card.trialStale ? <Txt size={12} color={c.warn}>{t('Essai fait sur une autre version')}</Txt> : null}
      </Pressable>
      <View style={{ gap: space.sm }}>
        <SwitchRow label={t('Automatisation active')} value={asked ?? card.checked} disabled={card.toggleDisabled || asked !== null}
          onChange={toggle} />
        {card.toggleHint ? <Txt size={12} muted>{card.toggleHint}</Txt> : null}
        {card.reactivable ? <Button small icon="refresh" title={t('Réactiver')} onPress={() => run(onReactivate())} style={{ alignSelf: 'flex-start' }} /> : null}
        {err ? <Msg kind="err">{err}</Msg> : null}
      </View>
    </Card>
  )
}
