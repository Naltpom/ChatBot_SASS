// Une émission = la fiche de son compte dans Mes réseaux.
import { Redirect, useLocalSearchParams } from 'expo-router'
import { routeId, showAccountKey } from '../../features/podcasts/logic.ts'

export default function PodcastShow() {
  const { id } = useLocalSearchParams<{ id: string }>()
  const show = routeId(id)
  if (show == null) return <Redirect href="/accounts" />
  return <Redirect href={{ pathname: '/account-sheet/[key]', params: { key: showAccountKey(show) } }} />
}
