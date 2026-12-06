// Réglages d'un découpage : ce que fait l'IA, validation des moments, dérush, nombre et durée des clips, sous-titres,
// cadrage, consigne pour Claude et ses idées de consignes. En « Clips + montage », réglages choisis par l'IA et case
// « Programmer automatiquement » (comptes d'un même espace, rythme, visibilité TikTok choisie à la main).
import DateTimePicker, { DateTimePickerAndroid } from '@react-native-community/datetimepicker'
import { getCalendars } from 'expo-localization'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { ActivityIndicator, Platform as RNPlatform, Pressable, StyleSheet, View } from 'react-native'
import {
  DURATIONS, LAYOUT_LABEL, STYLE_LABEL, autoClips, costUsd, fmtTime, fmtUsd, isFreeLicense, licenseLabel, type Layout, type Options, type Source,
  type Style, type SuggestCost, type TikTokPrivacy,
} from '../../../core/clip.ts'
import {
  AI_PICKED, AI_PICKED_FIELDS, NO_KEY, SERIES_PROBLEM, accountKey, autoSchedulePayload, autoScheduleProblems, deviceTimeZone, launchMode,
  parseAutoPrefs, storedAutoPrefs, tiktokChoices, toMin, type AutoPrefs,
} from '../../../core/clip-jobs.ts'
import { claudeReady } from '../../../core/clip-access.ts'
import { creatorInfo, getAccounts, PLATFORM_LABEL, type Account } from '../../../lib/api'
import { TIKTOK_PRIVACY } from '../../../lib/format'
import { ApiError } from '../../../lib/http'
import { locale, t } from '../../../lib/i18n'
import { PLATFORM_UI } from '../../../lib/platforms-ui'
import { Avatar, Button, Chip, Field, Icon, Msg, Row, Seg, Txt } from '../../../ui/kit'
import { radius, space, useTheme } from '../../../ui/theme'
import { Pill, SwitchRow } from '../../admin/ui'
import { clipError, suggest } from '../api'
import type { AutoScheduleState, OptionsFormProps } from '../contracts'
import { loadPref, savePrefText } from '../prefs'
import { accountName, videoAccounts } from '../schedule/schedule-logic'
import {
  PER_DAY_MAX, PER_DAY_MIN, autoAccountState, clampPerDay, durationChoice, durationOf, tiktokCreators, type CreatorResult,
} from './parts-logic'
import { DerushChoice } from './DerushChoice'
import { StylePreview } from './StylePreview'

const COUNTS = [3, 5, 8, 12]
const FRAMINGS: Layout[] = ['auto', 'center', 'blur']
const MONTAGE_MAX = 800
const INSTRUCTIONS_MAX = 1000
const ALL_ACCOUNTS = { org: null, group: null, sel: ['all'] }
const TikTokLegal = PLATFORM_UI.tiktok.LegalNotice
const noKeyText = () => t('Ajoutez une clé Anthropic dans les réglages pour avoir des idées de consignes.')
const modes = () => [
  ['ai', t('Clips + montage'), t('L’IA fait tout : moments, durée, sous-titres, cadrage ou calques, suivi, relecture du rendu.')],
  ['simple', t('Clips seulement'), t('Les meilleurs moments, cadrés simplement ; montage par l’IA à la demande, clip par clip.')],
] as const

function Section({ label, children }: { label: string; children: ReactNode }) {
  return <View style={{ gap: space.sm }}><Txt small bold>{label}</Txt>{children}</View>
}

function ModeChoice({ value, hasKey, onChange }: { value: 'ai' | 'simple'; hasKey: boolean; onChange(v: 'ai' | 'simple'): void }) {
  const { c } = useTheme()
  return (
    <View accessibilityRole="radiogroup" accessibilityLabel={t('Ce que fait l’IA')} style={{ flexDirection: 'row', gap: space.sm }}>
      {modes().map(([k, title, text]) => {
        const on = value === k
        const off = k === 'ai' && !hasKey
        return (
          <Pressable key={k} onPress={() => onChange(k)} disabled={off} accessibilityRole="radio" accessibilityState={{ checked: on, disabled: off }}
            style={({ pressed }) => ({ flex: 1, gap: 4, padding: space.md, borderRadius: radius.md, opacity: off ? 0.5 : pressed ? 0.75 : 1,
              borderWidth: on ? 2 : StyleSheet.hairlineWidth * 2, borderColor: on ? c.primary : c.border, backgroundColor: on ? c.infoBg : c.surface })}>
            <Txt small bold>{title}</Txt>
            <Txt size={12} muted>{text}</Txt>
          </Pressable>
        )
      })}
    </View>
  )
}

