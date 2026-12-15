// Onglet « Réglages » de Clip Maker (admins de CM) : en tête, ce qui est à régler ; puis un sommaire groupé
// (intelligence artificielle, découpage, sources, accès, serveur) dont chaque ligne donne l'état de sa section et ouvre
// sa sous-vue (/clip/settings/<section>).
import { useState, type ReactNode } from 'react'
import { Pressable, View } from 'react-native'
import { useRouter } from 'expo-router'
import {
  SETTINGS_GROUPS, SETTINGS_SECTION_LABEL, alertsTitle, sectionState, settingsAlerts, type SettingsAlert, type SettingsFacts, type SettingsSection,
} from '../../../../core/apps/clip/jobs/clip-settings.ts'
import { t } from '../../../../lib/i18n'
import { Button, Card, Icon, Label, Msg, Screen, Skeleton, Txt } from '../../../../ui/kit'
import { radius, space, useTheme } from '../../../../ui/theme'
import { useToneColor } from '../../../../ui/pill'
import type { TabProps } from '../contracts'
import { TOUCH_MIN } from '../parts/Choice'
import { SECTION_ICON } from '../parts/home-texts'
import { joinPhrases } from '../parts/OptionsForm'
import { useSettingsData } from './useSettingsData'

export const sectionPath = (id: SettingsSection) => `/clip/settings/${id}` as const

/** Même contrat que les autres onglets ; le sommaire n'ouvre aucun projet. */
export const SettingsTab: (props: TabProps) => ReactNode = () => <SettingsSummary />

function SettingsSummary() {
  const router = useRouter()
  const data = useSettingsData()
  const [refreshing, setRefreshing] = useState(false)
  const refresh = () => { setRefreshing(true); data.load().finally(() => setRefreshing(false)) }
  const open = (id: SettingsSection) => router.push(sectionPath(id))
  if (!data.facts) {
    return (
      <Screen refreshing={refreshing} onRefresh={refresh}>
        {data.denied ? (
          <View style={{ gap: space.sm }}>
            <Msg kind="err">{data.denied}</Msg>
            <Button title={t('Réessayer')} icon="refresh" onPress={refresh} disabled={refreshing} />
          </View>
        ) : <Skeleton h={180} n={3} />}
      </Screen>
    )
  }
  return (
    <Screen refreshing={refreshing} onRefresh={refresh}>
      <AlertsBox alerts={settingsAlerts(data.facts)} onOpen={open} />
      {SETTINGS_GROUPS.map(g => <GroupCard key={g.id} label={t(g.label)} sections={g.sections} facts={data.facts} onOpen={open} />)}
    </Screen>
  )
}

/** Ce qui est à régler, chaque point menant à sa section. */
function AlertsBox({ alerts, onOpen }: { alerts: SettingsAlert[]; onOpen(id: SettingsSection): void }) {
  const { c } = useTheme()
  if (!alerts.length) return null
  const title = alertsTitle(alerts.length)
  const danger = alerts.some(a => a.tone === 'danger')
  const color = danger ? c.danger : c.warn
  return (
    <View accessibilityRole="alert" style={{ gap: 2, padding: space.md, borderRadius: radius.md, backgroundColor: danger ? c.dangerBg : c.warnBg }}>
      <Txt small bold color={color}>{t(title.text, title.vars)}</Txt>
      {alerts.map(a => (
        <Pressable key={a.text} onPress={() => onOpen(a.section)} accessibilityRole="link"
          style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: space.sm, minHeight: TOUCH_MIN, opacity: pressed ? 0.6 : 1 })}>
          <Txt small style={{ flex: 1 }}>{t(a.text, a.vars)}</Txt>
          <Icon name="right" size={16} color={color} />
        </Pressable>
      ))}
    </View>
  )
}

function GroupCard({ label, sections, facts, onOpen }: {
  label: string; sections: readonly SettingsSection[]; facts: SettingsFacts | null; onOpen(id: SettingsSection): void
}) {
  const { c } = useTheme()
  const tone = useToneColor()
  if (!facts) return null
  return (
    <View style={{ gap: space.sm }}>
      <Label>{label}</Label>
      <Card style={{ padding: 0, gap: 0, overflow: 'hidden' }}>
        {sections.map((id, i) => {
          const st = sectionState(id, facts)
          const summary = joinPhrases(st.parts)
          return (
            <Pressable key={id} onPress={() => onOpen(id)} accessibilityRole="button"
              accessibilityLabel={summary ? `${t(SETTINGS_SECTION_LABEL[id])}, ${summary}` : t(SETTINGS_SECTION_LABEL[id])}
              style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: TOUCH_MIN + 12,
                paddingHorizontal: space.md, paddingVertical: space.sm, borderTopWidth: i ? 1 : 0, borderColor: c.border,
                backgroundColor: pressed ? c.surface2 : 'transparent' })}>
              <Icon name={SECTION_ICON[id]} size={20} color={c.muted} />
              <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
                <Txt>{t(SETTINGS_SECTION_LABEL[id])}</Txt>
                {summary ? <Txt size={12} numberOfLines={2} color={st.tone === 'muted' || st.tone === 'info' ? c.muted : tone(st.tone)}>{summary}</Txt> : null}
              </View>
              <Icon name="right" size={16} color={c.muted} />
            </Pressable>
          )
        })}
      </Card>
    </View>
  )
}
