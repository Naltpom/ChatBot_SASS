// Section des réglages de Clip Maker (admins de CM), posée sur l'onglet Réglages ; une section inconnue ramène au
// sommaire.
import { Redirect, Stack, useLocalSearchParams } from 'expo-router'
import { t } from '../../../lib/i18n'
import { SETTINGS_SECTION_LABEL, parseSettingsSection } from '../../../core/apps/clip/jobs/clip-settings.ts'
import { useClipAccess } from './guard'
import { SectionScreen } from './settings/SectionScreen'

export default function ClipSettingsSection() {
  const open = useClipAccess()
  const { section } = useLocalSearchParams<{ section: string }>()
  const id = parseSettingsSection(section)
  if (!open) return null
  if (!id) return <Redirect href="/clip?onglet=reglages" />
  return (
    <>
      <Stack.Screen options={{ title: t(SETTINGS_SECTION_LABEL[id]) }} />
      <SectionScreen id={id} />
    </>
  )
}