function autoHint(duration: number | null, minSec: number): string {
  if (!duration) return t('Selon la durée de la vidéo : 3 clips pour 2 min, 6 pour 10 min, 11 pour 30 min, 15 au-delà d’une heure. Claude ne garde que les moments qui le méritent.')
  const n = autoClips(duration, minSec)
  const vars = { n, duration: fmtTime(duration) }
  return n > 1
    ? t('Selon la durée : {n} clips au plus pour cette vidéo ({duration}). Claude ne garde que les moments qui le méritent.', vars)
    : t('Selon la durée : {n} clip au plus pour cette vidéo ({duration}). Claude ne garde que les moments qui le méritent.', vars)
}

export function OptionsForm({ value, onChange, settings, duration, withInstructions = true, source, jobId, onCost, disabled, auto }: OptionsFormProps) {
  const set = (p: Partial<Options>) => onChange({ ...value, ...p })
  const hasKey = !settings || claudeReady(settings)
  const mode = launchMode(value, hasKey)
  const byAi = withInstructions && mode === 'ai'
  const review = value.review ?? true
  const choice = durationChoice(value.min_sec, value.max_sec)
  const durations: [string, string][] = [
    ...DURATIONS.map(([l], i): [string, string] => [String(i), t(l)]),
    ...(choice === 'autre' ? [['autre', t('{min}–{max} s', { min: value.min_sec, max: value.max_sec })] as [string, string]] : []),
  ]
  return (
    <View pointerEvents={disabled ? 'none' : 'auto'} style={{ gap: space.lg, opacity: disabled ? 0.5 : 1 }}>
      {withInstructions ? (
        <Section label={t('Ce que fait l’IA')}>
          <ModeChoice value={mode} hasKey={hasKey} onChange={montage => set({ montage })} />
          {!hasKey ? <Txt size={12} muted>{t(NO_KEY)}</Txt> : null}
          {mode === 'ai' ? (
            <Field label={t('Consigne de montage')} maxLength={MONTAGE_MAX} value={value.montage_instructions || ''}
              onChangeText={montage_instructions => set({ montage_instructions })}
              hint={t('Facultatif, pour tous les clips. Ex. : « tête en rond dans un coin, jeu en plein écran ».')} />
          ) : null}
        </Section>
      ) : null}
      <SwitchRow label={t('Je valide les moments avant le rendu')} value={review} onChange={v => set({ review: v })} disabled={disabled}
        hint={review
          ? t('Revue clip par clip dans le studio : vous validez, modifiez ou supprimez chaque clip ; il est créé dès qu’il est validé.')
          : t('Tout automatique : les clips sont rendus directement.')} />
      <DerushChoice value={value.derush} onChange={derush => set({ derush })} />
      {byAi ? <AiPicked /> : (
        <>
          <Section label={t('Nombre de clips')}>
            <Seg label={t('Nombre de clips')} value={value.clips} options={[[0, t('Auto')], ...COUNTS.map((n): [number, string] => [n, String(n)])]} onChange={clips => set({ clips })} />
            {value.clips === 0 ? <Txt size={12} muted>{autoHint(duration, value.min_sec)}</Txt> : null}
          </Section>
          <Section label={t('Durée de chaque clip')}>
            <Seg label={t('Durée de chaque clip')} value={choice} options={durations}
              onChange={v => { const d = durationOf(v); if (d) set(d) }} />
          </Section>
          <Section label={t('Sous-titres')}>
            <Seg<Style> label={t('Style des sous-titres')} value={value.style}
              options={(Object.entries(STYLE_LABEL) as [Style, string][]).map(([k, l]) => [k, t(l)])} onChange={style => set({ style })} />
            <StylePreview style={value.style} />
          </Section>
          <Section label={t('Cadrage 9:16')}>
            <Seg<Layout> label={t('Cadrage')} value={value.layout} options={FRAMINGS.map(l => [l, t(LAYOUT_LABEL[l])])} onChange={layout => set({ layout })} />
          </Section>
        </>
      )}
      {withInstructions && hasKey ? (
        <Field label={t('Consigne pour Claude')} multiline maxLength={INSTRUCTIONS_MAX} value={value.instructions || ''}
          onChangeText={instructions => set({ instructions })}
          hint={t('Facultatif. Ex. : « les moments drôles », « les conseils concrets », « en anglais ».')} />
      ) : null}
      {withInstructions && hasKey && source
        ? <Ideas source={source} jobId={jobId} onCost={onCost} onPick={instructions => set({ instructions })} />
        : null}
      {withInstructions && auto && (mode === 'ai' || !hasKey) ? <AutoScheduleBox a={auto} hasKey={hasKey} license={source?.license} /> : null}
    </View>
  )
}

