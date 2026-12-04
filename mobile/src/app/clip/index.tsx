// Clip Maker : onglets Nouveau, Projets et Réglages. L'onglet vit dans le paramètre `onglet` : un lien ou le retour
// d'un projet rouvre le bon.
import { Stack, useLocalSearchParams, useRouter } from 'expo-router'
import { View } from 'react-native'
import { t } from '../../lib/i18n'
import { Seg } from '../../ui/kit'
import { space, useTheme } from '../../ui/theme'
import { APPS } from '../../core/apps.ts'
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
      <Stack.Screen options={{ title: APPS.clip.name }} />
      <View style={{ paddingHorizontal: space.lg, paddingTop: space.md, width: '100%', maxWidth: 820, alignSelf: 'center' }}>
        <Seg<Tab> label={t('Rubriques de Clip Maker')} value={tab} onChange={v => router.setParams({ onglet: v })}
          options={[['nouveau', t('Nouveau')], ['projets', t('Projets')], ['reglages', t('Réglages')]]} />
      </View>
      {tab === 'nouveau' ? <NewTab onOpenJob={onOpenJob} /> : null}
      {tab === 'projets' ? <JobsTab onOpenJob={onOpenJob} /> : null}
      {tab === 'reglages' ? <SettingsTab onOpenJob={onOpenJob} /> : null}
    </View>
  )
}
