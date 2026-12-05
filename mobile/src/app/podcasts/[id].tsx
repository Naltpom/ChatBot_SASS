// Fiche d'une émission ; `?episode=<id>` déroule cet épisode (lien du planning ou du site).
import { Stack, useLocalSearchParams, useRouter } from 'expo-router'
import { t } from '../../lib/i18n'
import { IconButton } from '../../ui/kit'
import { routeId } from '../../features/podcasts/logic.ts'
import { ShowScreen } from '../../features/podcasts/ShowScreen'

export default function PodcastShow() {
  const router = useRouter()
  const { id, episode } = useLocalSearchParams<{ id: string; episode?: string }>()
  // Ouverte par un lien (notification, lien profond), la fiche n'a pas d'écran précédent : la flèche mène aux émissions.
  const headerLeft = router.canGoBack()
    ? undefined
    : () => <IconButton icon="left" label={t('Podcasts')} onPress={() => router.replace('/podcasts')} />
  return (
    <>
      <Stack.Screen options={{ title: t('Podcast'), headerLeft }} />
      <ShowScreen key={`${id}|${episode ?? ''}`} id={routeId(id)} episodeId={routeId(episode)} />
    </>
  )
}
