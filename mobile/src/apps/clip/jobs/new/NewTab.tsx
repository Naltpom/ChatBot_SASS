// Onglet « Nouveau » de Clip Maker : champ « lien ou sujet » en tête (avec « recherche et liens »), tuiles de source
// (YouTube, Twitch, Fichier) dont le choix est gardé sur le téléphone, puis la source choisie. Invité à sa limite : les
// gestes qui lancent un projet sont désactivés et la raison est affichée en tête. Réglages et limites relus à chaque
// retour sur l'onglet.
import { useCallback, useEffect, useState } from 'react'
import { View } from 'react-native'
import { useFocusEffect, useRouter } from 'expo-router'
import { t } from '../../../../lib/i18n'
import { isSuperadmin } from '../../../../lib/api-accounts'
import { useSession } from '../../../../lib/session'
import { Button, Empty, Msg, Screen, Skeleton } from '../../../../ui/kit'
import { space } from '../../../../ui/theme'
import { looksLikeUrl, type LaunchSettings } from '../../../../core/apps/clip/jobs/clip.ts'
import { DEFAULT_FILTERS, parseCurrent, parseFilters, type Current, type Filters } from '../../../../core/apps/clip/jobs/clip-jobs.ts'
import { canLaunch, canUseSource, clipRights, quotaLines } from '../../../../core/apps/clip/jobs/clip-access.ts'
import { NEW_SOURCE_KEY, newSourceView, newSources, type NewSource } from '../../../../core/apps/clip/jobs/clip-home.ts'
import type { TabProps } from '../contracts'
import { clipError, getSettings } from '../../api'
import { loadPref, savePref, savePrefText } from '../prefs'
import { LinkField, QuotaBanner, SourceTiles } from './NewHeader'
import { SearchPanel, type SetFilter } from './SearchPanel'
import { StartSheet, pickPhoneVideo, type StartPick } from './StartSheet'
import { TwitchBar, TwitchPanel } from './TwitchPanel'
import { useTwitchHome } from './useTwitchHome'

/** Source, liste et filtres gardés sur le téléphone ; rien n'est affiché tant qu'ils ne sont pas lus. */
function useHomePrefs() {
  const [ready, setReady] = useState(false)
  const [source, setSource] = useState<string | null>(null)
  const [current, setCurrent] = useState<Current>({ theme: 'trend' })
  const [filters, setFilters] = useState<Filters>({ ...DEFAULT_FILTERS })
  useEffect(() => {
    let alive = true
    Promise.all([loadPref(NEW_SOURCE_KEY, raw => raw), loadPref('clip.current', parseCurrent), loadPref('clip.filters', parseFilters)])
      .then(([s, cur, f]) => { if (alive) { setSource(s); setCurrent(cur); setFilters(f); setReady(true) } })
    return () => { alive = false }
  }, [])
  useEffect(() => { if (ready) savePref('clip.current', current) }, [current, ready])
  useEffect(() => { if (ready) savePref('clip.filters', filters) }, [filters, ready])
  const keepSource = (s: string) => { setSource(s); savePrefText(NEW_SOURCE_KEY, s) }
  const setFilter: SetFilter = (k, v) => setFilters(prev => ({ ...prev, [k]: v }))
  return { ready, source, keepSource, current, setCurrent, filters, setFilter }
}

export function NewTab({ onOpenJob }: TabProps) {
  const { me } = useSession()
  const router = useRouter()
  const [settings, setSettings] = useState<LaunchSettings | null>(null)
  const [err, setErr] = useState('')
  const [refreshing, setRefreshing] = useState(false)
  const [tick, setTick] = useState(0)
  const [pick, setPick] = useState<StartPick | null>(null)
  const prefs = useHomePrefs()
  const tw = useTwitchHome(tick)

  const loadSettings = useCallback(() =>
    getSettings()
      .then(s => { setSettings(s); setErr('') })
      .catch(e => setErr(clipError(e))), [])
  useFocusEffect(useCallback(() => { loadSettings() }, [loadSettings]))
  const refresh = () => { setRefreshing(true); setTick(n => n + 1); loadSettings().finally(() => setRefreshing(false)) }

  const rights = clipRights({ appsClip: true, admin: isSuperadmin(me), access: settings?.access })
  const search = canUseSource(rights, 'search')
  const sources = newSources({ search, twitch: tw.data?.enabled !== false })
  const view = newSourceView(prefs.source, sources)
  const blocked = !!settings && !canLaunch(settings.quota)
  const importVideo = async () => { const file = await pickPhoneVideo(); if (file) setPick({ file }) }
  const choose = (s: NewSource) => { if (s === 'file') importVideo(); else prefs.keepSource(s) }
  const submit = (text: string) => {
    if (looksLikeUrl(text)) { setPick({ url: text }); return }
    prefs.setCurrent({ q: text }); prefs.keepSource('youtube')
  }
  const done = () => { setPick(null); tw.clear(); loadSettings() }
  const bar = settings && prefs.ready && view === 'twitch' && tw.account && tw.view === 'clips'
    ? <TwitchBar count={tw.picked.length} blocked={blocked}
        onContinue={() => { if (tw.account) setPick({ twitch: { kind: 'clips', account_id: tw.account.id, clips: tw.picked } }) }} />
    : null

  return (
    <Screen refreshing={refreshing} onRefresh={refresh} footer={bar}>
      {err && !settings ? (
        <View style={{ gap: space.sm }}>
          <Msg kind="err">{err}</Msg>
          <Button icon="refresh" title={t('Réessayer')} onPress={() => { loadSettings() }} style={{ alignSelf: 'flex-start' }} />
        </View>
      ) : null}
      {(!settings || !prefs.ready) && !err ? <Skeleton h={160} /> : null}
      {settings && prefs.ready ? (
        <>
          <QuotaBanner lines={quotaLines(settings.quota)} />
          {search ? <LinkField key={'q' in prefs.current ? prefs.current.q : ''} initial={'q' in prefs.current ? prefs.current.q : ''}
            blocked={blocked} onSubmit={submit} /> : null}
          <SourceTiles sources={sources} view={view} blocked={blocked} onChoose={choose} />
          {view === 'youtube' ? (
            <SearchPanel current={prefs.current} onCurrent={prefs.setCurrent} filters={prefs.filters} setFilter={prefs.setFilter} tick={tick}
              refreshing={refreshing} blocked={blocked} onPick={setPick} onOpenJob={onOpenJob} />
          ) : null}
          {view === 'twitch' ? (
            <TwitchPanel tw={tw} maxMin={settings.max_source_min} blocked={blocked} onOpenJob={onOpenJob} onLaunch={twitch => setPick({ twitch })} />
          ) : null}
          {view === null ? (
            <Empty icon="upload" title={t('Importer une vidéo')}
              action={<Button kind="primary" icon="upload" title={t('Choisir un fichier')} disabled={blocked} onPress={importVideo} />}>
              {t('Une vidéo de votre téléphone : Clip Maker en tire les meilleurs moments, en clips verticaux sous-titrés.')}
            </Empty>
          ) : null}
        </>
      ) : null}
      <StartSheet visible={pick != null} pick={pick} onClose={() => setPick(null)}
        onCreated={job => { done(); onOpenJob(job.id) }}
        onProjects={() => { done(); router.push('/clip?onglet=projets') }} />
    </Screen>
  )
}
