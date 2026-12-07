// Onglet « Nouveau » de Clip Maker, section « Twitch » : clips de la chaîne faits par tout le monde et streams de la
// personne ; 1 à 10 clips cochés ou un passage d'un stream partent dans la feuille « Nouveau projet ». Règles dans
// core/clip-twitch.ts ; la connexion se fait dans Réglages, ou ici pour qui n'a pas les Réglages. Même section que le
// site (protocut/Twitch.tsx).
import { useCallback, useEffect, useState } from 'react'
import { Pressable, StyleSheet, View } from 'react-native'
import { Image } from 'expo-image'
import { useFocusEffect, useRouter } from 'expo-router'
import { fmtCount, fmtTime } from '../../../core/clip.ts'
import { TWITCH_ERROR_LABEL, isTwitchAuthorizeUrl, twitchName, type TwitchAccount, type TwitchAccounts } from '../../../core/twitch.ts'
import {
  TWITCH_CLIPS_FULL, TWITCH_CLIPS_MAX, TWITCH_DEFAULT_PERIOD, TWITCH_PERIODS, TWITCH_TYPE_LABEL, canCheckClip, checkPassage, clipTwitchErrorLabel,
  copyView, defaultPassage, expiryLine, fmtClock, pickTwitchAccount, toggleClip, videoExpiry, videoUsable,
  type TwitchClip, type TwitchLaunch, type TwitchPage, type TwitchPeriod, type TwitchVideo,
} from '../../../core/clip-twitch.ts'
import { openAuthorize } from '../../../lib/api'
import { locale, t } from '../../../lib/i18n'
import { Button, Card, Chip, Divider, Field, H2, Icon, Msg, Row, Skeleton, Txt } from '../../../ui/kit'
import { radius, space, useTheme } from '../../../ui/theme'
import { Pill, useToneColor } from '../../admin/ui'
import { getTwitchAccounts, startTwitchOAuth, twitchClips, twitchVideos } from '../api'

const errorText = (e: unknown): string => {
  const label = clipTwitchErrorLabel(e)
  return label ? t(label) : (e as Error)?.message || t('Erreur')
}
const fmtDate = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString(locale(), { day: 'numeric', month: 'short', year: 'numeric' }) : '')

export interface TwitchSectionProps {
  /** Admin de CM : « Connecter Twitch » mène aux Réglages ; sinon la connexion part d'ici. */
  admin: boolean
  /** Limite de durée d'un passage (`max_source_min` des réglages). */
  maxMin: number
  /** Change quand l'onglet est tiré pour actualiser. */
  tick: number
  onLaunch(l: TwitchLaunch): void
  onOpenJob(id: string): void
}

export function TwitchSection({ admin, maxMin, tick, onLaunch, onOpenJob }: TwitchSectionProps) {
  const [data, setData] = useState<TwitchAccounts | null>(null)
  const [loadErr, setLoadErr] = useState('')
  const [chosen, setChosen] = useState<number | null>(null)
  const [view, setView] = useState<'clips' | 'videos'>('clips')
  const load = useCallback(() => {
    getTwitchAccounts().then(d => { setData(d); setLoadErr('') }).catch(e => setLoadErr(errorText(e)))
  }, [])
  // Une chaîne connectée dans Réglages ou dans le navigateur : la liste suit au retour sur l'onglet.
  useFocusEffect(load)
  useEffect(() => { if (tick) load() }, [tick, load])

  if (data && !data.enabled) return null
  const id = data ? pickTwitchAccount(data.accounts, chosen) : null
  const account = data?.accounts.find(a => a.id === id) ?? null
  return (
    <Card style={{ gap: space.md }}>
      <H2>{t('Twitch')}</H2>
      {loadErr ? <Msg kind="err">{loadErr}</Msg> : null}
      {!data && !loadErr ? <Skeleton h={56} /> : null}
      {data && !account ? <Connect admin={admin} onDone={load} /> : null}
      {data && account ? (
        <>
          {data.accounts.length > 1 ? (
            <Row gap={space.sm} wrap>
              {data.accounts.map(a => <Chip key={a.id} label={twitchName(a)} selected={a.id === account.id} onPress={() => setChosen(a.id)} />)}
            </Row>
          ) : null}
          {account.status !== 'ok' ? <Msg kind="err">{t(TWITCH_ERROR_LABEL.twitch_reconnect)}</Msg> : null}
          <Row gap={space.sm}>
            <Chip label={t('Clips')} selected={view === 'clips'} onPress={() => setView('clips')} />
            <Chip label={t('Streams')} selected={view === 'videos'} onPress={() => setView('videos')} />
          </Row>
          {view === 'clips'
            ? <ClipsList key={account.id} account={account} onOpenJob={onOpenJob}
                onLaunch={clips => onLaunch({ kind: 'clips', account_id: account.id, clips })} />
            : <VideosList key={account.id} account={account} maxMin={maxMin}
                onLaunch={(video, start, end) => onLaunch({ kind: 'vod', account_id: account.id, video, start, end })} />}
        </>
      ) : null}
    </Card>
  )
}

