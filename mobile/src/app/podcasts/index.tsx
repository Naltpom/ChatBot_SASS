// Podcasts : émissions de l'espace affiché.
import { Stack } from 'expo-router'
import { t } from '../../lib/i18n'
import { ShowsScreen } from '../../features/podcasts/ShowsScreen'

export default function Podcasts() {
  return (
    <>
      <Stack.Screen options={{ title: t('Podcasts') }} />
      <ShowsScreen />
    </>
  )
}
