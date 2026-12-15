// « Nouveau », source YouTube : thèmes sur une ligne qui défile, filtres repliés derrière des puces à chevron (le choix
// s'ouvre dans une feuille), légende puis résultats ; une vidéo qui a déjà un projet le signale. Même requête que le
// site (searchPlan).
import { useCallback, useEffect, useState } from 'react'
import { Pressable, ScrollView, View } from 'react-native'
import { useFocusEffect } from 'expo-router'
import { t } from '../../../../lib/i18n'
import { useNow } from '../../../../lib/hooks'
import { Button, Divider, Empty, Icon, Msg, Row, Sheet, Skeleton, Txt } from '../../../../ui/kit'
import { space, useTheme } from '../../../../ui/theme'
import { THEMES, type JobSummary, type SearchItem } from '../../../../core/apps/clip/jobs/clip.ts'
import { REGION_LABEL, searchPlan, videoKey, type Current, type Filters, type Region } from '../../../../core/apps/clip/jobs/clip-jobs.ts'
import { clipError, listJobs, search, trending } from '../../api'
import { ChoiceChip, TOUCH_MIN } from '../parts/Choice'
import { ResultRow } from './ResultRow'
import type { StartPick } from './StartSheet'

type FilterKey = 'region' | 'lang' | 'cc' | 'sort' | 'duration' | 'upload'
export type SetFilter = <K extends keyof Filters>(k: K, v: Filters[K]) => void

function choices(k: FilterKey, theme: boolean, trend: boolean): [string, string][] {
  switch (k) {
    case 'region': return (Object.keys(REGION_LABEL) as Region[]).map(r => [r, t(REGION_LABEL[r])])
    case 'lang': return [['fr', t('Français')], ['world', t('Monde (anglais)')]]
    case 'cc': return [['cc', t('Creative Commons')], ['all', t('Toutes licences')]]
    case 'sort': return [['views', t('Plus vues')], ['relevance', t('Pertinence')], ['date', t('Plus récentes')]]
    case 'duration': return [
      ['any', trend ? t('Plus de 4 min') : t('Toutes durées')], ['medium', t('4 à 20 min')], ['long', t('Plus de 20 min')], ['short', t('Moins de 4 min')],
    ]
    case 'upload': return [
      ['any', theme ? t('Cette semaine') : t('Toutes dates')], ['today', t('Aujourd’hui')], ['week', t('Cette semaine')],
      ['month', t('Ce mois-ci')], ['year', t('Cette année')],
    ]
  }
}

const title = (k: FilterKey): string =>
  ({ region: t('Pays'), lang: t('Langue'), cc: t('Licence'), sort: t('Tri'), duration: t('Durée'), upload: t('Date de mise en ligne') })[k]

const valueOf = (f: Filters, k: FilterKey): string => (k === 'cc' ? (f.cc ? 'cc' : 'all') : String(f[k]))

function apply(set: SetFilter, k: FilterKey, v: string) {
  if (k === 'cc') set('cc', v === 'cc')
  else set(k, v as Filters[typeof k])
}

/** Projets de la personne par vidéo, relus au retour sur l'onglet (un projet créé ou supprimé ailleurs). */
function useProjects(tick: number) {
  const [projects, setProjects] = useState<Map<string, JobSummary>>(new Map())
  const load = useCallback(() => {
    listJobs()
      .then(r => setProjects(new Map(r.items.filter(j => j.url || j.video_id).map(j => [videoKey(j.url, j.video_id), j]))))
      .catch(() => {})
  }, [])
  useFocusEffect(load)
  useEffect(() => { if (tick) load() }, [tick, load])
  return projects
}

export interface SearchPanelProps {
  current: Current; onCurrent(c: Current): void
  filters: Filters; setFilter: SetFilter
  /** Change quand l'onglet est tiré pour actualiser. */
  tick: number
  refreshing: boolean
  /** Limite du jour atteinte : les résultats ne lancent rien. */
  blocked: boolean
  onPick(p: StartPick): void
  onOpenJob(id: string): void
}

