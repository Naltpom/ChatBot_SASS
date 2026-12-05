// Clip Maker : rubriques Nouveau, Projets et Réglages. La rubrique vit dans le paramètre `onglet` : un lien ou le retour
// d'un projet rouvre la bonne.
import { useLocalSearchParams, useRouter } from 'expo-router'
import { View } from 'react-native'
import { useTheme } from '../../ui/theme'
import { useClipAccess } from '../../features/clip/guard'
import { NewTab } from '../../features/clip/new/NewTab'
import { JobsTab } from '../../features/clip/jobs/JobsTab'
import { SettingsTab } from '../../features/clip/settings/SettingsTab'

type Tab = 'nouveau' | 'projets' | 'reglages'
const TABS: readonly Tab[] = ['nouveau', 'projets', 'reglages']
const tabOf = (v: string | string[] | undefined): Tab => TABS.find(x => x === v) ?? 'nouveau'

export default function Clip() {
  const router = useRouter()
  const { c } = useTheme()
  const open = useClipAccess()
  const { onglet } = useLocalSearchParams<{ onglet?: string }>()
  if (!open) return null
  const tab = tabOf(onglet)
  const onOpenJob = (id: string) => router.push(`/clip/${encodeURIComponent(id)}`)
  return (
    <View style={{ flex: 1, backgroundColor: c.bg }}>
      {tab === 'nouveau' ? <NewTab onOpenJob={onOpenJob} /> : null}
      {tab === 'projets' ? <JobsTab onOpenJob={onOpenJob} /> : null}
      {tab === 'reglages' ? <SettingsTab onOpenJob={onOpenJob} /> : null}
    </View>
  )
}
