// Planning : un jour à la fois (glisser à gauche / à droite pour changer de jour), bande des semaines qui glisse,
// recherche faite par le serveur, tirer pour actualiser. Passé : vidéos publiées (avec chiffres) ;
// futur : publications programmées. Comme cm/src/pages/Planning.tsx (vue Agenda).
import AsyncStorage from '@react-native-async-storage/async-storage'
import { Redirect, useFocusEffect, useLocalSearchParams, useRouter } from 'expo-router'
import * as Haptics from 'expo-haptics'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Pressable, RefreshControl, ScrollView, StyleSheet, View, useWindowDimensions, type NativeScrollEvent, type NativeSyntheticEvent, type ScrollViewInstance } from 'react-native'
import { GestureDetector, usePanGesture } from 'react-native-gesture-handler'
import Animated, { Easing, ReduceMotion, interpolate, useAnimatedStyle, useSharedValue, withSpring, withTiming } from 'react-native-reanimated'
import { scheduleOnRN } from 'react-native-worklets'
import { getCalendar, PLATFORM_LABEL, PLATFORMS, type Platform } from '../../lib/api'
import { short } from '../../lib/format'
import { useLoad, useRole, useSession } from '../../lib/session'
import { useChanged, useChangedOrMount } from '../../lib/hooks'
import { PlanningNudge } from '../../features/PlanningNudge'
import { AttentionBar } from '../../features/Attention'
import { ExampleWeek, useNoPostYet } from '../../features/ExampleWeek'
import { useNoAccount } from '../../features/steps'
import { Button, Chip, Delta, Empty, Msg, PlatformLogo, Row, SearchField, Skeleton, Txt } from '../../ui/kit'
import { List } from '../../ui/list'
import { radius, space, useTheme } from '../../ui/theme'
import {
  byDay, dayCount, dayKey, dayRows, filterByStatus, filterItems, fromKey, groupItems, groupOf, navPostIds, openTarget, periodSummary,
  searchRange, searchSections, shiftKey, weekKeys, weekRange, parseStatusFilter, STATUS_CHOICES, STATUS_CHOICE_LABEL,
  type PlanGroup, type StatusFilter,
} from '../../features/planning/calendar'
import { PlanRow } from '../../features/planning/ui'
import { ForecastBlock, useForecastShown } from '../../features/planning/Forecast'
import { usePlanMenu, type Notice } from '../../features/planning/PlanMenu'
import { allVideos, countKey } from '../../features/planning/menu'
import { saveNavList } from '../../features/planning/nav-store'
import { useLegalBannerInset } from '../../features/LegalBanner'
import { t, locale } from '../../lib/i18n'
import { FEATURES } from '../../lib/features'
import { assistantAvailable } from '../../lib/assistant'
import { appBar } from '../../lib/nav-logic'
import { useAppsOpening } from '../../features/apps/prefs'
import { launcherCurrentApp } from '../../core/apps.ts'

const STATUS_KEY = 'planning-status'
const RowGap = () => <View style={{ height: space.sm }} />

const longDay = (k: string) => fromKey(k).toLocaleDateString(locale(), { weekday: 'long', day: 'numeric', month: 'long' })

export default function Planning() {
  const { config } = useSession()
  useAppsOpening()
  // Community seul : sa barre n'a pas Planning, qui reste la route d'arrivée des onglets et renvoie à la Boîte.
  const bar = appBar(launcherCurrentApp('/', config?.apps, 'app'), { comments: FEATURES.comments, assistant: assistantAvailable })
  if (!bar.some(e => e.name === 'index')) return <Redirect href="/inbox" />
  return <PlanningScreen />
}

