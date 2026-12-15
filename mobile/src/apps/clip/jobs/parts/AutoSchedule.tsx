// « Programmer automatiquement » du lancement (« Clips + montage ») : comptes d'un même espace, rythme, visibilité
// TikTok choisie à la main. Chaque problème s'affiche sous le contrôle à corriger.
import DateTimePicker, { DateTimePickerAndroid } from '@react-native-community/datetimepicker'
import { getCalendars } from 'expo-localization'
import { useEffect, useRef, useState } from 'react'
import { Platform as RNPlatform, Pressable, StyleSheet, View } from 'react-native'
import { isFreeLicense, licenseLabel, type TikTokPrivacy } from '../../../../core/apps/clip/jobs/clip.ts'
import {
  NO_KEY, accountKey, autoSchedulePayload, autoScheduleProblems, deviceTimeZone, parseAutoPrefs, storedAutoPrefs, tiktokChoices, toMin, type AutoPrefs,
} from '../../../../core/apps/clip/jobs/clip-jobs.ts'
import { creatorInfo, getAccounts, PLATFORM_LABEL, type Account } from '../../../../lib/api'
import { TIKTOK_PRIVACY } from '../../../../lib/format'
import { locale, t } from '../../../../lib/i18n'
import { PLATFORM_UI } from '../../../../lib/platforms-ui'
import { Avatar, Button, Icon, Msg, Row, Txt } from '../../../../ui/kit'
import { radius, space, useTheme } from '../../../../ui/theme'
import { SwitchRow } from '../../../../ui/pill'
import { clipError } from '../../api'
import type { AutoScheduleState } from '../contracts'
import { loadPref, savePrefText } from '../prefs'
import { accountName, videoAccounts } from '../schedule/schedule-logic'
import { ChoiceChip, TOUCH_MIN } from './Choice'
import { PER_DAY_MAX, PER_DAY_MIN, autoAccountState, autoProblemsAt, clampPerDay, tiktokCreators, type CreatorResult } from './parts-logic'

const ALL_ACCOUNTS = { org: null, group: null, sel: ['all'] }
const TikTokLegal = PLATFORM_UI.tiktok.LegalNotice

const phoneTimeZone = (): string => getCalendars()[0]?.timeZone || deviceTimeZone()

/** État de la case « Programmer automatiquement ». `enabled` : « Clips + montage » avec une clé, seul cas où elle compte. */
export function useAutoSchedule(enabled: boolean): AutoScheduleState {
  const [prefs, setPrefs] = useState<AutoPrefs>(() => parseAutoPrefs(null))
  const loaded = useRef(false)
  useEffect(() => { loadPref('clip.auto', parseAutoPrefs).then(p => { loaded.current = true; setPrefs(p) }) }, [])
  useEffect(() => { if (loaded.current) savePrefText('clip.auto', storedAutoPrefs(prefs)) }, [prefs])
  const [accounts, setAccounts] = useState<Account[] | null>(null)
  const [err, setErr] = useState('')
  const [creators, setCreators] = useState<Record<number, CreatorResult>>({})
  const asked = useRef(new Set<number>())
  const active = enabled && prefs.on
  useEffect(() => {
    if (!active || accounts) return
    getAccounts(ALL_ACCOUNTS).then(list => setAccounts(videoAccounts(list))).catch(e => setErr(clipError(e)))
  }, [active, accounts])
  const chosen = active ? (accounts || []).filter(a => prefs.picked.includes(accountKey(a))) : []
  // Comptes TikTok comparés par valeur : un tableau neuf aux mêmes comptes ne relit rien.
  const tiktokKey = chosen.filter(a => a.platform === 'tiktok').map(a => a.id).join(',')
  useEffect(() => {
    for (const id of tiktokKey.split(',').filter(Boolean).map(Number)) {
      if (asked.current.has(id)) continue
      asked.current.add(id)
      creatorInfo(id).then(ci => setCreators(x => ({ ...x, [id]: ci }))).catch(e => setCreators(x => ({ ...x, [id]: { error: clipError(e) } })))
    }
  }, [tiktokKey])
  const tz = phoneTimeZone()
  const problems = active ? autoScheduleProblems(prefs, chosen) : []
  const creatorProblems = active ? tiktokCreators(chosen, creators).issues.map(i => t('{account} : {problem}', {
    account: accountName(i.account, PLATFORM_LABEL), problem: i.message || t('publication impossible pour le moment.'),
  })) : []
  return {
    prefs, set: p => setPrefs(x => ({ ...x, ...p })), active, accounts, err, chosen, creators, problems, creatorProblems, tz,
    blocked: problems.length + creatorProblems.length > 0,
    payload: () => (active ? autoSchedulePayload(prefs, chosen, tz) : null),
  }
}