export function SearchPanel({ current, onCurrent, filters: f, setFilter, tick, refreshing, blocked, onPick, onOpenJob }: SearchPanelProps) {
  const projects = useProjects(tick)
  const now = useNow(60000)
  const [res, setRes] = useState<{ key: string; items: SearchItem[] | null; err: string } | null>(null)
  const [retry, setRetry] = useState(0)
  const [open, setOpen] = useState<FilterKey | null>(null)

  // Résultats rangés sous la clé de leur requête : une requête plus récente rend les précédents périmés.
  const key = JSON.stringify([current, f, tick, retry])
  useEffect(() => {
    let off = false
    const plan = searchPlan(current, f)
    const req = plan.kind === 'search' ? search(plan.query) : trending(plan.region, plan.category, plan.longOnly)
    req.then(r => { if (!off) setRes({ key, items: r.items, err: '' }) })
      .catch(e => { if (!off) setRes({ key, items: null, err: clipError(e) }) })
    return () => { off = true }
  }, [current, f, key])
  const fresh = res?.key === key ? res : null
  const items = fresh?.items ?? null
  const err = fresh?.err ?? ''

  const theme = 'theme' in current ? current.theme : null
  const isTrend = theme === 'trend'
  const themeLabel = 'q' in current ? t('« {q} »', { q: current.q }) : t(THEMES.find(x => x.id === current.theme)?.label ?? '')
  const lists: FilterKey[] = isTrend ? ['region', 'duration'] : theme ? ['lang', 'cc', 'duration', 'upload'] : ['cc', 'sort', 'duration', 'upload']
  const label = (k: FilterKey) => choices(k, !!theme, isTrend).find(([v]) => v === valueOf(f, k))?.[1] ?? ''

  return (
    <>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} accessibilityLabel={t('Thèmes')} style={{ marginHorizontal: -space.lg }}
        contentContainerStyle={{ gap: space.sm, paddingHorizontal: space.lg }}>
        {THEMES.map(th => <ChoiceChip key={th.id} label={t(th.label)} selected={theme === th.id} onPress={() => onCurrent({ theme: th.id })} />)}
      </ScrollView>
      <Row gap={space.sm} wrap>
        {lists.map(k => (
          <ChoiceChip key={k} icon="down" label={label(k)} accessibilityLabel={t('{filter} : {value}', { filter: title(k), value: label(k) })}
            onPress={() => setOpen(k)} />
        ))}
      </Row>
      <Txt small muted>{isTrend
        ? t('{label} · vidéos populaires du moment ({region}), toutes licences : vérifiez-la avant de publier.', { label: themeLabel, region: t(REGION_LABEL[f.region]) })
        : t('{label} · les plus vues', { label: themeLabel })}</Txt>
      {err ? (
        <View style={{ gap: space.sm }}>
          <Msg kind="err">{err}</Msg>
          <Button icon="refresh" title={t('Réessayer')} onPress={() => setRetry(n => n + 1)} style={{ alignSelf: 'flex-start' }} />
        </View>
      ) : null}
      {!fresh && !refreshing ? <Skeleton h={92} n={5} /> : null}
      {items ? (items.length ? (
        <View style={{ gap: space.md }} accessibilityLabel={t('Résultats')}>
          {items.map((it, i) => (
            <View key={it.id} style={{ gap: space.md }}>
              {i > 0 ? <Divider /> : null}
              <ResultRow item={it} job={projects.get(videoKey(it.url, it.id))} trend={isTrend} blocked={blocked} now={now}
                onPress={() => onPick({ url: it.url, item: it })} onOpenJob={onOpenJob} />
            </View>
          ))}
        </View>
      ) : (
        <Empty icon="search" title={t('Aucun résultat')}
          action={!isTrend && f.cc ? <Button title={t('Toutes les licences')} onPress={() => setFilter('cc', false)} /> : undefined}>
          {!isTrend && f.cc ? t('Peu de vidéos sont en Creative Commons : retirez ce filtre ou élargissez la date.') : t('Essayez un autre sujet ou un autre thème.')}
        </Empty>
      )) : null}

      <Sheet visible={open != null} title={open ? title(open) : ''} onClose={() => setOpen(null)}>
        {open ? choices(open, !!theme, isTrend).map(([v, l]) => <FilterOption key={v} label={l} on={valueOf(f, open) === v}
          onPress={() => { apply(setFilter, open, v); setOpen(null) }} />) : null}
      </Sheet>
    </>
  )
}

function FilterOption({ label, on, onPress }: { label: string; on: boolean; onPress(): void }) {
  const { c } = useTheme()
  return (
    <Pressable accessibilityRole="radio" accessibilityState={{ checked: on }} onPress={onPress}
      style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', minHeight: TOUCH_MIN + 4, opacity: pressed ? 0.6 : 1 })}>
      <Txt bold={on}>{label}</Txt>
      {on ? <Icon name="check" size={20} color={c.primary} /> : null}
    </Pressable>
  )
}
