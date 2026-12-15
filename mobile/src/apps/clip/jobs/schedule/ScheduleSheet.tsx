// « Programmer les clips » : les clips créés d'un projet deviennent chacun une publication du planning de cm. Comptes
// d'un même espace, réglages de chaque réseau (panneaux de « Nouvelle publication », valables pour toute la série),
// rythme et ordre, ce qui est déjà prévu sur ces comptes (à la suite, ou compléter chaque jour), aperçu modifiable,
// puis envoi clip par clip.
import DateTimePicker, { DateTimePickerAndroid } from '@react-native-community/datetimepicker'
import { useRouter } from 'expo-router'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Platform as RNPlatform, Pressable, StyleSheet, View } from 'react-native'
import {
  DEFAULT_SERIES_PREFS, notBefore, parseSeriesPrefs, scheduleHint, seriesProblems, toMin, type SeriesPrefs,
} from '../../../../core/apps/clip/jobs/clip-jobs.ts'
import { coverage, dayKey, type Clip } from '../../../../core/apps/clip/jobs/clip.ts'
import { creatorInfo, getAccounts, getPosts, PLATFORM_LABEL, type Account } from '../../../../lib/api'
import { fmtDuration, fmtSize } from '../../../../lib/format'
import { locale, t } from '../../../../lib/i18n'
import { openHref } from '../../../../lib/nav-logic'
import { APP_PLATFORMS, appComposer, type CreatorState, type Opts } from '../../../../lib/platforms'
import { composerUi } from '../../../../lib/platforms-ui'
import { useSession } from '../../../../lib/session'
import { Avatar, Button, Card, Icon, Msg, Row, Seg, Sheet, Txt } from '../../../../ui/kit'
import { radius, space, useTheme } from '../../../../ui/theme'
import { clipError } from '../../api'
import type { ScheduleSheetProps } from '../contracts'
import { loadPref, savePref } from '../prefs'
import {
  accountKey, accountName, networkProblems, plannedBy, seriesRows, videoAccounts, type SeriesRow,
} from './schedule-logic'
import { scheduleClip } from './send'
import { useChangedOrMount } from '../../../../lib/hooks'

const ALL = { org: null, group: null, sel: ['all'] }
const fmtDay = (d: Date) => d.toLocaleDateString(locale(), { weekday: 'short', day: 'numeric', month: 'short' })
const hintText = (clip: Clip): string => {
  const h = scheduleHint(clip.publication)
  return h ? t(h.text, h.at ? { day: fmtDay(new Date(h.at)) } : {}) : ''
}
const fmtHour = (d: Date) => d.toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' })
const pad = (n: number) => String(n).padStart(2, '0')
const hhmm = (d: Date) => `${pad(d.getHours())}:${pad(d.getMinutes())}`
const atTime = (v: string) => { const d = new Date(); d.setHours(0, toMin(v), 0, 0); return d }
const fromDayKey = (k: string) => { const [y, m, d] = k.split('-').map(Number); return new Date(y, m - 1, d) }

type Sending = { done: number; total: number; part: number }
type Result = { ok: number; dup: number; fail: string[] }