const pad = (n: number) => String(n).padStart(2, '0')
const atTime = (v: string) => { const d = new Date(); d.setHours(0, toMin(v), 0, 0); return d }
const hhmm = (d: Date) => `${pad(d.getHours())}:${pad(d.getMinutes())}`

/** Heure « HH:MM » : sélecteur compact sur iOS, boîte de dialogue du système sur Android. */
function TimeField({ label, value, onChange }: { label: string; value: string; onChange(v: string): void }) {
  const { c, dark } = useTheme()
  const pick = (d: Date | undefined) => { if (d) onChange(hhmm(d)) }
  return (
    <View style={{ gap: 4 }}>
      <Txt size={12} muted>{label}</Txt>
      {RNPlatform.OS === 'ios' ? (
        <DateTimePicker value={atTime(value)} mode="time" display="compact" locale={locale()} themeVariant={dark ? 'dark' : 'light'}
          accentColor={c.primary} accessibilityLabel={label} onValueChange={(_, d) => pick(d)} />
      ) : (
        <Pressable accessibilityRole="button" accessibilityLabel={`${label} : ${value}`}
          onPress={() => DateTimePickerAndroid.open({ value: atTime(value), mode: 'time', is24Hour: true, onValueChange: (_, d) => pick(d) })}
          style={({ pressed }) => ({ minHeight: TOUCH_MIN, paddingHorizontal: 12, borderRadius: radius.md, borderWidth: StyleSheet.hairlineWidth * 2,
            borderColor: c.borderStrong, backgroundColor: c.surface, flexDirection: 'row', alignItems: 'center', gap: 6, opacity: pressed ? 0.7 : 1 })}>
          <Txt small>{value}</Txt>
          <Icon name="down" size={14} color={c.muted} />
        </Pressable>
      )}
    </View>
  )
}

function Problems({ items }: { items: readonly string[] }) {
  const { c } = useTheme()
  return <>{items.map(x => <Txt key={x} size={12} color={c.danger}>{t(x)}</Txt>)}</>
}

/** Case « Programmer automatiquement » et, cochée, ses comptes, son rythme et ses réglages TikTok. */
export function AutoScheduleBox({ a, hasKey, license }: { a: AutoScheduleState; hasKey: boolean; license?: string | null }) {
  const { c } = useTheme()
  const p = a.prefs
  const on = hasKey && p.on
  const at = autoProblemsAt(a.problems)
  const head = (
    <SwitchRow label={t('Programmer automatiquement')} value={on} disabled={!hasKey} onChange={v => a.set({ on: v })}
      hint={!hasKey ? t(NO_KEY) : on
        ? t('Relus et bons, les clips sont programmés dans les créneaux de clips libres de ces comptes, avec textes et miniature de l’IA.')
        : t('Les clips restent à programmer à la main.')} />
  )
  if (!on) return head
  return (
    <View style={{ gap: space.md }}>
      {head}
      <AutoAccounts a={a} />
      <Problems items={at.accounts} />
      <View style={{ gap: space.sm }}>
        <Txt small bold>{t('Rythme')}</Txt>
        <Row gap={space.sm}>
          <Txt small style={{ flex: 1 }}>{t('Clips par jour')}</Txt>
          <Button title="−" accessibilityLabel={t('Un clip de moins par jour')} disabled={p.perDay <= PER_DAY_MIN}
            onPress={() => a.set({ perDay: clampPerDay(p.perDay - 1) })} />
          <Txt bold style={{ minWidth: 28, textAlign: 'center', fontVariant: ['tabular-nums'] }}>{p.perDay}</Txt>
          <Button title="+" accessibilityLabel={t('Un clip de plus par jour')} disabled={p.perDay >= PER_DAY_MAX}
            onPress={() => a.set({ perDay: clampPerDay(p.perDay + 1) })} />
        </Row>
        <Row gap={space.sm} wrap>
          <TimeField label={t('De')} value={p.from} onChange={from => a.set({ from })} />
          <TimeField label={t('À')} value={p.to} onChange={to => a.set({ to })} />
        </Row>
        <Problems items={at.range} />
        <Txt size={12} muted>{t('Heures de ce téléphone ({tz}). Seuls les clips déjà programmés sur ces comptes comptent pour trouver les créneaux libres.', { tz: a.tz })}</Txt>
      </View>
      <AutoTikTok a={a} problems={at.tiktok} />
      {license !== undefined && !isFreeLicense(license)
        ? <Txt size={12} muted>{t('Vidéo d’un tiers ({license}) : vérifiez que vous avez le droit de la publier.', { license: t(licenseLabel(license) || 'Licence inconnue') })}</Txt>
        : null}
      <Problems items={at.other} />
      {a.creatorProblems.map(x => <Txt key={x} size={12} color={c.danger}>{x}</Txt>)}
    </View>
  )
}

