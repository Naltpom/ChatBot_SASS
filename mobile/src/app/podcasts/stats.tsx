// Écoutes des podcasts de l'espace affiché.
import { Stack } from 'expo-router'
import { t } from '../../lib/i18n'
import { PodcastStatsScreen } from '../../features/podcasts/PodcastStatsScreen'

export default function PodcastStats() {
  return (
    <>
      <Stack.Screen options={{ title: t('Écoutes des podcasts') }} />
      <PodcastStatsScreen />
    </>
  )
}