function Connect({ admin, onDone }: { admin: boolean; onDone(): void }) {
  const router = useRouter()
  const [err, setErr] = useState('')
  const connect = async () => {
    setErr('')
    try {
      const { authorize_url } = await startTwitchOAuth()
      if (!isTwitchAuthorizeUrl(authorize_url)) throw new Error(t('Adresse de connexion Twitch inattendue.'))
      await openAuthorize(authorize_url)
    } catch (e) { setErr(errorText(e)) }
    onDone()
  }
  return (
    <View style={{ gap: space.sm }}>
      <Txt small muted>{t('Connectez votre chaîne Twitch pour faire des clips verticaux de ses clips et de vos streams.')}</Txt>
      {err ? <Msg kind="err">{err}</Msg> : null}
      <Button kind="primary" icon={admin ? 'settings' : 'external'} title={t('Connecter Twitch')}
        onPress={admin ? () => router.push('/clip?onglet=reglages') : connect} />
    </View>
  )
}

/** Liste paginée : première page à l'ouverture, suivantes par `more`. `fetch` doit rester stable. */
function usePages<T>(fetch: (after: string | null) => Promise<TwitchPage<T>>) {
  const [page, setPage] = useState<TwitchPage<T> | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  useEffect(() => {
    let off = false
    fetch(null).then(p => { if (!off) setPage(p) }).catch(e => { if (!off) setErr(errorText(e)) })
    return () => { off = true }
  }, [fetch])
  const more = () => {
    if (!page?.cursor || busy) return
    setBusy(true); setErr('')
    fetch(page.cursor).then(p => setPage(prev => ({ items: [...(prev?.items ?? []), ...p.items], cursor: p.cursor })))
      .catch(e => setErr(errorText(e))).finally(() => setBusy(false))
  }
  return { page, busy, err, more }
}

function Thumb({ uri, duration }: { uri: string | null; duration: string }) {
  const { c } = useTheme()
  return (
    <View style={{ width: 112, aspectRatio: 16 / 9, borderRadius: radius.sm, overflow: 'hidden', backgroundColor: c.surface2 }}>
      {uri ? <Image source={{ uri }} style={StyleSheet.absoluteFill} contentFit="cover" /> : null}
      <View style={{ position: 'absolute', right: 4, bottom: 4, backgroundColor: 'rgba(0,0,0,0.75)', borderRadius: 4, paddingHorizontal: 4 }}>
        <Txt size={11} bold color="#fff">{duration}</Txt>
      </View>
    </View>
  )
}

function ClipsList({ account, onLaunch, onOpenJob }: { account: TwitchAccount; onLaunch(clips: TwitchClip[]): void; onOpenJob(id: string): void }) {
  const [period, setPeriod] = useState<TwitchPeriod>(TWITCH_DEFAULT_PERIOD)
  const [picked, setPicked] = useState<TwitchClip[]>([])
  const ids = picked.map(c => c.id)
  const toggle = (c: TwitchClip) => {
    const next = toggleClip(ids, c.id)
    setPicked(prev => next.map(id => prev.find(p => p.id === id) ?? c))
  }
  const bar = (
    <View style={{ gap: 6 }}>
      <Button kind="primary" icon="bolt" title={t('Lancer ({n}/{max})', { n: picked.length, max: TWITCH_CLIPS_MAX })}
        disabled={!picked.length} onPress={() => onLaunch(picked)} />
      {picked.length >= TWITCH_CLIPS_MAX ? <Txt small muted>{t(TWITCH_CLIPS_FULL)}</Txt> : null}
    </View>
  )
  return (
    <View style={{ gap: space.md }}>
      <Row gap={space.sm} wrap>
        {TWITCH_PERIODS.map(([k, label]) => <Chip key={k} label={t(label)} selected={period === k} onPress={() => setPeriod(k)} />)}
      </Row>
      <Txt small muted>{t('Clips de la chaîne, faits par tout le monde, du plus vu au moins vu. Cochez-en jusqu’à 10 : un projet par clip.')}</Txt>
      {bar}
      <ClipsPage key={period} accountId={account.id} period={period} picked={ids} onToggle={toggle} onOpenJob={onOpenJob} />
      {picked.length > 0 ? bar : null}
    </View>
  )
}