export function ScheduleSheet({ visible, job, clips, onClose, onJob }: ScheduleSheetProps) {
  const { c } = useTheme()
  const router = useRouter()
  const { config } = useSession()
  const [prefs, setPrefs] = useState<SeriesPrefs>({ ...DEFAULT_SERIES_PREFS, picked: [] })
  const loaded = useRef(false)
  useEffect(() => { loadPref('clip.series', parseSeriesPrefs).then(p => { loaded.current = true; setPrefs(p) }) }, [])
  useEffect(() => { if (loaded.current) savePref('clip.series', prefs) }, [prefs])
  const set = (p: Partial<SeriesPrefs>) => setPrefs(x => ({ ...x, ...p }))
  const tomorrow = useMemo(() => { const d = new Date(); d.setDate(d.getDate() + 1); return dayKey(d) }, [])
  const [startDay, setStartDay] = useState(tomorrow)

  const [accounts, setAccounts] = useState<Account[] | null>(null)
  const [opts, setOpts] = useState<Record<string, Opts>>({})
  const [creators, setCreators] = useState<Record<string, CreatorState>>({})
  const [existing, setExisting] = useState<Record<string, Date[]>>({})
  const [planned, setPlanned] = useState<{ state: 'loading' | 'error' | 'ok'; error?: string }>({ state: 'ok' })
  const [plannedTry, setPlannedTry] = useState(0)
  const [err, setErr] = useState('')
  const [info, setInfo] = useState('')
  const [skipped, setSkipped] = useState<ReadonlySet<string>>(new Set())
  const [moved, setMoved] = useState<Record<string, number>>({})
  const [sending, setSending] = useState<Sending | null>(null)
  const [result, setResult] = useState<Result | null>(null)
  const [now, setNow] = useState(() => new Date())
  // Relu chaque minute : un créneau devenu trop proche est signalé avant l'envoi.
  useEffect(() => { const id = setInterval(() => setNow(new Date()), 60e3); return () => clearInterval(id) }, [])

  useEffect(() => {
    getAccounts(ALL).then(list => setAccounts(videoAccounts(list))).catch(e => { setAccounts([]); setErr(clipError(e)) })
  }, [])
  const chosen = (accounts || []).filter(a => prefs.picked.includes(accountKey(a)))
  const pickedKey = chosen.map(accountKey).join(',')
  const org = chosen[0]?.org_id ?? null
  const toggle = (a: Account) => {
    const k = accountKey(a)
    set({ picked: prefs.picked.includes(k) ? prefs.picked.filter(x => x !== k) : [...prefs.picked, k] })
  }

  const noOpts = chosen.filter(a => !opts[accountKey(a)])
  if (noOpts.length) setOpts(o => { const n = { ...o }; for (const a of noOpts) n[accountKey(a)] = APP_PLATFORMS[a.platform].composer.defaults(a); return n })
  const noCreator = chosen.filter(a => APP_PLATFORMS[a.platform].composer.needsCreatorInfo && !creators[accountKey(a)])
  if (noCreator.length) setCreators(x => { const n = { ...x }; for (const a of noCreator) n[accountKey(a)] = 'loading'; return n })
  const asked = useRef(new Set<string>())
  useEffect(() => {
    for (const a of chosen) {
      const k = accountKey(a)
      if (creators[k] !== 'loading' || asked.current.has(k)) continue
      asked.current.add(k)
      creatorInfo(a.id).then(ci => setCreators(x => ({ ...x, [k]: ci })))
        .catch(e => setCreators(x => ({ ...x, [k]: { error: clipError(e) } })))
    }
  }, [pickedKey]) // eslint-disable-line react-hooks/exhaustive-deps -- chosen comparé par pickedKey (tableau recalculé à chaque rendu) ; creators lu pour ne demander que les comptes en attente

  const plannedChanged = useChangedOrMount(pickedKey, plannedTry)
  if (plannedChanged) {
    setExisting({})
    setPlanned({ state: chosen.length ? 'loading' : 'ok' })
  }
  useEffect(() => {
    if (!chosen.length) return
    const from = new Date(); from.setHours(0, 0, 0, 0)
    const to = new Date(from); to.setDate(to.getDate() + 90)
    const keys = chosen.map(accountKey)
    let live = true
    getPosts(ALL, from, to, { status: 'upcoming', limit: 500 })
      .then(posts => { if (live) { setExisting(plannedBy(posts, keys)); setPlanned({ state: 'ok' }) } })
      .catch(e => { if (live) setPlanned({ state: 'error', error: clipError(e) }) })
    return () => { live = false }
  }, [pickedKey, plannedTry]) // eslint-disable-line react-hooks/exhaustive-deps -- chosen comparé par pickedKey : relu quand les comptes cochés changent ou à une nouvelle tentative

  const ready = clips.filter(x => x.status === 'done')
  const pending = clips.length - ready.length
  const lists = Object.values(existing)
  const startDate = useMemo(() => fromDayKey(startDay), [startDay])
  const rows: SeriesRow<Clip>[] = useMemo(() => seriesRows(prefs, clips, { start: startDate, existing: lists, moved, skipped }, now),
    [prefs, clips, startDate, existing, moved, skipped, now]) // eslint-disable-line react-hooks/exhaustive-deps -- existing au lieu de lists : lists (Object.values) est un tableau neuf à chaque rendu, existing change en même temps
  const lastAt = rows.at(-1)?.at
  const cov = coverage(lists.length ? lists : [[]], prefs.perDay, startDate)

  const series = seriesProblems({ chosenOrgs: chosen.map(a => a.org_id ?? null), rows, from: toMin(prefs.from), to: toMin(prefs.to), now })
  const network = networkProblems(chosen, rows.map(r => r.clip), (a, clip) => {
    const o = opts[accountKey(a)]
    if (!o) return [t('réglages en cours de lecture…')]
    return appComposer(a.platform).problems(o, {
      kind: 'video', caption: clip.caption || '', title: clip.title || 'Clip', size: clip.size ?? null, duration: clip.end - clip.start,
      creator: creators[accountKey(a)], config, fmtDuration, fmtSize,
    })
  })
  const blocked = series.length > 0 || network.length > 0 || planned.state !== 'ok'
  const titleOf = (id: string) => clips.find(x => x.id === id)?.title || t('Clip')

  const send = async () => {
    setErr(''); setResult(null)
    const todo = rows.filter((r): r is { clip: Clip; at: Date } => !!r.at)
    const res: Result = { ok: 0, dup: 0, fail: [] }
    setSending({ done: 0, total: todo.length, part: 0 })
    for (const [n, { clip, at }] of todo.entries()) {
      try {
        const r = await scheduleClip({ job, clip, at, chosen, opts, onJob,
          onPart: part => setSending({ done: n, total: todo.length, part }) })
        if (r === 'duplicate') res.dup++
        else res.ok++
      } catch (e) {
        res.fail.push(t('{title} : {error}', { title: clip.title || clip.id, error: clipError(e) }))
      }
      setSending({ done: n + 1, total: todo.length, part: 0 })
    }
    setSending(null); setResult(res)
  }
  const close = () => { if (!sending) onClose() }

  if (result) {
    return (
      <Sheet visible={visible} title={t('Clips programmés')} onClose={onClose}
        footer={(
          <View style={{ gap: space.sm }}>
            <Button kind="primary" icon="calendar" title={t('Voir le planning')} onPress={() => { onClose(); openHref(router, '/', false) }} />
            <Button title={t('Fermer')} onPress={onClose} />
          </View>
        )}>
        {result.ok > 0 ? <Msg kind="ok">{result.ok > 1 ? t('{n} clips programmés dans le planning.', { n: result.ok }) : t('1 clip programmé dans le planning.')}</Msg> : null}
        {result.dup > 0 ? (
          <Msg kind="info">{result.dup > 1 ? t('{n} clips étaient déjà programmés : rien n’a été doublé.', { n: result.dup })
            : t('1 clip était déjà programmé : rien n’a été doublé.')}</Msg>
        ) : null}
        {result.fail.map(f => <Msg key={f} kind="err">{f}</Msg>)}
      </Sheet>
    )
  }

  const progress = sending && sending.total ? (sending.done + sending.part) / sending.total : 0
  const legal = [...new Set(chosen.map(a => a.platform))].map(p => {
    const Legal = composerUi(p).LegalNotice
    return Legal ? <Legal key={p} accounts={chosen.filter(a => a.platform === p)} opts={opts} /> : null
  })

  return (
    <Sheet visible={visible} title={t('Programmer les clips')} onClose={close}
      footer={(
        <View style={{ gap: space.sm }}>
          {sending ? (
            <View style={{ gap: 6 }} accessibilityLiveRegion="polite">
              <Txt small>{t('Envoi du clip {n} / {total}…', { n: Math.min(sending.done + 1, sending.total), total: sending.total })}</Txt>
              <View style={{ height: 6, borderRadius: 3, backgroundColor: c.surface2, overflow: 'hidden' }}>
                <View style={{ width: `${Math.round(progress * 100)}%`, height: 6, backgroundColor: c.primary }} />
              </View>
            </View>
          ) : null}
          <Button kind="primary" icon="calendar" disabled={blocked || !!sending} loading={!!sending} onPress={send}
            title={sending ? t('Programmation…') : rows.length > 1 ? t('Programmer {n} clips', { n: rows.length }) : t('Programmer 1 clip')} />
        </View>
      )}>
      <Txt small muted>
        {ready.length > 1 ? t('{n} clips créés.', { n: ready.length }) : ready.length === 1 ? t('1 clip créé.') : t('Aucun clip créé pour l’instant : validez des clips dans le studio.')}
        {pending > 1 ? ` ${t('{n} pas encore créés : validez-les pour les programmer.', { n: pending })}`
          : pending === 1 ? ` ${t('1 pas encore créé : validez-le pour le programmer.')}` : ''}
        {' '}{t('Chaque clip devient une publication du planning, avec son titre, sa légende et ses hashtags.')}
      </Txt>

      <View style={{ gap: space.sm }}>
        <Txt small bold>{t('Comptes')}</Txt>
        {!accounts ? <Txt small muted>{t('Lecture des comptes…')}</Txt> : null}
        {accounts && !accounts.length ? <Msg kind="info">{t('Aucun compte vidéo connecté : connectez TikTok, YouTube, Instagram ou une Page Facebook dans « Comptes ».')}</Msg> : null}
        {(accounts || []).map(a => {
          const k = accountKey(a), on = prefs.picked.includes(k)
          const other = !on && chosen.length > 0 && (a.org_id ?? null) !== org
          return (
            <Pressable key={k} onPress={() => toggle(a)} disabled={other || !!sending}
              accessibilityRole="checkbox" accessibilityState={{ checked: on, disabled: other || !!sending }}
              accessibilityLabel={`${PLATFORM_LABEL[a.platform]} ${accountName(a, PLATFORM_LABEL)}`}
              accessibilityHint={other ? t('Autre espace : une publication appartient à un seul espace') : undefined}
              style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: space.sm, minHeight: 52, paddingHorizontal: space.sm,
                borderRadius: radius.md, borderWidth: StyleSheet.hairlineWidth * 2, borderColor: on ? c.primary : c.border,
                backgroundColor: on ? c.surface2 : c.surface, opacity: other ? 0.4 : pressed ? 0.7 : 1 })}>
              <Avatar src={a.avatar_url} name={accountName(a, PLATFORM_LABEL)} platform={a.platform} size={32} />
              <View style={{ flex: 1, minWidth: 0 }}>
                <Txt small bold numberOfLines={1}>{accountName(a, PLATFORM_LABEL)}</Txt>
                <Txt size={12} muted numberOfLines={1}>{PLATFORM_LABEL[a.platform]}{a.owner && !a.mine ? ` · ${a.owner}` : ''}</Txt>
              </View>
              {on ? <Icon name="check" size={18} color={c.primary} /> : null}
            </Pressable>
          )
        })}
      </View>

      <View style={{ gap: space.sm }}>
        <Txt small bold>{t('Rythme')}</Txt>
        <Row gap={space.sm} wrap>
          <PickerField label={t('De')} mode="time" value={atTime(prefs.from)} disabled={!!sending} text={prefs.from}
            onChange={d => set({ from: hhmm(d) })} />
          <PickerField label={t('À')} mode="time" value={atTime(prefs.to)} disabled={!!sending} text={prefs.to}
            onChange={d => set({ to: hhmm(d) })} />
          <PickerField label={t('À partir du')} mode="date" value={startDate} minimumDate={fromDayKey(dayKey(new Date()))} disabled={!!sending}
            text={fmtDay(startDate)} onChange={d => setStartDay(dayKey(d))} />
        </Row>
        <Row gap={space.sm}>
          <Txt small style={{ flex: 1 }}>{t('Vidéos par jour')}</Txt>
          <Button small title="−" accessibilityLabel={t('Une vidéo de moins par jour')} disabled={!!sending || prefs.perDay <= 1}
            onPress={() => set({ perDay: Math.max(1, prefs.perDay - 1) })} />
          <Txt bold style={{ minWidth: 28, textAlign: 'center', fontVariant: ['tabular-nums'] }}>{prefs.perDay}</Txt>
          <Button small title="+" accessibilityLabel={t('Une vidéo de plus par jour')} disabled={!!sending || prefs.perDay >= 24}
            onPress={() => set({ perDay: Math.min(24, prefs.perDay + 1) })} />
        </Row>
        <Txt small>{t('Ordre')}</Txt>
        <Seg label={t('Ordre')} value={prefs.order} onChange={order => set({ order })}
          options={[['score', t('Meilleures notes d’abord')], ['video', t('Ordre de la vidéo')]]} />
        {chosen.length > 0 && planned.state === 'loading' ? <Txt small muted>{t('Lecture de ce qui est déjà prévu…')}</Txt> : null}
        {chosen.length > 0 && planned.state === 'error' ? (
          <View style={{ gap: space.sm }}>
            <Msg kind="err">{planned.error}</Msg>
            <Button small title={t('Réessayer')} style={{ alignSelf: 'flex-start' }} disabled={!!sending} onPress={() => setPlannedTry(n => n + 1)} />
          </View>
        ) : null}
        {chosen.length > 0 && planned.state === 'ok' ? (
          <Row gap={space.sm} style={{ alignItems: 'flex-start' }}>
            <Icon name="calendar" size={16} color={c.muted} />
            <Txt small style={{ flex: 1 }}>
              {cov.total === 0 ? t('Rien n’est encore prévu sur ces comptes.') : [
                cov.total > 1 ? t('Déjà prévu à partir du {day} : {n} publications.', { day: fmtDay(startDate), n: cov.total })
                  : t('Déjà prévu à partir du {day} : 1 publication.', { day: fmtDay(startDate) }),
                cov.last ? t('Dernière le {day}.', { day: fmtDay(cov.last) }) : '',
                cov.fullUntil ? t('Au moins {n} par jour jusqu’au {day}.', { n: prefs.perDay, day: fmtDay(cov.fullUntil) })
                  : t('Aucun jour n’a encore {n} vidéos.', { n: prefs.perDay }),
              ].filter(Boolean).join(' ')}
            </Txt>
          </Row>
        ) : null}
        {chosen.length > 0 && planned.state === 'ok' && cov.total > 0 ? (
          <Seg label={t('Avec ce qui est déjà prévu')} value={prefs.mode} onChange={mode => set({ mode })}
            options={[['after', t('À la suite')], ['fill', t('Compléter jusqu’à {n}/jour', { n: prefs.perDay })]]} />
        ) : null}
      </View>

      {chosen.length > 0 ? (
        <View style={{ gap: space.sm }}>
          <Txt small bold>{t('Réglages par réseau (pour toute la série)')}</Txt>
          <Txt size={12} muted>{t('Titre, légende et hashtags : ceux de chaque clip, pour tous les réseaux ; les textes saisis ci-dessous ne servent pas. Miniature : choisie par chaque réseau. Reel d’essai : sans version en plus.')}</Txt>
          {chosen.map(a => {
            const k = accountKey(a), o = opts[k]
            if (!o) return null
            return (
              <Card key={k} style={{ gap: space.sm }}>
                <Txt small bold>{PLATFORM_LABEL[a.platform]} · {accountName(a, PLATFORM_LABEL)}</Txt>
                {composerUi(a.platform).panel({
                  account: a, o, busy: !!sending, ci: creators[k], kind: 'video', config,
                  set: p => setOpts(x => ({ ...x, [k]: { ...x[k], ...p } as Opts })),
                  media: { source: null, duration: null },
                  common: { title: rows[0]?.clip.title || ready[0]?.title || t('Clip'), caption: '' },
                  cover: { uri: null, pick: () => setInfo(t('Une série n’a pas d’image de couverture : chaque réseau la choisit dans chaque clip.')), remove: () => {}, fromDrive: false },
                })}
              </Card>
            )
          })}
        </View>
      ) : null}

      {chosen.length > 0 && rows.length > 0 ? (
        <View style={{ gap: space.sm }}>
          <Txt small bold>{rows.length > 1 ? t('Aperçu ({n} publications)', { n: rows.length }) : t('Aperçu (1 publication)')}</Txt>
          {rows.map(({ clip, at }) => (
            <Row key={clip.id} gap={space.sm} style={{ alignItems: 'center' }}>
              <View style={{ flex: 1, minWidth: 0 }}>
                <Txt small bold numberOfLines={1}>{clip.title || t('Clip')}</Txt>
                <Txt size={12} muted numberOfLines={2}>
                  {[`${Math.round(clip.end - clip.start)} s`, clip.score != null ? t('note {n}', { n: clip.score }) : '',
                    hintText(clip)].filter(Boolean).join(' · ')}
                </Txt>
              </View>
              {at ? (
                <PickerField mode="datetime" value={at} minimumDate={notBefore(now)} disabled={!!sending}
                  label={t('Heure de « {title} »', { title: clip.title || t('Clip') })} text={`${fmtDay(at)} ${fmtHour(at)}`} compact
                  onChange={d => setMoved(m => ({ ...m, [clip.id]: d.getTime() }))} />
              ) : <Txt size={12} color={c.danger}>{t('pas de créneau')}</Txt>}
              <Pressable onPress={() => setSkipped(s => new Set(s).add(clip.id))} disabled={!!sending} hitSlop={8}
                accessibilityRole="button" accessibilityLabel={t('Ne pas programmer « {title} »', { title: clip.title || t('Clip') })}
                style={{ minWidth: 40, minHeight: 40, alignItems: 'center', justifyContent: 'center' }}>
                <Icon name="close" size={18} color={c.muted} />
              </Pressable>
            </Row>
          ))}
          {rows[0]?.at && lastAt ? (
            <Txt size={12} muted>{t('Du {from} au {to} · heures de votre appareil.', {
              from: `${fmtDay(rows[0].at)} ${fmtHour(rows[0].at)}`, to: `${fmtDay(lastAt)} ${fmtHour(lastAt)}` })}</Txt>
          ) : null}
        </View>
      ) : null}
      {skipped.size > 0 ? (
        <Button small kind="ghost" style={{ alignSelf: 'flex-start' }} disabled={!!sending} onPress={() => setSkipped(new Set())}
          title={skipped.size > 1 ? t('Remettre les {n} clips retirés', { n: skipped.size }) : t('Remettre le clip retiré')} />
      ) : null}

      {series.map(p => <Txt key={p} size={12} color={c.danger}>{t(p)}</Txt>)}
      {network.map(p => (
        <Txt key={`${accountKey(p.account)}|${p.problem}`} size={12} color={c.danger}>
          {t('{account} : {problem}', { account: accountName(p.account, PLATFORM_LABEL), problem: t(p.problem) })}
          {p.clips.length < rows.length ? ` (${p.clips.map(titleOf).join(', ')})` : ''}
        </Txt>
      ))}
      {legal}
      {info ? <Msg kind="info">{info}</Msg> : null}
      {err ? <Msg kind="err">{err}</Msg> : null}
    </Sheet>
  )
}