/** « Clips + montage » : ces réglages sont décidés par l'IA, clip par clip. */
function AiPicked() {
  const { c } = useTheme()
  return (
    <View accessibilityRole="summary" accessibilityLabel={t('Réglages choisis par l’IA')}
      style={{ gap: space.sm, padding: space.md, borderRadius: radius.md, backgroundColor: c.infoBg }}>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', rowGap: space.sm }}>
        {AI_PICKED_FIELDS.map(l => (
          <View key={l} style={{ width: '50%', gap: 4, paddingRight: space.sm }}>
            <Txt small>{t(l)}</Txt>
            <Pill tone="info">{t(AI_PICKED)}</Pill>
          </View>
        ))}
      </View>
      <Txt size={12} muted>{t('Pour chaque clip, l’IA regarde ce qui est affiché (texte incrusté, score, visages…) et choisit, puis relit le rendu. Vos consignes priment.')}</Txt>
    </View>
  )
}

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
          style={({ pressed }) => ({ minHeight: 44, paddingHorizontal: 12, borderRadius: radius.md, borderWidth: StyleSheet.hairlineWidth * 2,
            borderColor: c.borderStrong, backgroundColor: c.surface, flexDirection: 'row', alignItems: 'center', gap: 6, opacity: pressed ? 0.7 : 1 })}>
          <Txt small>{value}</Txt>
          <Icon name="down" size={14} color={c.muted} />
        </Pressable>
      )}
    </View>
  )
}

