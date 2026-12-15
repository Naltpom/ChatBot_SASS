// Clip Maker : rubriques Nouveau, Projets et, pour un admin de CM, Réglages (core/apps/clip/jobs/clip-access.ts). La rubrique vit dans
// le paramètre `onglet` : un lien ou le retour d'un projet rouvre la bonne ; une rubrique non permise ouvre Nouveau.
import { useLocalSearchParams, useRouter } from 'expo-router'
import { View } from 'react-native'
import { useTheme } from '../../../ui/theme'
import { isSuperadmin } from '../../../lib/api-accounts'
import { useSession } from '../../../lib/session'
import { clipRights, clipTabOf } from '../../../core/apps/clip/jobs/clip-access.ts'
import { useClipAccess } from './guard'
import { NewTab } from './new/NewTab'
import { JobsTab } from './jobs/JobsTab'
import { SettingsTab } from './settings/SettingsTab'

export default function Clip() {
  const router = useRouter()
  const { c } = useTheme()
  const { me } = useSession()
  const open = useClipAccess()
  const { onglet } = useLocalSearchParams<{ onglet?: string }>()
  if (!open) return null
  const tab = clipTabOf(onglet, clipRights({ appsClip: true, admin: isSuperadmin(me) }))
  const onOpenJob = (id: string) => router.push(`/clip/${encodeURIComponent(id)}`)
  return (
    <View style={{ flex: 1, backgroundColor: c.bg }}>
      {tab === 'nouveau' ? <NewTab onOpenJob={onOpenJob} /> : null}
      {tab === 'projets' ? <JobsTab onOpenJob={onOpenJob} /> : null}
      {tab === 'reglages' ? <SettingsTab onOpenJob={onOpenJob} /> : null}
    </View>
  )
}