/** Heure, jour, ou jour et heure : sélecteur compact sur iOS, boîtes de dialogue du système sur Android. */
function PickerField({ label, mode, value, onChange, text, minimumDate, disabled, compact }: {
  label: string; mode: 'time' | 'date' | 'datetime'; value: Date; onChange(d: Date): void; text: string
  minimumDate?: Date; disabled?: boolean; compact?: boolean
}) {
  const { c, dark } = useTheme()
  if (RNPlatform.OS === 'ios') {
    return (
      <View style={{ gap: 4 }}>
        {compact ? null : <Txt size={12} muted>{label}</Txt>}
        <DateTimePicker value={value} mode={mode} display="compact" locale={locale()} minimumDate={minimumDate} disabled={disabled}
          themeVariant={dark ? 'dark' : 'light'} accentColor={c.primary} accessibilityLabel={label}
          onValueChange={(_, d) => { if (d) onChange(d) }} />
      </View>
    )
  }
  const open = () => {
    if (mode !== 'datetime') {
      DateTimePickerAndroid.open({ value, mode, is24Hour: true, minimumDate, onValueChange: (_, d) => { if (d) onChange(d) } })
      return
    }
    DateTimePickerAndroid.open({ value, mode: 'date', minimumDate, onValueChange: (_, day) => {
      if (!day) return
      DateTimePickerAndroid.open({ value, mode: 'time', is24Hour: true, onValueChange: (__, time) => {
        const d = new Date(day)
        d.setHours(time.getHours(), time.getMinutes(), 0, 0)
        onChange(d)
      } })
    } })
  }
  return (
    <View style={{ gap: 4 }}>
      {compact ? null : <Txt size={12} muted>{label}</Txt>}
      <Pressable onPress={open} disabled={disabled} accessibilityRole="button" accessibilityLabel={`${label} : ${text}`}
        style={({ pressed }) => ({ minHeight: 44, paddingHorizontal: 12, borderRadius: radius.md, borderWidth: StyleSheet.hairlineWidth * 2,
          borderColor: c.borderStrong, backgroundColor: c.surface, flexDirection: 'row', alignItems: 'center', gap: 6,
          opacity: disabled ? 0.45 : pressed ? 0.7 : 1 })}>
        <Txt small>{text}</Txt>
        <Icon name="down" size={14} color={c.muted} />
      </Pressable>
    </View>
  )
}
