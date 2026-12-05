// Stats, dans l'ordre de lecture : un résumé en une phrase et 3 chiffres (vues comparées à la période d'avant), les
// alertes, « À retenir », l'audience (courbe), ce qui marche (vidéos, réseaux, meilleurs moments), la fiabilité des
// publications, puis le détail par groupe (dès 2 groupes) ou par compte. Calculs et ordre communs avec le site
// (core/stats.ts, copie de shared/cm-core) ; recherche et tri des comptes et groupes par l'API.
import { useRouter } from 'expo-router'
import { useMemo, useState, type ReactNode } from 'react'
import { Pressable, ScrollView, View } from 'react-native'
import {
  getAccounts, getOverview, getStats, getVideos, syncAccount, PLATFORM_LABEL,
  type Account, type AccountStats, type GroupStats, type Metric, type Platform, type PlatformStats,
} from '../../lib/api'
import { METRIC_LABEL, num, pct, short, signed } from '../../lib/format'
import { useLoad, useSession } from '../../lib/session'
import {
  Avatar, Button, Card, Chip, Delta, Divider, Empty, Icon, Msg, PlatformLogo, Row, Screen, SearchField, Seg, Skeleton, Txt,
  type IconName,
} from '../../ui/kit'
import { radius, space, useTheme } from '../../ui/theme'
import { Heatmap } from '../../features/insights/Heatmap'
import { useListState } from '../../features/insights/hooks'
import { accountState, postsKey, providesMetric, share, viewsCount, viewsWord } from '../../features/insights/logic'
import { ChipRow, Metrics, SectionHead, SortChips, Thumb } from '../../features/insights/parts'
import { ViewsChart } from '../../features/insights/ViewsChart'
import { t, locale } from '../../lib/i18n'
import { GroupAvatar } from '../../ui/GroupAvatar'
import { isOAuth, isPlatform } from '../../lib/platforms'
import {
  BREAKDOWN_PAGE, breakdownMode, gainsByPlatform, insights, overviewDays, periodText, slotGrid, splitIdle, splitPeriods, sumGained,
  trend, trendText, type Insight, type Tr,
} from '../../core/stats.ts'

/** Compte né d'un formulaire de Chapote (émission de podcast) : ses chiffres ne viennent d'aucune API extérieure. */
const byForm = (p: string) => isPlatform(p) && !isOAuth(p)

const videosText = (n: number) => (n > 1 ? t('{n} vidéos', { n }) : t('{n} vidéo', { n }))
/** Publications d'une plateforme (épisodes d'un podcast). */
const postsText = (p: string, n: number) => t(postsKey(p, n), { n })
/** Engagement seulement là où la plateforme donne des interactions (pas d'un podcast, qui n'a que des écoutes). */
const hasEngagement = (p: string) => providesMetric(p, 'likes')

const tr: Tr = (k, v) => t(k, v)
const INSIGHT_ICON: Record<Insight['kind'], IconName> = { best_video: 'star', best_slot: 'clock', platform_share: 'trend', grower: 'trend', idle: 'info' }

type AccSort = 'views' | 'posts' | 'engagement_rate' | 'followers' | 'followers_delta' | 'likes' | 'name'
const ACC_SORTS: [AccSort, string][] = [['views', 'Vues'], ['followers', 'Abonnés'], ['followers_delta', 'Abonnés gagnés'],
  ['engagement_rate', 'Engagement'], ['posts', 'Vidéos'], ['likes', 'J’aime'], ['name', 'Nom']]
type TopSort = 'views' | 'engagement' | 'likes' | 'comments' | 'shares'
const TOP_SORTS: [TopSort, string][] = [['views', 'Les plus vues'], ['engagement', 'Plus d’interactions'], ['likes', 'Plus de j’aime'],
  ['comments', 'Plus commentées'], ['shares', 'Plus partagées']]

