// Administration → User stories : le carnet des fonctionnalités (comme cm.chapote.fr/admin/user-stories). Pastilles
// par état, recherche ; une story ouvre sa fiche (app/admin/story/[id].tsx), « + » en crée une.
import { useFocusEffect, useRouter } from 'expo-router'
import { useCallback, useMemo, useState } from 'react'
import { ScrollView, View } from 'react-native'
import { getUserStories, type StoryStatus } from '../../lib/api-admin'
import { locale, t } from '../../lib/i18n'
import { Button, Card, Chip, Empty, Msg, Row, Screen, SearchField, Skeleton, Txt } from '../../ui/kit'
import { space } from '../../ui/theme'
import {
  STORY_PRIORITY_LABEL, STORY_PRIORITY_TONE, STORY_STATUSES, STORY_STATUS_LABEL, STORY_STATUS_TONE, countByStatus, filterStories,
} from '../../features/admin/logic'
import { Pill, day, useAdminData } from '../../features/admin/ui'

export default function AdminStories() {
  const router = useRouter()
  const { data, err, reload, refresh, refreshing } = useAdminData(getUserStories)
  // Au retour d'une fiche : la liste suit (état changé, story créée ou supprimée).
  useFocusEffect(useCallback(() => { reload() }, [reload]))
  // Par défaut : ce qui reste à faire (idées, prévues, en cours), comme le site.
  const [status, setStatus] = useState<StoryStatus | 'active' | null>('active')
  const [q, setQ] = useState('')
  const counts = useMemo(() => countByStatus(data || []), [data])
  const shown = useMemo(() => {
    const all = filterStories(data || [], status === 'active' ? null : status, q)
    return status === 'active' ? all.filter(s => s.status === 'idea' || s.status === 'planned' || s.status === 'in_progress') : all
  }, [data, status, q])
  const active = counts.idea + counts.planned + counts.in_progress

  return (
    <Screen onRefresh={refresh} refreshing={refreshing}>
      <Button kind="primary" icon="plus" title={t('Nouvelle user story')} onPress={() => router.push('/admin/story/new' as never)} />
      <SearchField value={q} onChangeText={setQ} placeholder={t('Rechercher une story')} />
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm }}>
        <Chip label={`${t('À faire')} · ${active}`} selected={status === 'active'} onPress={() => setStatus('active')} />
        <Chip label={`${t('Toutes')} · ${(data || []).length}`} selected={status === null} onPress={() => setStatus(null)} />
        {STORY_STATUSES.map(s => <Chip key={s} label={`${t(STORY_STATUS_LABEL[s])} · ${counts[s]}`} selected={status === s} onPress={() => setStatus(s)} />)}
      </ScrollView>
      {err ? <><Msg kind="err">{err}</Msg><Button title={t('Réessayer')} icon="refresh" onPress={reload} /></> : null}
      {!data && !err ? <Skeleton h={96} n={4} /> : null}
      {data && !shown.length ? <Empty title={q ? t('Aucune story trouvée') : t('Rien ici')} icon="list">{t('Les fonctionnalités imaginées, pour plus tard.')}</Empty> : null}
      {shown.map(s => (
        <Card key={s.id} onPress={() => router.push(`/admin/story/${s.id}` as never)} accessibilityLabel={s.title}>
          <Row style={{ justifyContent: 'space-between' }}>
            <Txt small faint>#{s.id}{s.area ? ` · ${s.area}` : ''}</Txt>
            <Txt size={12} faint>{day(s.updated_at, locale())}</Txt>
          </Row>
          <Txt bold numberOfLines={2}>{s.title}</Txt>
          <Txt small muted numberOfLines={2}>{s.story}</Txt>
          <View style={{ flexDirection: 'row', gap: 6, flexWrap: 'wrap' }}>
            <Pill tone={STORY_STATUS_TONE[s.status]} dot>{t(STORY_STATUS_LABEL[s.status])}</Pill>
            <Pill tone={STORY_PRIORITY_TONE[s.priority]}>{t('Priorité {p}', { p: t(STORY_PRIORITY_LABEL[s.priority]).toLowerCase() })}</Pill>
          </View>
        </Card>
      ))}
    </Screen>
  )
}
