// Onglet « Nouveau » de Clip Maker, selon les droits (core/clip-access.ts) : import d'une vidéo du téléphone et chaîne
// Twitch (TwitchSection) pour qui a Clip ; recherche, thèmes, tendances, filtres et lien avec « recherche et liens »
// (SearchPanel) ; pour un invité, ce qui reste aujourd'hui, relu à chaque retour sur l'onglet.
import { useCallback, useState } from 'react'
import { View } from 'react-native'
import { useFocusEffect, useRouter } from 'expo-router'
import { t } from '../../../lib/i18n'
import { isSuperadmin } from '../../../lib/api-comptes'
import { useSession } from '../../../lib/session'
import { Button, Msg, Screen, Skeleton, Txt } from '../../../ui/kit'
import { space } from '../../../ui/theme'
import type { LaunchSettings } from '../../../core/clip.ts'
import { canUseSource, clipRights, quotaLines } from '../../../core/clip-access.ts'
import type { TabProps } from '../contracts'
import { clipError, getSettings } from '../api'
import { QuotaNote } from '../parts/QuotaNote'
import { SearchPanel } from './SearchPanel'
import { StartSheet, pickPhoneVideo, type StartPick } from './StartSheet'
import { TwitchSection } from './TwitchSection'

export function NewTab({ onOpenJob }: TabProps) {
  const { me } = useSession()
  const router = useRouter()
  const [settings, setSettings] = useState<LaunchSettings | null>(null)
  const [err, setErr] = useState('')
  const [refreshing, setRefreshing] = useState(false)
  const [tick, setTick] = useState(0)
  const [pick, setPick] = useState<StartPick | null>(null)

  const loadSettings = useCallback(() =>
    getSettings()
      .then(s => { setSettings(s); setErr('') })
      .catch(e => setErr(clipError(e))), [])
  useFocusEffect(useCallback(() => { loadSettings() }, [loadSettings]))
  const refresh = () => { setRefreshing(true); setTick(n => n + 1); loadSettings().finally(() => setRefreshing(false)) }

  const rights = clipRights({ appsClip: true, admin: isSuperadmin(me), access: settings?.access })
  const importVideo = async () => { const file = await pickPhoneVideo(); if (file) setPick({ file }) }
  const upload = <Button icon="upload" title={t('Importer une vidéo du téléphone')} onPress={importVideo} />

  return (
    <Screen refreshing={refreshing} onRefresh={refresh}>
      {quotaLines(settings?.quota).map(l => <QuotaNote key={l.text} line={l} />)}
      {err && !settings ? (
        <View style={{ gap: space.sm }}>
          <Msg kind="err">{err}</Msg>
          <Button small icon="refresh" title={t('Réessayer')} onPress={() => { loadSettings() }} style={{ alignSelf: 'flex-start' }} />
        </View>
      ) : null}
      {!settings && !err ? <Skeleton h={48} /> : null}
      {settings ? (
        <TwitchSection admin={rights.admin} maxMin={settings.max_source_min} tick={tick} onOpenJob={onOpenJob}
          onLaunch={twitch => setPick({ twitch })} />
      ) : null}
      {settings ? (canUseSource(rights, 'search')
        ? <SearchPanel upload={upload} tick={tick} refreshing={refreshing} onPick={setPick} onOpenJob={onOpenJob} />
        : (
          <>
            {upload}
            <Txt small muted>{t('Une vidéo du téléphone : Clip Maker en tire les meilleurs moments, en clips verticaux sous-titrés.')}</Txt>
          </>
        )) : null}
      <StartSheet visible={pick != null} pick={pick} onClose={() => setPick(null)}
        onCreated={job => { setPick(null); loadSettings(); onOpenJob(job.id) }}
        onProjects={() => { setPick(null); loadSettings(); router.push('/clip?onglet=projets') }} />
    </Screen>
  )
}