/** Case « Programmer automatiquement » et, cochée, ses comptes, son rythme et ses réglages TikTok. */
function AutoScheduleBox({ a, hasKey, license }: { a: AutoScheduleState; hasKey: boolean; license?: string | null }) {
  const { c } = useTheme()
  const p = a.prefs
  const on = hasKey && p.on
  const head = (
    <SwitchRow label={t('Programmer automatiquement')} value={on} disabled={!hasKey} onChange={v => a.set({ on: v })}
      hint={!hasKey ? t(NO_KEY) : on
        ? t('Relus et bons, les clips sont programmés dans les créneaux de clips libres de ces comptes, avec textes et miniature de l’IA.')
        : t('Les clips restent à programmer à la main.')} />
  )
  const box = { gap: space.md, padding: space.md, borderRadius: radius.md, borderWidth: StyleSheet.hairlineWidth * 2, borderColor: c.border }
  if (!on) return <View style={box}>{head}</View>
  const rangeBad = a.problems.includes(SERIES_PROBLEM.range)
  return (
    <View style={box}>
      {head}
      <AutoAccounts a={a} />
      <View style={{ gap: space.sm }}>
        <Txt small bold>{t('Rythme')}</Txt>
        <Row gap={space.sm}>
          <Txt small style={{ flex: 1 }}>{t('Clips par jour')}</Txt>
          <Button small title="−" accessibilityLabel={t('Un clip de moins par jour')} disabled={p.perDay <= PER_DAY_MIN}
            onPress={() => a.set({ perDay: clampPerDay(p.perDay - 1) })} />
          <Txt bold style={{ minWidth: 28, textAlign: 'center', fontVariant: ['tabular-nums'] }}>{p.perDay}</Txt>
          <Button small title="+" accessibilityLabel={t('Un clip de plus par jour')} disabled={p.perDay >= PER_DAY_MAX}
            onPress={() => a.set({ perDay: clampPerDay(p.perDay + 1) })} />
        </Row>
        <Row gap={space.sm} wrap>
          <TimeField label={t('De')} value={p.from} onChange={from => a.set({ from })} />
          <TimeField label={t('À')} value={p.to} onChange={to => a.set({ to })} />
        </Row>
        {rangeBad ? <Txt size={12} color={c.danger}>{t(SERIES_PROBLEM.range)}</Txt> : null}
        <Txt size={12} muted>{t('Heures de ce téléphone ({tz}). Seuls les clips déjà programmés sur ces comptes comptent pour trouver les créneaux libres.', { tz: a.tz })}</Txt>
      </View>
      <AutoTikTok a={a} />
      {license !== undefined && !isFreeLicense(license)
        ? <Txt size={12} muted>{t('Vidéo d’un tiers ({license}) : vérifiez que vous avez le droit de la publier.', { license: t(licenseLabel(license) || 'Licence inconnue') })}</Txt>
        : null}
      {a.problems.filter(x => x !== SERIES_PROBLEM.range).map(x => <Txt key={x} size={12} color={c.danger}>{t(x)}</Txt>)}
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
function AutoTikTok({ a }: { a: AutoScheduleState }) {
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
            <Chip key={v} label={TIKTOK_PRIVACY[v] ? t(TIKTOK_PRIVACY[v]) : v} selected={p.privacy === v}
              onPress={() => a.set({ privacy: v as TikTokPrivacy })} />
          ))}
        </Row>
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

type Idea = { label: string; instruction: string }

/** « ✨ Idées de l'IA » : Claude lit le titre, la description, les chapitres et la miniature, et propose des consignes. */
function Ideas({ source, jobId, onCost, onPick }: {
  source: Source; jobId?: string; onCost?(c: SuggestCost): void; onPick(instruction: string): void
}) {
  const { c } = useTheme()
  const [items, setItems] = useState<Idea[] | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [cost, setCost] = useState(0)
  const ask = async () => {
    setBusy(true); setErr('')
    try {
      const r = await suggest(source, jobId)
      setItems(r.items); setCost(n => n + (costUsd(r.cost) ?? 0)); onCost?.(r.cost)
    } catch (e) {
      setErr(e instanceof ApiError && e.status === 409 ? noKeyText() : clipError(e))
    } finally { setBusy(false) }
  }
  return (
    <View style={{ gap: space.sm }}>
      <Button small title={busy ? t('Claude regarde la vidéo…') : items ? t('✨ Autres idées') : t('✨ Idées de l’IA pour cette vidéo')}
        onPress={ask} disabled={busy} style={{ alignSelf: 'flex-start' }} />
      {busy ? <ActivityIndicator color={c.muted} style={{ alignSelf: 'flex-start' }} /> : null}
      {err ? <Msg kind="err">{err}</Msg> : null}
      {cost > 0 ? <Txt size={12} muted>{t('Idées : {cost}', { cost: fmtUsd(cost) })}</Txt> : null}
      {items ? (
        <View accessibilityRole="list" accessibilityLabel={t('Idées de consignes')} style={{ gap: 6 }}>
          {items.map(i => (
            <Pressable key={i.instruction} onPress={() => onPick(i.instruction)} accessibilityRole="button" accessibilityHint={i.instruction}
              style={({ pressed }) => ({ gap: 2, padding: space.md, borderRadius: radius.md, borderWidth: StyleSheet.hairlineWidth * 2,
                borderColor: c.border, backgroundColor: pressed ? c.surface2 : c.surface })}>
              <Txt small bold>{i.label}</Txt>
              <Txt size={12} muted>{i.instruction}</Txt>
            </Pressable>
          ))}
        </View>
      ) : null}
    </View>
  )
}