function PlanningScreen() {
  const bannerInset = useLegalBannerInset()   // bandeau des conditions : rien ne reste caché dessous
  const { c } = useTheme()
  const router = useRouter()
  const params = useLocalSearchParams<{ day?: string; flash?: string; t?: string }>()
  const { groups, accounts } = useSession()
  const { canEdit } = useRole()
  const noAccount = useNoAccount()
  const noPostYet = useNoPostYet()
  const today = dayKey(new Date())
  const [selected, setSelected] = useState(today)
  const [platforms, setPlatforms] = useState<Platform[]>([])
  // Filtre d'état à choix multiple (Échec, À finir dans l'app, Publié, Non publié ; aucun = tout), retenu sur l'appareil.
  const [status, setStatusState] = useState<StatusFilter[]>([])
  useEffect(() => {
    AsyncStorage.getItem(STATUS_KEY).then(v => setStatusState(parseStatusFilter(v))).catch(() => {})
  }, [])
  const setStatus = (v: StatusFilter[]) => { setStatusState(v); AsyncStorage.setItem(STATUS_KEY, v.join(',')).catch(() => {}) }
  const toggleStatus = (v: StatusFilter) => setStatus(status.includes(v) ? status.filter(x => x !== v) : STATUS_CHOICES.filter(x => x === v || status.includes(x)))
  const [flash, setFlash] = useState<string | null>(null)
  // Retour de « Nouvelle publication » : le jour programmé et un message.
  const paramsChanged = useChangedOrMount(params.day, params.flash, params.t)
  if (paramsChanged) {
    if (params.day && /^\d{4}-\d{2}-\d{2}$/.test(params.day)) setSelected(params.day)
    if (params.flash) setFlash(params.flash)
  }
  useEffect(() => { if (!flash) return; const t = setTimeout(() => setFlash(null), 6000); return () => clearTimeout(t) }, [flash])
  // Résultat d'une action du menu des cartes (déjà traduit).
  const [notice, setNotice] = useState<Notice | null>(null)
  useEffect(() => { if (!notice) return; const x = setTimeout(() => setNotice(null), 6000); return () => clearTimeout(x) }, [notice])

  // Semaine du jour choisi (la bande des 7 jours a ses points).
  const week = useMemo(() => weekKeys(selected), [selected])
  const weekStart = week[0]
  // Bouton « Prévisions » (KPI prédictifs sous chaque publication) : éteint par défaut, retenu sur l'appareil.
  const [showFc, setShowFc] = useForecastShown()
  const cal = useLoad(s => { const [a, b] = weekRange(weekStart); return getCalendar(s, a, b, undefined, showFc) }, [weekStart, showFc], 'planning-week')

  // Recherche (titre, légende) faite par le serveur, sur environ un an en arrière et six mois devant.
  const [input, setInput] = useState('')
  const [search, setSearch] = useState('')
  useEffect(() => { const t = setTimeout(() => setSearch(input.trim()), 300); return () => clearTimeout(t) }, [input])
  const found = useLoad(s => { if (!search) return Promise.resolve(null); const [a, b] = searchRange(); return getCalendar(s, a, b, search, showFc) }, [search, showFc], 'planning-search')

  // Retour sur l'onglet (fiche modifiée, publication programmée) : relu sans bloquer l'affichage.
  const first = useRef(true)
  useFocusEffect(useCallback(() => {
    if (first.current) { first.current = false; return }
    cal.reload()
  }, [])) // eslint-disable-line react-hooks/exhaustive-deps -- rappel créé une fois : cal.reload, neuve à chaque rendu, n'appelle que le setState stable de useLoad

  const [pulling, setPulling] = useState(false)
  const loadingChanged = useChanged(cal.loading, found.loading)
  if (loadingChanged && !cal.loading && !found.loading) setPulling(false)
  const refresh = () => { setPulling(true); cal.reload(); if (search) found.reload() }

  const items = useMemo(() => filterItems(cal.data?.items || [], platforms, 'all'), [cal.data, platforms])
  // Le filtre d'état garde les publications entières (une plateforme qui correspond suffit) ; le résumé de la semaine reste complet.
  const shown = useMemo(() => filterByStatus(items, status), [items, status])
  const days = useMemo(() => byDay(shown), [shown])
  const stats = useMemo(() => new Map((cal.data?.days || []).map(d => [d.day, d])), [cal.data])
  const dayGroups = useMemo(() => groupItems(days.get(selected) || []), [days, selected])
  const results = useMemo(() => (search && found.data ? searchSections(filterByStatus(filterItems(found.data.items, platforms, 'all'), status)) : []), [search, found.data, platforms, status])
  const summary = useMemo(() => periodSummary(items), [items])
  const weekFollowers = (cal.data?.days || []).reduce((s, d) => s + (d.followers_delta || 0), 0)

  // Un glissé commencé sur la bande des semaines fait défiler les semaines, pas les jours.
  const onStrip = useRef(false)
  const goDay = (n: number) => { Haptics.selectionAsync().catch(() => {}); setSelected(k => shiftKey(k, n)) }
  // Changement de jour en glissant : les publications du jour tournent comme la face d'un octogone
  // (elles suivent le doigt, la face part de côté, la suivante arrive en tournant).
  const { width } = useWindowDimensions()
  const turn = useSharedValue(0)                                 // -1 … 1 : une face (45°)
  const radiusX = (Math.min(width, 820) / 2) / Math.tan(Math.PI / 8) // distance du centre de l'octogone
  const face = useAnimatedStyle(() => {
    const v = turn.get()
    const steps = [-1, -0.5, 0, 0.5, 1]
    return {
      opacity: interpolate(v, [-1, 0, 1], [0.35, 1, 0.35]),
      transform: [
        { perspective: 1400 },
        { translateX: interpolate(v, steps, steps.map(t => radiusX * Math.sin(t * Math.PI / 4))) },
        { rotateY: `${interpolate(v, [-1, 1], [-45, 45])}deg` },
      ],
    }
  })
  const after = (dir: -1 | 1) => {
    goDay(dir < 0 ? 1 : -1)
    turn.set(-dir)
    turn.set(withSpring(0, { damping: 18, stiffness: 180, mass: 0.8, reduceMotion: ReduceMotion.Never }))
  }
  const spin = (dir: -1 | 1) => {
    turn.set(withTiming(dir, { duration: 170, easing: Easing.in(Easing.quad), reduceMotion: ReduceMotion.Never }, () => scheduleOnRN(after, dir)))
  }
  const pan = usePanGesture({
    activeOffsetX: [-24, 24], failOffsetY: [-14, 14], runOnJS: true,
    onUpdate: e => { if (!onStrip.current) turn.set(Math.max(-1, Math.min(1, e.translationX / (width * 0.9)))) },
    onDeactivate: e => {
      if (!e.canceled && !onStrip.current && Math.abs(e.translationX) > 60) spin(e.translationX < 0 ? -1 : 1)
      else turn.set(withSpring(0, { damping: 18, stiffness: 200, mass: 1, reduceMotion: ReduceMotion.Never }))
    },
    onFinalize: () => { onStrip.current = false },
  })
  // La fiche d'une publication garde la liste affichée (jour ou recherche) pour passer à la voisine.
  const open = (g: PlanGroup) => {
    const t = openTarget(g)
    if (!t) return
    if (t.pathname === '/video/[id]') { router.push({ pathname: t.pathname, params: { id: t.id } }); return }
    const nav = saveNavList(navPostIds(search ? results.flatMap(s => s.groups) : dayGroups))
    router.push({ pathname: t.pathname, params: { id: t.id, nav } })
  }
  // Menu des cartes (appui long) : Ouvrir, Publier maintenant, Marquer comme publiée, Supprimer.
  const menu = usePlanMenu({ onOpen: open, onNotice: n => { setFlash(null); setNotice(n) }, onChanged: () => { cal.reload(); if (search) found.reload() } })
  // Filtre par réseau : seulement si au moins 2 types de réseaux sont connectés.
  const connected = useMemo(() => PLATFORMS.filter(p => accounts.some(a => a.platform === p)), [accounts])
  const connectedChanged = useChanged(connected)
  if (connectedChanged) setPlatforms(ps => ps.filter(p => connected.includes(p)))
  const togglePlatform = (p: Platform) => setPlatforms(ps => (ps.includes(p) ? ps.filter(x => x !== p) : [...ps, p]))

  const rows = dayRows({ groups: dayGroups, search: search ? results : null })
  const isPast = selected < today
  const dayStats = stats.get(selected)
  const title = selected === today ? t('Aujourd’hui {date}', { date: fromKey(selected).toLocaleDateString(locale(), { day: 'numeric', month: 'short' }) })
    : fromKey(selected).toLocaleDateString(locale(), { weekday: 'long', day: 'numeric', month: 'short' }).replace(/^./, x => x.toUpperCase())

  const header = (
    <View style={{ gap: space.md, paddingBottom: space.sm }}>
      {notice ? <Msg kind={notice.kind === 'ok' ? 'ok' : 'err'}>{notice.text}</Msg> : null}
      {flash ? (
        <Msg kind="ok">{t(flash)}{canEdit ? <Txt bold color={c.primary} onPress={() => router.push('/new')}>{'  '}{t('Planifier la suivante →')}</Txt> : null}</Msg>
      ) : null}
      {!search ? <AttentionBar /> : null}
      {!search ? <PlanningNudge /> : null}
      <SearchField value={input} onChangeText={setInput} placeholder={t('Rechercher (titre, légende)')} />
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 8 }} accessibilityLabel={t('Afficher')}>
        <Chip label={t('Tout')} selected={!status.length} onPress={() => setStatus([])} />
        {STATUS_CHOICES.map(x => <Chip key={x} label={t(STATUS_CHOICE_LABEL[x])} selected={status.includes(x)} onPress={() => toggleStatus(x)} />)}
      </ScrollView>
      {connected.length > 1 ? (
        <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 8 }} accessibilityLabel={t('Réseaux')}>
          {connected.map(p => (
            <Chip key={p} label={PLATFORM_LABEL[p]} selected={platforms.includes(p)} onPress={() => togglePlatform(p)}
              left={<PlatformLogo platform={p} size={14} />} />
          ))}
        </ScrollView>
      ) : null}
      {!search ? (
        <>
          <WeekStrip touchRef={onStrip} selected={selected} today={today} count={k => dayCount(groupItems(days.get(k) || []), allVideos)}
            onSelect={k => { Haptics.selectionAsync().catch(() => {}); setSelected(k) }} />
          <Row style={{ justifyContent: 'space-between' }}>
            <View style={{ flex: 1, gap: 2 }}>
              <Txt bold size={18} accessibilityRole="header">{title}</Txt>
              <Row gap={10} wrap>
                <Txt small muted>{dayGroups.length ? t(countKey(dayGroups.length, allVideos(dayGroups)), { n: dayGroups.length }) : isPast ? t('Aucune publication') : t('Rien de prévu')}</Txt>
                {dayStats?.followers_delta ? <Row gap={4}><Delta value={dayStats.followers_delta} /><Txt small muted>{t('abonnés')}</Txt></Row> : null}
              </Row>
            </View>
            <Row gap={4}>
              {selected !== today ? <Button small kind="ghost" icon="calendar" title={t('Aujourd’hui')} onPress={() => setSelected(today)} /> : null}
              <Chip label={t('Prévisions')} icon="trend" selected={showFc}
                onPress={() => { Haptics.selectionAsync().catch(() => {}); setShowFc(!showFc) }} />
            </Row>
          </Row>
          {cal.data ? (
            <Txt small muted>
              {summary.done > 1 ? t('Semaine : {n} publiées', { n: summary.done }) : t('Semaine : {n} publiée', { n: summary.done })}
              {summary.views ? ` · ${t('{n} vues', { n: short(summary.views) })}` : ''}
              {weekFollowers ? ` · ${t('{n} abonnés', { n: `${weekFollowers > 0 ? '+' : ''}${short(weekFollowers)}` })}` : ''}
              {' · '}{summary.planned > 1 ? t('{n} programmées', { n: summary.planned }) : t('{n} programmée', { n: summary.planned })}
            </Txt>
          ) : null}
        </>
      ) : (
        <Txt small muted accessibilityRole="text">
          {found.data ? (results.length
            ? (allVideos(results.flatMap(s => s.groups))
              ? t('{n} vidéo(s) pour « {search} »', { n: results.reduce((n, s) => n + s.groups.length, 0), search })
              : t('{n} publication(s) pour « {search} »', { n: results.reduce((n, s) => n + s.groups.length, 0), search }))
            : t('Aucune vidéo pour « {search} »', { search })) : t('Recherche…')}
        </Txt>
      )}
      {cal.error && !search ? <Msg kind="err">{cal.error}</Msg> : null}
      {found.error && search ? <Msg kind="err">{found.error}</Msg> : null}
    </View>
  )

  const empty = search
    ? (found.loading && !found.data ? <View style={{ gap: space.sm }}><Skeleton h={72} n={3} /></View> : undefined)
    : !cal.data && cal.loading ? <View style={{ gap: space.sm }}><Skeleton h={72} n={3} /></View>
    : noAccount ? (
      <Empty title={t('Connectez votre premier compte')} icon="calendar"
        action={<Button kind="primary" icon="plus" title={t('Connecter un compte')} onPress={() => router.push('/accounts')} />}>
        {t('Le planning rassemble ce qui est publié sur vos comptes TikTok, YouTube, Instagram, Threads et Facebook, et ce qui va partir. Connectez un compte pour le remplir.')}
      </Empty>
    )
    : !isPast && canEdit && noPostYet && summary.planned + summary.done === 0 ? <ExampleWeek canEdit={canEdit} />
    : status.length ? (
      <Empty title={t('Rien pour ce filtre ce jour-là')} icon="calendar" action={<Button title={t('Tout afficher')} onPress={() => setStatus([])} />} />
    ) : (
      <Animated.View style={[{ flex: 1, minHeight: 260, justifyContent: 'center', borderRadius: radius.lg, borderWidth: 1.5, borderStyle: 'dashed', borderColor: c.borderStrong }, face]}>
      <Empty bare title={isPast ? t('Aucune publication ce jour-là') : t('Rien de prévu ce jour-là')} icon="calendar"
        action={!isPast && canEdit ? <Button kind="primary" icon="plus" title={t('Planifier une vidéo')} onPress={() => router.push('/new')} /> : undefined}>
        {isPast ? t('Les vidéos publiées sur vos comptes apparaissent ici après le relevé des chiffres.') : t('Planifiez une vidéo : elle partira toute seule à l’heure choisie, sur chaque compte.')}
      </Empty>
      </Animated.View>
    )

  return (
    <GestureDetector gesture={pan}>
      <View style={{ flex: 1, backgroundColor: c.bg }}>
        <List
          data={rows}
          keyExtractor={r => (r.type === 'head' ? `h-${r.day}` : r.g.key)}
          getItemType={r => r.type}
          renderItem={({ item: r }) => r.type === 'head'
            ? <Txt bold size={15} style={{ marginTop: space.sm }} accessibilityRole="header">
                {fromKey(r.day).toLocaleDateString(locale(), { weekday: 'long', day: 'numeric', month: 'short', year: 'numeric' }).replace(/^./, x => x.toUpperCase())}
              </Txt>
            : search ? <PlanEntry g={r.g} forecast={showFc} group={groupOf(r.g.items, groups)} onPress={() => open(r.g)} onMenu={menu.menuFor(r.g)} />
            : <Animated.View style={face}><PlanEntry g={r.g} forecast={showFc} group={groupOf(r.g.items, groups)} onPress={() => open(r.g)} onMenu={menu.menuFor(r.g)} /></Animated.View>}
          ListHeaderComponent={header}
          ListEmptyComponent={empty}
          ItemSeparatorComponent={RowGap}
          contentContainerStyle={{ flexGrow: 1, padding: space.lg, paddingBottom: 48 + bannerInset, width: '100%', maxWidth: 820, alignSelf: 'center' }}
          keyboardShouldPersistTaps="handled"
          keyboardDismissMode="on-drag"
          refreshControl={<RefreshControl refreshing={pulling} onRefresh={refresh} tintColor={c.muted} />}
          style={StyleSheet.absoluteFill}
        />
        {menu.sheet}
      </View>
    </GestureDetector>
  )
}


