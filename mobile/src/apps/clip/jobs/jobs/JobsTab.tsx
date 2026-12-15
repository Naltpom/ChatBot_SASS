// Onglet « Projets » de Clip Maker : recherche, filtres de statut avec leur nombre, puis les projets (JobCard). Liste
// relue toutes les 3 s tant qu'un projet travaille.
import { useCallback, useState } from 'react'
import { ScrollView, View } from 'react-native'
import { useFocusEffect, useRouter } from 'expo-router'
import { t } from '../../../../lib/i18n'
import { useNow } from '../../../../lib/hooks'
import { Button, Empty, Msg, Screen, SearchField, Skeleton } from '../../../../ui/kit'
import { space } from '../../../../ui/theme'
import type { JobSummary } from '../../../../core/apps/clip/jobs/clip.ts'
import { listPollActive } from '../../../../core/apps/clip/jobs/clip-jobs.ts'
import { JOB_FILTERS, filterJobs, jobFilterCounts, type JobFilter } from '../../../../core/apps/clip/jobs/clip-home.ts'
import type { TabProps } from '../contracts'
import { clipError, listJobs } from '../../api'
import { useMediaHeaders } from '../media'
import { ChoiceChip } from '../parts/Choice'
import { usePoll } from '../poll'
import { JobCard } from './JobCard'

const POLL_MS = 3000

export function JobsTab({ onOpenJob }: TabProps) {
  const router = useRouter()
  const [items, setItems] = useState<JobSummary[] | null>(null)
  const [err, setErr] = useState('')
  const [refreshing, setRefreshing] = useState(false)
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState<JobFilter>('all')
  const headers = useMediaHeaders()
  const now = useNow(60000)

  const load = useCallback(() =>
    listJobs()
      .then(r => { setItems(r.items); setErr('') })
      .catch(e => setErr(clipError(e))), [])
  // Un projet supprimé ou lancé depuis une autre page : la liste suit au retour sur l'écran.
  useFocusEffect(useCallback(() => { load() }, [load]))
  // Après une erreur, plus d'appel automatique : seul « Réessayer » relance, sinon le même refus reviendrait toutes les
  // 3 s.
  usePoll(load, !err && listPollActive(items), POLL_MS)

  const refresh = () => { setRefreshing(true); load().finally(() => setRefreshing(false)) }
  const counts = items ? jobFilterCounts(items, query) : null
  const shown = items ? filterJobs(items, filter, query) : []

  return (
    <Screen refreshing={refreshing} onRefresh={refresh}>
      {err ? (
        <View style={{ gap: space.sm }}>
          <Msg kind="err">{err}</Msg>
          <Button title={t('Réessayer')} icon="refresh" onPress={refresh} disabled={refreshing} />
        </View>
      ) : null}
      {!items && !err ? <Skeleton h={120} n={4} /> : null}
      {items && !items.length ? (
        <Empty icon="folder" title={t('Aucun projet pour l’instant')}
          action={<Button kind="primary" icon="plus" title={t('Nouveau projet')} onPress={() => router.push('/clip?onglet=nouveau')} />}>
          {t('Collez un lien, cherchez une vidéo ou importez un fichier : les clips arrivent ici.')}
        </Empty>
      ) : null}
      {items && items.length && counts ? (
        <>
          <SearchField value={query} onChangeText={setQuery} placeholder={t('Chercher un projet : titre, chaîne, lien')} />
          <ScrollView horizontal showsHorizontalScrollIndicator={false} accessibilityLabel={t('Statut')} style={{ marginHorizontal: -space.lg }}
            contentContainerStyle={{ gap: space.sm, paddingHorizontal: space.lg }}>
            {JOB_FILTERS.map(([k, label]) => (
              <ChoiceChip key={k} label={t(label)} count={counts[k]} selected={filter === k} onPress={() => setFilter(k)}
                accessibilityLabel={t('{label} : {n}', { label: t(label), n: counts[k] })} />
            ))}
          </ScrollView>
          {shown.length
            ? shown.map(j => <JobCard key={j.id} job={j} headers={headers} now={now} onOpen={() => onOpenJob(j.id)} onChanged={load} />)
            : <Empty icon="search" title={t('Aucun projet ne correspond')}>{t('Changez la recherche ou le filtre.')}</Empty>}
        </>
      ) : null}
    </Screen>
  )
}