/** Un chiffre dans une rangée (pas de carte vide autour). */
function Figure({ label, value, sub }: { label: string; value: string; sub?: ReactNode }) {
  return (
    <View style={{ flex: 1, minWidth: 0, gap: 2 }} accessible accessibilityLabel={t('{label} : {value}', { label, value })}>
      <Txt size={22} bold numberOfLines={1}>{value}</Txt>
      <Txt small muted numberOfLines={1}>{label}</Txt>
      {typeof sub === 'string' ? <Txt size={12} muted numberOfLines={1}>{sub}</Txt> : sub}
    </View>
  )
}

/** Une ligne par réseau : part des vues (barre, « écoutes » d'un podcast), abonnés gagnés, engagement. */
function PlatformLine({ p, totalViews }: { p: PlatformStats; totalViews: number | null }) {
  const { c } = useTheme()
  const part = share(p.views, totalViews)
  return (
    <View style={{ gap: 6, paddingVertical: space.sm }} accessible
      accessibilityLabel={`${PLATFORM_LABEL[p.platform]} : ${t(viewsCount(p.platform), { n: short(p.views) })}${totalViews ? `, ${t('{n} % du total', { n: part })}` : ''}, ${postsText(p.platform, p.posts)}${hasEngagement(p.platform) ? `, ${t('engagement {rate}', { rate: pct(p.engagement_rate) })}` : ''}`}>
      <Row gap={space.sm}>
        <PlatformLogo platform={p.platform} size={22} />
        <Txt bold style={{ flex: 1 }} numberOfLines={1}>{PLATFORM_LABEL[p.platform]}</Txt>
        <Txt bold>{short(p.views)}</Txt><Txt small muted>{t(viewsWord(p.platform))}</Txt>
      </Row>
      {totalViews ? (
        <View style={{ height: 6, borderRadius: 3, backgroundColor: c.surface2, overflow: 'hidden' }}>
          <View style={{ width: `${part}%`, height: 6, backgroundColor: c[p.platform] }} />
        </View>
      ) : null}
      <Txt small muted numberOfLines={1}>
        {postsText(p.platform, p.posts)}{hasEngagement(p.platform) ? ` · ${t('{rate} d’engagement', { rate: pct(p.engagement_rate) })}` : ''}{p.followers_delta != null ? ` · ${t('{n} abonnés', { n: signed(p.followers_delta) })}` : ''}
      </Txt>
    </View>
  )
}

function AccountRow({ a, state }: { a: AccountStats; state?: Account }) {
  const { c } = useTheme()
  const st = state ? accountState(state) : null
  const tone = st ? { ok: c.ok, warn: c.warn, danger: c.danger, muted: c.muted }[st.tone] : c.muted
  // Une émission de podcast n'a pas d'abonnés : pas de colonne.
  const followers = providesMetric(a.platform, 'followers')
  return (
    <View accessible accessibilityLabel={`${a.name || PLATFORM_LABEL[a.platform]}${st ? `, ${t(st.label)}` : ''}. ${t(viewsCount(a.platform), { n: short(a.views) })}, ${postsText(a.platform, a.posts)}${hasEngagement(a.platform) ? `, ${t('engagement {rate}', { rate: pct(a.engagement_rate) })}` : ''}.${followers ? ` ${a.stats_available ? t('{n} abonnés', { n: short(a.followers) }) : t('abonnés non fournis')}${a.followers_delta != null ? `, ${signed(a.followers_delta)}` : ''}.` : ''}`}
      style={{ flexDirection: 'row', alignItems: 'center', gap: space.md, paddingVertical: space.md }}>
      <Avatar src={a.avatar_url} name={a.name} platform={a.platform} />
      <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
        <Txt bold numberOfLines={1}>{a.name || PLATFORM_LABEL[a.platform]}</Txt>
        {st && st.tone !== 'ok' ? <Txt small color={tone}>{t(st.label)}</Txt> : null}
        <Txt small muted numberOfLines={1}>{t(viewsCount(a.platform), { n: short(a.views) })} · {postsText(a.platform, a.posts)}{hasEngagement(a.platform) ? ` · ${pct(a.engagement_rate)}` : ''}</Txt>
      </View>
      {followers ? (
        <View style={{ alignItems: 'flex-end' }}>
          <Txt bold>{a.stats_available ? short(a.followers) : '—'}</Txt>
          {a.followers_delta != null ? <Delta value={a.followers_delta} /> : <Txt small muted>{t('abonnés')}</Txt>}
        </View>
      ) : null}
    </View>
  )
}