/** Une ligne du planning, avec ses prévisions dessous quand le bouton « Prévisions » est allumé. */
function PlanEntry({ g, forecast, ...rest }: Parameters<typeof PlanRow>[0] & { forecast: boolean }) {
  if (!forecast) return <PlanRow g={g} {...rest} />
  return <View style={{ gap: 0 }}><PlanRow g={g} {...rest} /><ForecastBlock items={g.items} /></View>
}

/** Bande des jours : une page par semaine, qui glisse et se cale (comme un carrousel de photos). */
function WeekStrip({ touchRef, selected, today, count, onSelect }: {
  touchRef: { current: boolean }; selected: string; today: string
  /** Cartes du jour ; `videos` : rien que des vidéos (« {n} vidéos »), sinon « {n} publications ». */
  count: (k: string) => { n: number; videos: boolean }; onSelect: (k: string) => void
}) {
  const { c } = useTheme()
  const { width: win } = useWindowDimensions()
  const [w, setW] = useState(Math.min(win, 820) - space.lg * 2)
  const ref = useRef<ScrollViewInstance>(null)
  const start = weekKeys(selected)[0]
  // Trois pages : semaine d'avant, semaine choisie, semaine d'après. On revient au centre après chaque glissé.
  const pages = [shiftKey(start, -7), start, shiftKey(start, 7)]
  useEffect(() => { ref.current?.scrollTo({ x: w, animated: false }) }, [start, w])
  const onEnd = (e: NativeSyntheticEvent<NativeScrollEvent>) => {
    const i = Math.round(e.nativeEvent.contentOffset.x / w)
    if (i === 1) return
    const day = (new Date(fromKey(selected)).getDay() + 6) % 7
    onSelect(shiftKey(pages[i], day))
  }
  return (
    <View onLayout={e => setW(e.nativeEvent.layout.width)} accessibilityLabel={t('Jours de la semaine')}
      onTouchStart={() => { touchRef.current = true }}>
      <ScrollView ref={ref} horizontal pagingEnabled showsHorizontalScrollIndicator={false} decelerationRate="fast"
        contentOffset={{ x: w, y: 0 }} onMomentumScrollEnd={onEnd}>
        {pages.map(p => (
          <View key={p} style={{ width: w, flexDirection: 'row', gap: 4 }}>
            {weekKeys(p).map(k => {
              const d = fromKey(k), on = k === selected, { n, videos } = count(k)
              return (
                <Pressable key={k} onPress={() => onSelect(k)} accessibilityRole="button" accessibilityState={{ selected: on }}
                  accessibilityLabel={`${longDay(k)}, ${n ? t(countKey(n, videos), { n }) : t('rien')}${k === today ? `, ${t('aujourd’hui')}` : ''}`}
                  style={{ flex: 1, minHeight: 58, borderRadius: radius.sm, alignItems: 'center', justifyContent: 'center', gap: 1,
                    backgroundColor: on ? c.ink : 'transparent', borderWidth: k === today && !on ? 1.5 : 0, borderColor: c.primary }}>
                  <Txt size={12} color={on ? c.onInk : c.muted}>{d.toLocaleDateString(locale(), { weekday: 'short' })
.replace('.', '')}</Txt>
                  <Txt bold size={17} color={on ? c.onInk : c.text}>{d.getDate()}</Txt>
                  <View style={{ width: 5, height: 5, borderRadius: 3, backgroundColor: n ? (on ? c.onInk : c.primary) : 'transparent' }} />
                </Pressable>
              )
            })}
          </View>
        ))}
      </ScrollView>
    </View>
  )
}