function ClipsPage({ accountId, period, picked, onToggle, onOpenJob }: {
  accountId: number; period: TwitchPeriod; picked: string[]; onToggle(c: TwitchClip): void; onOpenJob(id: string): void
}) {
  const fetch = useCallback((after: string | null) => twitchClips(accountId, period, after), [accountId, period])
  const { page, busy, err, more } = usePages(fetch)
  return (
    <>
      {err ? <Msg kind="err">{err}</Msg> : null}
      {!page && !err ? <Skeleton h={72} n={4} /> : null}
      {page && !page.items.length ? <Msg>{t('Aucun clip sur cette période.')}</Msg> : null}
      {page && page.items.length ? (
        <View style={{ gap: space.md }} accessibilityLabel={t('Clips Twitch')}>
          {page.items.map((c, i) => (
            <View key={c.id} style={{ gap: space.md }}>
              {i > 0 ? <Divider /> : null}
              <ClipRow clip={c} on={picked.includes(c.id)} can={canCheckClip(picked, c.id)} onToggle={() => onToggle(c)} onOpenJob={onOpenJob} />
            </View>
          ))}
        </View>
      ) : null}
      {page?.cursor ? <Button title={busy ? t('Chargement…') : t('Page suivante')} onPress={more} disabled={busy} /> : null}
    </>
  )
}

function ClipRow({ clip, on, can, onToggle, onOpenJob }: { clip: TwitchClip; on: boolean; can: boolean; onToggle(): void; onOpenJob(id: string): void }) {
  const { c } = useTheme()
  const title = clip.title || t('Clip sans titre')
  return (
    <View style={{ gap: 6 }}>
      <Pressable onPress={onToggle} disabled={!can} accessibilityRole="checkbox" accessibilityLabel={title}
        accessibilityState={{ checked: on, disabled: !can }}
        style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 48, opacity: !can ? 0.5 : pressed ? 0.7 : 1 })}>
        <View style={{ width: 24, height: 24, borderRadius: 6, borderWidth: 2, borderColor: on ? c.primary : c.borderStrong,
          backgroundColor: on ? c.primary : 'transparent', alignItems: 'center', justifyContent: 'center' }}>
          {on ? <Icon name="check" size={16} color={c.onPrimary} /> : null}
        </View>
        <Thumb uri={clip.thumbnail_url} duration={fmtTime(clip.duration)} />
        <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
          <Txt bold numberOfLines={2}>{title}</Txt>
          {clip.creator_name ? <Txt small muted numberOfLines={1}>{t('Clip de {name}', { name: clip.creator_name })}</Txt> : null}
          <Txt small>
            <Txt small bold>{t('{n} vues', { n: fmtCount(clip.views) })}</Txt>
            <Txt small muted>{` · ${fmtDate(clip.created_at)}`}</Txt>
          </Txt>
        </View>
      </Pressable>
      {clip.job_id ? (
        <Pressable onPress={() => { if (clip.job_id) onOpenJob(clip.job_id) }} accessibilityRole="link" hitSlop={10}
          style={{ flexDirection: 'row', alignItems: 'center', gap: 4, minHeight: 32 }}>
          <Icon name="layers" size={13} color={c.primary} />
          <Txt size={12} color={c.primary}>{t('Déjà un projet · ouvrir')}</Txt>
        </Pressable>
      ) : null}
    </View>
  )
}