/** Comptes vidéo qui peuvent publier ; un compte d'un autre espace que ceux déjà cochés est grisé. */
function AutoAccounts({ a }: { a: AutoScheduleState }) {
  const { c } = useTheme()
  const p = a.prefs
  return (
    <View style={{ gap: space.sm }}>
      <Txt small bold>{t('Comptes')}</Txt>
      {a.err ? <Msg kind="err">{a.err}</Msg> : null}
      {!a.accounts && !a.err ? <Txt small muted>{t('Lecture des comptes…')}</Txt> : null}
      {a.accounts && !a.accounts.length
        ? <Msg kind="info">{t('Aucun compte vidéo connecté : connectez TikTok, YouTube, Instagram ou une Page Facebook dans « Comptes ».')}</Msg>
        : null}
      {(a.accounts || []).map(x => {
        const k = accountKey(x)
        const { on, other } = autoAccountState(x, p.picked, a.chosen)
        const name = accountName(x, PLATFORM_LABEL)
        return (
          <Pressable key={k} disabled={other} onPress={() => a.set({ picked: on ? p.picked.filter(y => y !== k) : [...p.picked, k] })}
            accessibilityRole="checkbox" accessibilityState={{ checked: on, disabled: other }} accessibilityLabel={`${PLATFORM_LABEL[x.platform]} ${name}`}
            accessibilityHint={other ? t('Autre espace : une publication appartient à un seul espace') : undefined}
            style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: space.sm, minHeight: 52, paddingHorizontal: space.sm,
              borderRadius: radius.md, borderWidth: StyleSheet.hairlineWidth * 2, borderColor: on ? c.primary : c.border,
              backgroundColor: on ? c.surface2 : c.surface, opacity: other ? 0.4 : pressed ? 0.7 : 1 })}>
            <Avatar src={x.avatar_url} name={name} platform={x.platform} size={32} />
            <View style={{ flex: 1, minWidth: 0 }}>
              <Txt small bold numberOfLines={1}>{name}</Txt>
              <Txt size={12} muted numberOfLines={1}>{PLATFORM_LABEL[x.platform]}{x.owner && !x.mine ? ` · ${x.owner}` : ''}</Txt>
            </View>
            {on ? <Icon name="check" size={18} color={c.primary} /> : null}
          </Pressable>
        )
      })}
    </View>
  )
}

/** TikTok : visibilité choisie à chaque fois (aucune proposée), interactions grisées si le créateur les a coupées. */
function AutoTikTok({ a, problems }: { a: AutoScheduleState; problems: readonly string[] }) {
  const p = a.prefs
  const tk = tiktokCreators(a.chosen, a.creators)
  if (!tk.accounts.length) return null
  const ch = tiktokChoices(tk.ready)
  const toggles = [
    ['Commentaires', 'comment', ch.commentOff], ['Duos', 'duet', ch.duetOff], ['Collages', 'stitch', ch.stitchOff],
  ] as const
  return (
    <View style={{ gap: space.sm }}>
      <Txt small bold>{t('TikTok')}</Txt>
      {tk.loading ? <Txt small muted>{t('Lecture des options du compte TikTok…')}</Txt> : null}
      <View accessibilityRole="radiogroup" accessibilityLabel={t('Qui peut voir les clips (obligatoire)')} style={{ gap: 6 }}>
        <Txt small>{t('Qui peut voir les clips (obligatoire)')}</Txt>
        <Row gap={6} wrap>
          {ch.privacy.map(v => (
            <ChoiceChip key={v} label={TIKTOK_PRIVACY[v] ? t(TIKTOK_PRIVACY[v]) : v} selected={p.privacy === v}
              onPress={() => a.set({ privacy: v as TikTokPrivacy })} />
          ))}
        </Row>
        <Problems items={problems} />
      </View>
      {toggles.map(([label, field, off]) => (
        <SwitchRow key={field} label={t(label)} value={!off && p[field]} disabled={off} onChange={v => a.set({ [field]: v } as Partial<AutoPrefs>)} />
      ))}
      {ch.commentOff || ch.duetOff || ch.stitchOff
        ? <Txt size={12} muted>{t('Les options grisées sont désactivées dans les paramètres de votre compte TikTok.')}</Txt> : null}
      <SwitchRow label={t('Contenu généré par IA')} hint={t('TikTok affiche l’étiquette « Généré par IA ».')} value={p.aigc}
        onChange={aigc => a.set({ aigc })} />
      {TikTokLegal ? <TikTokLegal accounts={tk.accounts} opts={{}} /> : null}
    </View>
  )
}