function GroupRow({ g, onPress }: { g: GroupStats; onPress: () => void }) {
  const { groups } = useSession()
  return (
    <Pressable onPress={onPress} accessibilityRole="button"
      accessibilityLabel={`${g.name}. ${g.accounts > 1 ? t('{n} comptes', { n: g.accounts }) : t('{n} compte', { n: g.accounts })}, ${t('{n} vues', { n: short(g.views) })}, ${videosText(g.posts)}. ${t('{n} abonnés', { n: short(g.followers) })}${g.followers_delta != null ? `, ${signed(g.followers_delta)}` : ''}.`}
      style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: space.md, paddingVertical: space.md, opacity: pressed ? 0.6 : 1 })}>
      <GroupAvatar group={{ name: g.name, color: g.color, avatar_url: g.avatar_url, accounts: groups.find(x => x.id === g.id)?.accounts }} size={36} />
      <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
        <Txt bold numberOfLines={1}>{g.name}</Txt>
        <Row gap={4}>
          <Txt small muted>{g.accounts > 1 ? t('{n} comptes', { n: g.accounts }) : t('{n} compte', { n: g.accounts })} ·</Txt>
          {g.platforms.map(p => <PlatformLogo key={p} platform={p} size={12} />)}
        </Row>
        <Txt small muted numberOfLines={1}>{t('{n} vues', { n: short(g.views) })} · {videosText(g.posts)} · {pct(g.engagement_rate)}</Txt>
      </View>
      <View style={{ alignItems: 'flex-end' }}>
        <Txt bold>{short(g.followers)}</Txt>
        {g.followers_delta != null ? <Delta value={g.followers_delta} /> : <Txt small muted>{t('abonnés')}</Txt>}
      </View>
    </Pressable>
  )
}

