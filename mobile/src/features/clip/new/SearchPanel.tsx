// Recherche de l'onglet « Nouveau » (avec « recherche et liens ») : sujet ou lien, thèmes, tendances par pays, filtres
// gardés sur le téléphone, vidéos qui ont déjà un projet. Même requête que le site (searchPlan).
import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { Pressable, ScrollView, View } from 'react-native'
import { useFocusEffect } from 'expo-router'
import { t } from '../../../lib/i18n'
import { Button, Chip, Divider, Field, Icon, Msg, Row, Sheet, Skeleton, Txt } from '../../../ui/kit'
import { space, useTheme } from '../../../ui/theme'
import { THEMES, looksLikeUrl, type JobSummary, type SearchItem } from '../../../core/clip.ts'
import {
  DEFAULT_FILTERS, REGION_LABEL, parseCurrent, parseFilters, searchPlan, videoKey, type Current, type Filters, type Region,
} from '../../../core/clip-jobs.ts'
import { clipError, listJobs, search, trending } from '../api'
import { loadPref, savePref } from '../prefs'
import { ResultRow } from './ResultRow'
import type { StartPick } from './StartSheet'

type Choice<K extends keyof Filters> = [Filters[K], string]
type ListKey = 'region' | 'lang' | 'sort' | 'duration' | 'upload'

function choices(k: ListKey, theme: boolean, trend: boolean): [string, string][] {
  switch (k) {
    case 'region': return (Object.keys(REGION_LABEL) as Region[]).map(r => [r, t(REGION_LABEL[r])])
    case 'lang': return ([['fr', t('Français')], ['world', t('Monde (anglais)')]] as Choice<'lang'>[])
    case 'sort': return ([['views', t('Plus vues')], ['relevance', t('Pertinence')], ['date', t('Plus récentes')]] as Choice<'sort'>[])
    case 'duration': return ([
      ['any', trend ? t('Plus de 4 min') : t('Toutes durées')], ['medium', t('4 à 20 min')], ['long', t('Plus de 20 min')],
      ['short', t('Moins de 4 min')],
    ] as Choice<'duration'>[])
    case 'upload': return ([
      ['any', theme ? t('Cette semaine') : t('Toutes dates')], ['today', t('Aujourd’hui')], ['week', t('Cette semaine')],
      ['month', t('Ce mois-ci')], ['year', t('Cette année')],
    ] as Choice<'upload'>[])
  }
}

const title = (k: ListKey): string =>
  ({ region: t('Pays'), lang: t('Langue'), sort: t('Tri'), duration: t('Durée'), upload: t('Date de mise en ligne') })[k]

export interface SearchPanelProps {
  /** Bouton d'import, placé sous les filtres. */
  upload: ReactNode
  /** Change quand l'onglet est tiré pour actualiser. */
  tick: number
  refreshing: boolean
  onPick(p: StartPick): void
  onOpenJob(id: string): void
}