function VideosList({ account, maxMin, onLaunch }: { account: TwitchAccount; maxMin: number; onLaunch(v: TwitchVideo, start: number, end: number): void }) {
  const fetch = useCallback((after: string | null) => twitchVideos(account.id, after), [account.id])
  const { page, busy, err, more } = usePages(fetch)
  const [open, setOpen] = useState<string | null>(null)
  return (
    <View style={{ gap: space.md }}>
      <Txt small muted>{t('Streams, temps forts et vidéos importées. Un stream est effacé par Twitch après 7 jours (60 pour une chaîne partenaire) : le serveur en garde une copie si la récupération est allumée dans Réglages.')}</Txt>
      {err ? <Msg kind="err">{err}</Msg> : null}
      {!page && !err ? <Skeleton h={96} n={3} /> : null}
      {page && !page.items.length ? <Msg>{t('Aucun stream sur cette chaîne.')}</Msg> : null}
      {page && page.items.length ? (
        <View style={{ gap: space.md }} accessibilityLabel={t('Streams Twitch')}>
          {page.items.map((v, i) => (
            <View key={v.id} style={{ gap: space.md }}>
              {i > 0 ? <Divider /> : null}
              <VideoRow v={v} broadcasterType={account.broadcaster_type} open={open === v.id} maxMin={maxMin}
                onToggle={() => setOpen(o => (o === v.id ? null : v.id))} onLaunch={(s, e) => onLaunch(v, s, e)} />
            </View>
          ))}
        </View>
      ) : null}
      {page?.cursor ? <Button title={busy ? t('Chargement…') : t('Page suivante')} onPress={more} disabled={busy} /> : null}
    </View>
  )
}

function VideoRow({ v, broadcasterType, open, maxMin, onToggle, onLaunch }: {
  v: TwitchVideo; broadcasterType: string; open: boolean; maxMin: number; onToggle(): void; onLaunch(start: number, end: number): void
}) {
  const cv = copyView(v.copy)
  const exp = v.copy.state === 'ready' ? null : expiryLine(videoExpiry(v, broadcasterType))
  const usable = videoUsable(v)
  const tone = useToneColor()
  return (
    <View style={{ gap: space.sm }}>
      <View style={{ flexDirection: 'row', gap: space.md }}>
        <Thumb uri={v.thumbnail_url} duration={fmtClock(v.duration)} />
        <View style={{ flex: 1, minWidth: 0, gap: 4 }}>
          <Txt bold numberOfLines={2}>{v.title || t('Stream sans titre')}</Txt>
          <Txt small muted numberOfLines={1}>{`${t(TWITCH_TYPE_LABEL[v.type] ?? TWITCH_TYPE_LABEL.archive)} · ${fmtDate(v.created_at)}`}</Txt>
          {v.live ? <Pill tone="danger" dot>{t('En direct')}</Pill> : <Txt small color={tone(cv.tone)}>{t(cv.text, cv.vars)}</Txt>}
          {exp ? <Txt small color={tone(exp.tone)}>{t(exp.text, exp.vars)}</Txt> : null}
          {cv.note ? <Txt size={12} muted>{cv.note}</Txt> : null}
        </View>
      </View>
      <Button small icon="clock" title={t('Choisir un passage')} disabled={!usable.ok} onPress={onToggle} style={{ alignSelf: 'flex-start' }} />
      {v.has_job ? <Txt size={12} muted>{t('Déjà un projet sur ce stream')}</Txt> : null}
      {!usable.ok ? <Txt size={12} muted>{t(usable.reason)}</Txt> : null}
      {open && usable.ok ? <PassageForm video={v} maxMin={maxMin} onNext={onLaunch} /> : null}
    </View>
  )
}

function PassageForm({ video, maxMin, onNext }: { video: TwitchVideo; maxMin: number; onNext(start: number, end: number): void }) {
  const [value, setValue] = useState(() => defaultPassage(video.duration, maxMin))
  const check = checkPassage(value, { maxMin, duration: video.duration })
  return (
    <View style={{ gap: space.sm }} accessibilityLabel={t('Passage du stream')}>
      <Row gap={space.sm} style={{ alignItems: 'flex-start' }}>
        <Field label={t('Début')} value={value.start} onChangeText={start => setValue(p => ({ ...p, start }))} placeholder="m:ss"
          keyboardType="numbers-and-punctuation" autoCorrect={false} autoCapitalize="none" style={{ flex: 1 }} />
        <Field label={t('Fin')} value={value.end} onChangeText={end => setValue(p => ({ ...p, end }))} placeholder="m:ss"
          keyboardType="numbers-and-punctuation" autoCorrect={false} autoCapitalize="none" style={{ flex: 1 }} />
      </Row>
      <Txt size={12} muted>{t('m:ss ou h:mm:ss · {max} min au plus · stream de {duration}', { max: maxMin, duration: fmtClock(video.duration) })}</Txt>
      {!check.ok ? <Msg kind="err">{t(check.text, check.vars)}</Msg> : null}
      <Button kind="primary" title={t('Continuer')} disabled={!check.ok} onPress={() => { if (check.ok) onNext(check.start, check.end) }} />
    </View>
  )
}
