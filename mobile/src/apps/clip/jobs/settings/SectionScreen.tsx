// Sous-vue d'une section des réglages de Clip Maker, ouverte depuis le sommaire ; le titre est dans la barre du haut.
import { useState } from 'react'
import { View } from 'react-native'
import { useRouter } from 'expo-router'
import type { SettingsSection } from '../../../../core/apps/clip/jobs/clip-settings.ts'
import { t } from '../../../../lib/i18n'
import { Button, Msg, Screen, Skeleton } from '../../../../ui/kit'
import { space } from '../../../../ui/theme'
import { RelaySection, YouTubeSection } from './AccessSection'
import { CostsSection } from './CostsSection'
import { DefaultsSection, PlacementSection, WhisperSection } from './CutSections'
import { GuestLimitsSection } from './GuestLimitsSection'
import { KeySection } from './KeySection'
import { ServerSection } from './ServerSection'
import { TwitchSection } from './TwitchSection'
import { useSettingsData, type SectionProps } from './useSettingsData'

export function SectionScreen({ id }: { id: SettingsSection }) {
  const router = useRouter()
  const data = useSettingsData()
  const [refreshing, setRefreshing] = useState(false)
  const refresh = () => { setRefreshing(true); data.load().finally(() => setRefreshing(false)) }
  if (!data.s) {
    return (
      <Screen refreshing={refreshing} onRefresh={refresh}>
        {data.denied ? (
          <View style={{ gap: space.sm }}>
            <Msg kind="err">{data.denied}</Msg>
            <Button title={t('Réessayer')} icon="refresh" onPress={refresh} disabled={refreshing} />
          </View>
        ) : <Skeleton h={220} n={2} />}
      </Screen>
    )
  }
  const props: SectionProps = { s: data.s, save: data.save, note: data.note }
  const openJob = (job: string) => router.push(`/clip/${encodeURIComponent(job)}`)
  return (
    <Screen refreshing={refreshing} onRefresh={refresh}>
      {id === 'key' ? <KeySection {...props} /> : null}
      {id === 'costs' ? <CostsSection onOpenJob={openJob} reload={data.version} /> : null}
      {id === 'defaults' ? <DefaultsSection {...props} /> : null}
      {id === 'placement' ? <PlacementSection {...props} /> : null}
      {id === 'whisper' ? <WhisperSection {...props} /> : null}
      {id === 'youtube' ? <YouTubeSection {...props} /> : null}
      {id === 'relay' ? <RelaySection {...props} /> : null}
      {id === 'twitch' ? <TwitchSection reload={data.version} /> : null}
      {id === 'guests' ? <GuestLimitsSection {...props} /> : null}
      {id === 'server' ? <ServerSection status={data.status} /> : null}
    </Screen>
  )
}