export function SearchPanel({ upload, tick, refreshing, onPick, onOpenJob }: SearchPanelProps) {
  const { c } = useTheme()
  const [ready, setReady] = useState(false)
  const [q, setQ] = useState('')
  const [f, setF] = useState<Filters>({ ...DEFAULT_FILTERS })
  const [current, setCurrent] = useState<Current>({ theme: 'trend' })
  const [res, setRes] = useState<{ key: string; items: SearchItem[] | null; err: string } | null>(null)
  const [retry, setRetry] = useState(0)
  const [projects, setProjects] = useState<Map<string, JobSummary>>(new Map())
  const [open, setOpen] = useState<ListKey | null>(null)

  useEffect(() => {
    let alive = true
    Promise.all([loadPref('clip.filters', parseFilters), loadPref('clip.current', parseCurrent)]).then(([filters, cur]) => {
      if (!alive) return
      setF(filters); setCurrent(cur)
      if ('q' in cur) setQ(cur.q)
      setReady(true)
    })
    return () => { alive = false }
  }, [])
  useEffect(() => { if (ready) savePref('clip.filters', f) }, [f, ready])
  useEffect(() => { if (ready) savePref('clip.current', current) }, [current, ready])

  const loadProjects = useCallback(() => {
    listJobs()
      .then(r => setProjects(new Map(r.items.filter(j => j.url || j.video_id).map(j => [videoKey(j.url, j.video_id), j]))))
      .catch(() => {})
  }, [])
  // Un projet créé ou supprimé depuis une autre page : la marque des résultats suit au retour sur l'onglet.
  useFocusEffect(loadProjects)
  useEffect(() => { if (tick) loadProjects() }, [tick, loadProjects])

  // Résultats rangés sous la clé de leur requête : une requête plus récente rend les précédents périmés.
  const key = JSON.stringify([current, f, tick, retry])
  useEffect(() => {
    if (!ready) return
    let off = false
    const plan = searchPlan(current, f)
    const req = plan.kind === 'search' ? search(plan.query) : trending(plan.region, plan.category, plan.longOnly)
    req.then(r => { if (!off) setRes({ key, items: r.items, err: '' }) })
      .catch(e => { if (!off) setRes({ key, items: null, err: clipError(e) }) })
    return () => { off = true }
  }, [ready, current, f, key])
  const fresh = res?.key === key ? res : null
  const loading = !fresh
  const items = fresh?.items ?? null
  const err = fresh?.err ?? ''

  const text = q.trim()
  const isUrl = looksLikeUrl(text)
  const go = () => {
    if (!text) return
    if (isUrl) onPick({ url: text })
    else setCurrent({ q: text })
  }
  const setFilter = <K extends keyof Filters>(k: K, v: Filters[K]) => setF(prev => ({ ...prev, [k]: v }))
  const isTheme = 'theme' in current
  const isTrend = isTheme && current.theme === 'trend'
  const themeLabel = 'theme' in current ? t(THEMES.find(x => x.id === current.theme)?.label ?? '') : `« ${current.q} »`
  const info = isTrend
    ? t('{label} · vidéos populaires du moment ({country}), toutes licences : vérifiez-la avant de publier', { label: themeLabel, country: t(REGION_LABEL[f.region]) })
    : t('{label} · les plus vues', { label: themeLabel })
  const lists: ListKey[] = isTrend ? ['region', 'duration'] : isTheme ? ['lang', 'duration', 'upload'] : ['sort', 'duration', 'upload']
  const label = (k: ListKey) => choices(k, isTheme, isTrend).find(([v]) => v === f[k])?.[1] ?? ''

  return (
    <>
      <Row gap={space.sm} style={{ alignItems: 'flex-start' }}>
        <Field value={q} onChangeText={setQ} placeholder={t('Sujet ou lien d’une vidéo')} accessibilityLabel={t('Sujet ou lien d’une vidéo')}
          returnKeyType={isUrl ? 'go' : 'search'} onSubmitEditing={go} autoCapitalize="none" autoCorrect={false} style={{ flex: 1 }} />
        <Button kind="primary" title={isUrl ? t('Ouvrir') : t('Chercher')} onPress={go} disabled={!text || (loading && !isUrl)} />
      </Row>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} accessibilityLabel={t('Thèmes')}
        contentContainerStyle={{ gap: space.sm, paddingRight: space.lg }}>
        {THEMES.map(th => (
          <Chip key={th.id} label={t(th.label)} selected={'theme' in current && current.theme === th.id}
            onPress={() => { setQ(''); setCurrent({ theme: th.id }) }} />
        ))}
      </ScrollView>
      <Row gap={space.sm} wrap>
        {lists.map(k => <Chip key={k} icon="down" label={label(k)} onPress={() => setOpen(k)} />)}
        {!isTrend ? <Chip icon={f.cc ? 'check' : undefined} label={t('Creative Commons')} selected={f.cc} onPress={() => setFilter('cc', !f.cc)} /> : null}
      </Row>
      {upload}
      <Txt small muted>{info}</Txt>
      {err ? (
        <View style={{ gap: space.sm }}>
          <Msg kind="err">{err}</Msg>
          <Button small icon="refresh" title={t('Réessayer')} onPress={() => setRetry(n => n + 1)} style={{ alignSelf: 'flex-start' }} />
        </View>
      ) : null}
      {loading && !refreshing ? <Skeleton h={92} n={5} /> : null}
      {!loading && items ? (items.length ? (
        <View style={{ gap: space.md }} accessibilityLabel={t('Résultats')}>
          {items.map((it, i) => (
            <View key={it.id} style={{ gap: space.md }}>
              {i > 0 ? <Divider /> : null}
              <ResultRow item={it} job={projects.get(videoKey(it.url, it.id))} trend={isTrend}
                onPress={() => onPick({ url: it.url, item: it })} onOpenJob={onOpenJob} />
            </View>
          ))}
        </View>
      ) : (
        <Msg>{!isTrend && f.cc ? t('Aucun résultat en Creative Commons : retirez ce filtre ou élargissez la date.') : t('Aucun résultat.')}</Msg>
      )) : null}

      <Sheet visible={open != null} title={open ? title(open) : ''} onClose={() => setOpen(null)}>
        {open ? choices(open, isTheme, isTrend).map(([v, l]) => {
          const on = f[open] === v
          return (
            <Pressable key={v} accessibilityRole="radio" accessibilityState={{ selected: on }}
              onPress={() => { setFilter(open, v as Filters[typeof open]); setOpen(null) }}
              style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', minHeight: 48, opacity: pressed ? 0.6 : 1 })}>
              <Txt bold={on}>{l}</Txt>
              {on ? <Icon name="check" size={20} color={c.primary} /> : null}
            </Pressable>
          )
        }) : null}
      </Sheet>
    </>
  )
}