export default function Stats() {
  const { c } = useTheme()
  const router = useRouter()
  const { scope, group, setGroup, groups } = useSession()
  const [days, setDays] = useState(30)
  const [metric, setMetric] = useState<'views' | 'followers'>('views')
  const [topSort, setTopSort] = useState<TopSort>('views')
  const acc = useListState<AccSort>('views', s => (s === 'name' ? 'asc' : 'desc'))
  // 2 périodes quand elles tiennent dans un an : la seconde pour la courbe, la première pour comparer les vues.
  const ovDays = overviewDays(days)
  const ov = useLoad(s => getOverview(s, ovDays), [ovDays], 'stats-overview')
  const st = useLoad(s => getStats(s, days, { q: acc.q || undefined, sort: acc.sort, order: acc.order }), [days, acc.q, acc.sort, acc.order], 'stats-detailed')
  const top = useLoad(s => getVideos(s, { sort: topSort, days, limit: 12 }), [topSort, days], 'stats-top')
  const best = useLoad(s => getVideos(s, { sort: 'views', days, limit: 1 }), [days], 'stats-best')
  const [syncing, setSyncing] = useState<string | null>(null)
  const [syncMsg, setSyncMsg] = useState('')
  const o = ov.data, d = st.data
  const { current: series, previous } = useMemo(() => splitPeriods(o?.series || [], days), [o, days])
  const { gains, total: gainedTotal } = useMemo(() => gainsByPlatform(series), [series])
  const viewsNow = sumGained(series, 'views_gained', true)
  const viewsTrend = trend(viewsNow, previous ? sumGained(previous, 'views_gained') : null)
  const slots = useMemo(() => slotGrid(d?.posts || []), [d])

  // Relit chaque compte affiché (Instagram : tous les Reels, une fois par heure et par compte).
  const syncAll = async () => {
    setSyncMsg('')
    try {
      const list = await getAccounts(scope)
      let ok = 0, later = 0
      for (let i = 0; i < list.length; i++) {
        setSyncing(`${i + 1}/${list.length}`)
        try { await syncAccount(list[i].org_id ?? scope.org, list[i]); ok++ } catch { later++ }
      }
      const head = ok > 1 ? t('{n} comptes actualisés', { n: ok }) : t('{n} compte actualisé', { n: ok })
      const rest = later ? ` · ${later > 1 ? t('{n} déjà actualisés il y a peu', { n: later }) : t('{n} déjà actualisé il y a peu', { n: later })}` : ''
      setSyncMsg(`${head}${rest}.`)
    } catch (e) { setSyncMsg((e as Error)?.message || t('Erreur')) }
    setSyncing(null)
    ov.reload(); st.reload(); top.reload()
  }
  const reloadAll = () => { ov.reload(); st.reload(); top.reload(); best.reload() }
  const states = new Map((o?.accounts || []).map(a => [`${a.platform}:${a.id}`, a]))
  const reconnect = (o?.accounts || []).filter(a => a.needs_reconnect).length
  const noAccount = (o && o.totals.accounts === 0) || (d && d.totals.accounts === 0 && !acc.q)

  const [allAccounts, setAllAccounts] = useState(false)
  const [showIdle, setShowIdle] = useState(false)
  const [byPref, setBy] = useState<'groups' | 'accounts' | null>(null)
  const statGroups = d?.groups || []
  const by = breakdownMode(acc.q ? Math.max(statGroups.length, groups.length) : statGroups.length, byPref)
  const hasGroups = by === 'groups' || breakdownMode(statGroups.length, null) === 'groups'
  const posted = d?.totals.posts ?? 0
  const sentence = d ? periodText(tr, short, days, { posts: d.totals.posts, views: viewsNow ?? d.totals.views, followers_delta: d.totals.followers_delta },
    d.platforms.filter(p => p.posts > 0).length) : null
  const notes = d ? insights(tr, short, num, { days, top: best.data?.[0], slots, gains, gainedTotal, accounts: d.accounts,
    platformLabel: p => PLATFORM_LABEL[p] }, locale()) : []
  const openInsight = (to?: string) => {
    if (to === 'planning') router.push('/')
    else if (to?.startsWith('video:')) router.push(`/video/${to.slice(6)}`)
  }

  return (
    <Screen onRefresh={reloadAll} refreshing={(ov.loading && !!o) || (st.loading && !!d)}>
      <Txt size={26} bold accessibilityRole="header">{t('Statistiques')}</Txt>
      <Seg label={t('Période')} value={days} onChange={setDays} options={[[7, t('7 j')], [30, t('30 j')], [90, t('90 j')], [365, t('1 an')]]} />
      {ov.error ? <Msg kind="err">{ov.error}</Msg> : null}
      {st.error ? <Msg kind="err">{st.error}</Msg> : null}
      {!o && !d && (ov.loading || st.loading) ? <View style={{ gap: space.md }}><Skeleton h={120} /><Skeleton h={220} /><Skeleton h={160} /></View> : null}

      {noAccount ? (
        <Empty title={group ? t('Aucun compte dans ce groupe') : t('Connectez votre premier compte')} icon="users"
          action={<Button kind="primary" title={group ? t('Gérer les comptes') : t('Connecter un compte')} onPress={() => router.push('/accounts')} />}>
          {group ? t('Ajoutez des comptes à ce groupe depuis Comptes.') : t('TikTok, YouTube, Instagram, Threads ou Facebook : vos chiffres apparaîtront ici.')}
        </Empty>
      ) : (
        <>
          {/* 1. Le résumé : une phrase et les trois chiffres qui comptent. */}
          {d ? (
            <Card style={{ gap: space.md }}>
              <Txt bold size={17} accessibilityRole="header">{sentence}</Txt>
              <Row gap={space.md} style={{ alignItems: 'flex-start' }}>
                <Figure label={t('vues')} value={short(viewsNow ?? d.totals.views ?? o?.totals.views)}
                  sub={viewsTrend != null
                    ? <Txt size={12} bold color={viewsTrend > 0.005 ? c.ok : viewsTrend < -0.005 ? c.danger : c.muted} numberOfLines={1}>{t('{p} vs période d’avant', { p: trendText(viewsTrend, locale()) })}</Txt>
                    : d.totals.avg_views != null && posted ? t('{n} par vidéo', { n: short(d.totals.avg_views) }) : undefined} />
                <Figure label={t('abonnés')} value={short(d.totals.followers ?? o?.totals.followers)}
                  sub={d.totals.followers_delta != null ? <Row gap={4}><Delta value={d.totals.followers_delta} /></Row> : undefined} />
                <Figure label={t('engagement')} value={pct(d.totals.engagement_rate)} />
              </Row>
            </Card>
          ) : null}
          {o && o.totals.failed_recent > 0 ? (
            <Pressable onPress={() => router.push('/')} accessibilityRole="link">
              <Msg kind="err">{o.totals.failed_recent > 1 ? t('{n} publications en échec ces 7 derniers jours. Voir le planning.', { n: o.totals.failed_recent }) : t('{n} publication en échec ces 7 derniers jours. Voir le planning.', { n: o.totals.failed_recent })}</Msg>
            </Pressable>
          ) : null}
          {reconnect ? (
            <Pressable onPress={() => router.push('/accounts')} accessibilityRole="link">
              <Msg kind="warn">{reconnect > 1 ? t('{n} comptes à reconnecter. Ouvrir Comptes.', { n: reconnect }) : t('{n} compte à reconnecter. Ouvrir Comptes.', { n: reconnect })}</Msg>
            </Pressable>
          ) : null}

          {d && !posted ? (
            <Empty title={t('Vos chiffres arrivent avec la première vidéo')} icon="chart"
              action={<Button kind="primary" icon="plus" title={t('Planifier une vidéo')} onPress={() => router.push('/new')} />}>
              {t('Ici : les vidéos qui marchent, la part de chaque réseau, les meilleurs moments pour publier. Les chiffres arrivent quelques heures après la publication.')}
            </Empty>
          ) : null}

          {/* 1 bis. À retenir : ce que disent les chiffres (règles communes avec le site). */}
          {notes.length ? (
            <Card style={{ gap: space.sm }}>
              <Txt size={18} bold accessibilityRole="header">{t('À retenir')}</Txt>
              {notes.map(n => (
                <Pressable key={n.kind} disabled={!n.to} onPress={() => openInsight(n.to)} accessibilityRole={n.to ? 'link' : undefined}
                  style={({ pressed }) => ({ flexDirection: 'row', gap: space.sm, alignItems: 'flex-start', paddingVertical: 4, opacity: pressed ? 0.6 : 1 })}>
                  <View style={{ width: 26, height: 26, borderRadius: 8, backgroundColor: c.surface2, alignItems: 'center', justifyContent: 'center' }}>
                    <Icon name={INSIGHT_ICON[n.kind]} size={15} color={c.primary} />
                  </View>
                  <Txt small style={{ flex: 1 }}>{n.parts.map((x, i) => (x.strong ? <Txt key={i} small bold>{x.text}</Txt> : x.text))}</Txt>
                  {n.to ? <Icon name="right" size={16} color={c.faint} /> : null}
                </Pressable>
              ))}
            </Card>
          ) : null}

          {/* 2. Audience : l'évolution. */}
          {o ? (
            <Card>
              <Row style={{ justifyContent: 'space-between' }} wrap>
                <Txt size={18} bold accessibilityRole="header">{t('Audience')}</Txt>
                <View style={{ width: 180 }}>
                  <Seg label={t('Mesure')} value={metric} onChange={setMetric} options={[['views', t('Vues')], ['followers', t('Abonnés')]]} />
                </View>
              </Row>
              <ViewsChart series={series} metric={metric} />
            </Card>
          ) : null}

          {/* 3. Ce qui marche. */}
          {posted ? (
            <View style={{ gap: space.sm }}>
              <SectionHead title={t('Vidéos qui marchent')} action={t('Toutes')} onAction={() => router.push('/videos')} />
              <ChipRow label={t('Classer par')}>
                {TOP_SORTS.map(([s, l]) => <Chip key={s} label={t(l)} selected={topSort === s} onPress={() => setTopSort(s)} />)}
              </ChipRow>
              {top.error ? <Msg kind="err">{top.error}</Msg> : null}
              {!top.data && top.loading ? <Skeleton h={190} /> : null}
              {top.data && top.data.length > 0 ? (
                <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.md, paddingVertical: 2 }}>
                  {top.data.map((v, i) => (
                    <Pressable key={v.id} onPress={() => router.push(`/video/${v.id}`)} accessibilityRole="button"
                      accessibilityLabel={`${t('Numéro {n}', { n: i + 1 })} : ${v.title || t('Sans titre')}, ${v.account_name || ''}, ${t(viewsCount(v.platform), { n: short(v.views) })}`}
                      style={({ pressed }) => ({ width: 140, gap: 6, opacity: pressed ? 0.6 : 1 })}>
                      <View>
                        <Thumb uri={v.thumbnail_url} w={140} h={186} />
                        <View style={{ position: 'absolute', top: 6, left: 6, backgroundColor: c.ink, borderRadius: radius.sm, paddingHorizontal: 6 }}>
                          <Txt small bold color={c.onInk}>#{i + 1}</Txt>
                        </View>
                      </View>
                      <Txt small bold numberOfLines={1}>{v.title || t('Sans titre')}</Txt>
                      <Row gap={6}><PlatformLogo platform={v.platform} size={12} /><Txt small muted numberOfLines={1} style={{ flex: 1 }}>{v.account_name}</Txt></Row>
                      <Metrics v={v} />
                    </Pressable>
                  ))}
                </ScrollView>
              ) : null}
            </View>
          ) : null}

          {d && d.platforms.length > 1 && posted ? (
            <Card style={{ gap: 0 }}>
              <Txt size={18} bold accessibilityRole="header">{t('Par réseau')}</Txt>
              {d.platforms.map((p, i) => <View key={p.platform}>{i ? <Divider /> : null}<PlatformLine p={p} totalViews={d.totals.views} /></View>)}
            </Card>
          ) : null}

          {d && posted ? (
            <Card>
              <Txt size={18} bold accessibilityRole="header">{t('Meilleurs moments pour publier')}</Txt>
              <Heatmap posts={d.posts} grid={slots} />
            </Card>
          ) : null}

          {/* 4. Publications : la fiabilité, à part de l'audience. */}
          {o ? (
            <Card style={{ gap: space.md }}>
              <Txt size={18} bold accessibilityRole="header">{t('Publications')}</Txt>
              <Row gap={space.md} style={{ alignItems: 'flex-start' }}>
                <Figure label={t('publiées ({n} j)', { n: days })} value={num(o.totals.published)} />
                <Figure label={t('programmées')} value={num(o.totals.upcoming)} />
                <Figure label={t('en échec (7 j)')} value={num(o.totals.failed_recent)} />
              </Row>
              <Button small kind="ghost" icon="calendar" title={t('Voir le planning')} onPress={() => router.push('/')} style={{ alignSelf: 'flex-start' }} />
            </Card>
          ) : null}

          {/* 5. Le détail par groupe (dès 2 groupes) ou par compte : les 5 premiers, le reste sur demande ; ceux sans
              publication sur la période à part. */}
          {d && (d.accounts.length || acc.q) ? (() => {
            const rows: { posts: number; key: string; node: ReactNode }[] = by === 'groups'
              ? statGroups.map(g => ({ posts: g.posts, key: `g${g.id}`, node: <GroupRow g={g} onPress={() => setGroup(g.id)} /> }))
              : d.accounts.map(a => ({ posts: a.posts, key: `${a.platform}-${a.id}`, node: <AccountRow a={a} state={states.get(`${a.platform}:${a.id}`)} /> }))
            const { active, idle } = splitIdle(rows)
            const shown = [...active, ...(showIdle || acc.q ? idle : [])]
            const visible = allAccounts ? shown : shown.slice(0, BREAKDOWN_PAGE.narrow)
            const total = by === 'groups' ? statGroups.length : d.accounts.length
            return (
              <Card style={{ gap: space.sm }}>
                <SectionHead title={by === 'groups' ? t('Par groupe · {n}', { n: total }) : t('Par compte · {n}', { n: total })} action={t('Gérer')} onAction={() => router.push('/accounts')} />
                {hasGroups ? <Seg label={t('Détail')} value={by} onChange={v => { setBy(v); setAllAccounts(false) }} options={[['groups', t('Groupes')], ['accounts', t('Comptes')]]} /> : null}
                {allAccounts || total > BREAKDOWN_PAGE.narrow ? (
                  <>
                    {allAccounts ? <SearchField value={acc.input} onChangeText={acc.setInput} placeholder={by === 'groups' ? t('Rechercher un groupe') : t('Rechercher un compte')} /> : null}
                    <SortChips list={acc} options={ACC_SORTS} />
                  </>
                ) : null}
                {!rows.length && acc.q ? <Txt small muted>{t('Rien ne correspond à « {q} ».', { q: acc.q })}</Txt> : null}
                <View>
                  {visible.map((r, i) => <View key={r.key} style={r.posts ? undefined : { opacity: 0.6 }}>{i ? <Divider /> : null}{r.node}</View>)}
                </View>
                {shown.length > BREAKDOWN_PAGE.narrow && !allAccounts
                  ? <Button small kind="ghost" title={t('Voir les {n}', { n: shown.length })} onPress={() => setAllAccounts(true)} /> : null}
                {!acc.q && idle.length ? (
                  <Button small kind="ghost" title={showIdle ? t('Masquer ceux sans publication') : t('{n} sans publication sur la période', { n: idle.length })} onPress={() => setShowIdle(v => !v)} />
                ) : null}
              </Card>
            )
          })() : null}

          <View style={{ gap: space.sm }}>
            <Button small kind="ghost" icon="refresh" disabled={syncing !== null}
              title={syncing ? t('Actualisation… {progress}', { progress: syncing }) : t('Actualiser les chiffres maintenant')} onPress={syncAll} style={{ alignSelf: 'flex-start' }} />
            {syncMsg ? <Msg>{syncMsg}</Msg> : null}
            {d ? (
              <Row gap={6} style={{ alignItems: 'flex-start' }}>
                <Icon name="chart" size={14} color={c.faint} />
                <Txt small faint style={{ flex: 1 }}>
                  {t('Chiffres relevés plusieurs fois par jour, via les API officielles :')} {(Object.entries(d.metrics) as [Platform, Metric[]][]).filter(([p]) => !byForm(p)).map(([p, ms]) => `${PLATFORM_LABEL[p]} (${ms.map(m => (m === 'views' ? t(viewsWord(p)) : t(METRIC_LABEL[m]).toLowerCase())).join(', ')})`).join(' · ')}.
                  {d.platforms.some(p => byForm(p.platform)) ? ` ${t('Écoutes des podcasts : comptées par Chapote sur le flux de l’émission, une par personne et par épisode sur 24 h, robots exclus.')}` : ''}
                </Txt>
              </Row>
            ) : null}
          </View>
        </>
      )}
    </Screen>
  )
}
