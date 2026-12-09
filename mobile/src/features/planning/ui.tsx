// Petits composants du planning et de la nouvelle publication (ligne, pastille, cases, date et heure).
import DateTimePicker, { DateTimePickerAndroid } from '@react-native-community/datetimepicker'
import * as Haptics from 'expo-haptics'
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { AppState, Platform as RNPlatform, Pressable, ScrollView, StyleSheet, View, type ScrollViewInstance } from 'react-native'
import { PLATFORM_LABEL, type CalendarItem, type Group } from '../../lib/api'
import { fmtTime, short } from '../../lib/format'
import { locale, t } from '../../lib/i18n'
import { Card, Icon, PlatformLogo, Row, Txt, groupHex } from '../../ui/kit'
import { radius, space, useTheme } from '../../ui/theme'
import { daySlots, earliestSlot, toSlot } from './compose'
import { can } from '../../lib/platforms'
import { isTrial, PILL_LABEL, pillOf, rowNote, rowSide, shortTitle, type Pill, type PlanGroup } from './calendar'
import { rowBadge, rowRemoved } from './menu'

const label = (p: CalendarItem['platform']) => PLATFORM_LABEL[p]

/** Pastille d'une plateforme : plein = publiée, pointillé = programmée, rouge = échec, orange pointillé = brouillon TikTok. */
export function PlatformPill({ item, pill, withLabel = true }: { item: CalendarItem; pill?: Pill; withLabel?: boolean }) {
  const { c } = useTheme()
  const p = pill || pillOf(item)
  const color = p === 'failed' ? c.danger : p === 'draft' || p === 'manual' ? c.warn : p === 'planned' ? c.muted : c.text
  return (
    <View style={{ flexDirection: 'row', alignItems: 'center', gap: 5, paddingHorizontal: withLabel ? 8 : 4, height: 26, borderRadius: 999,
      borderWidth: 1.5, borderStyle: p === 'planned' || p === 'draft' || p === 'manual' ? 'dashed' : 'solid', borderColor: color, backgroundColor: c.surface }}>
      <PlatformLogo platform={item.platform} size={14} />
      {withLabel ? <Txt size={12} bold color={color} numberOfLines={1}>{label(item.platform)}</Txt> : null}
    </View>
  )
}

/** Œuvre protégée ou droits inconnus sur une des publications de la ligne. */
const risky = (g: PlanGroup) => g.items.some(i => i.kind === 'target' && (i.rights === 'protected' || i.rights === 'unknown'))

/** Libellé accessible d'une ligne (comme rowLabel de calendar.ts, traduit). */
function rowA11y(g: PlanGroup, time: string, title: string, groupName?: string | null, nature?: string | null): string {
  const list = g.items.map(i => `${label(i.platform)} ${t(PILL_LABEL[pillOf(i)])}`).join(', ')
  const head = nature ? `${title} (${nature})` : title
  return groupName ? t('{time}, {title}, groupe {group} : {list}', { time, title: head, group: groupName, list }) : t('{time}, {title} : {list}', { time, title: head, list })
}

/** Action d'accessibilité qui ouvre le menu : « longpress » (TalkBack : toucher deux fois et maintenir) sur Android,
 *  action personnalisée « menu » (rotor « Actions » de VoiceOver) sur iOS. */
const MENU_A11Y = RNPlatform.OS === 'android' ? 'longpress' : 'menu'

/** Une ligne du planning : heure, titre, pastilles, marque de nature (image, texte, carrousel), « Média supprimé », bordure gauche à la
 *  couleur du groupe. `onMenu` : menu d'actions (appui long, ou action d'accessibilité « Actions ») ; absent (rien
 *  d'autre qu'« Ouvrir », rôle « viewer ») : l'appui long ouvre la fiche comme un appui. */
export function PlanRow({ g, group, onPress, onMenu }: { g: PlanGroup; group: Group | null; onPress: () => void; onMenu?: () => void }) {
  const { c } = useTheme()
  const title = shortTitle(g.title) || t('Sans titre')
  const side = rowSide(g, short)
  const note = rowNote(g, label)
  // Reels d'essai (plateformes `trials` du registre partagé) : une seule pastille, avec le nombre de versions.
  const isTrialOf = (i: CalendarItem) => can(i.platform, 'trials') && isTrial(i)
  const trials = g.items.filter(isTrialOf)
  // Nature (GET /calendar → post_kind) : « Image », « Texte », « Carrousel · 3 éléments » ; rien pour une vidéo.
  const b = rowBadge(g)
  const nature = b ? t(b.key, { n: b.n ?? '' }) : null
  const removedKey = rowRemoved(g)
  const removed = removedKey ? t(removedKey) : null
  const press = () => { Haptics.selectionAsync().catch(() => {}); onPress() }
  return (
    <Pressable onPress={press} onLongPress={onMenu} delayLongPress={350} accessibilityRole="button"
      accessibilityLabel={rowA11y(g, fmtTime(g.at), title, group?.name, [nature, removed].filter(Boolean).join(', ') || null)}
      accessibilityHint={onMenu ? t('Ouvre le détail. Appui long : autres actions.') : t('Ouvre le détail')}
      accessibilityActions={onMenu ? [{ name: 'activate' }, { name: MENU_A11Y, label: t('Actions') }] : undefined}
      onAccessibilityAction={onMenu ? e => {
        const n = e.nativeEvent.actionName
        if (n === 'activate') press()
        else if (n === 'longpress' || n === 'menu') onMenu()
      } : undefined}
      style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 64, paddingVertical: space.md,
        paddingLeft: space.md, paddingRight: space.md, backgroundColor: pressed ? c.surface2 : c.surface, borderRadius: radius.md,
        borderWidth: StyleSheet.hairlineWidth * 2, borderColor: c.border, borderLeftWidth: 5, borderLeftColor: group ? groupHex(group.color) : c.borderStrong })}>
      <Txt bold size={14} style={{ width: 46, fontVariant: ['tabular-nums'] }}>{fmtTime(g.at)}</Txt>
      <View style={{ flex: 1, minWidth: 0, gap: 6 }}>
        <Txt bold numberOfLines={1}>{risky(g) ? '⚠️ ' : ''}{title}</Txt>
        <Row gap={5} wrap>
          {g.items.filter(i => !isTrialOf(i) || i === trials[0]).map(i => <PlatformPill key={`${i.kind}-${i.id}`} item={i} />)}
          {trials.length > 1 ? <Txt size={12} bold color={c.accent}>{t('essai ×{n}', { n: trials.length })}</Txt> : null}
          {nature ? (
            <View style={{ paddingHorizontal: 8, height: 26, borderRadius: 999, justifyContent: 'center', backgroundColor: c.surface2 }}>
              <Txt size={12} bold color={c.muted} numberOfLines={1}>{nature}</Txt>
            </View>
          ) : null}
          {removed ? (
            <View style={{ paddingHorizontal: 8, height: 26, borderRadius: 999, justifyContent: 'center', backgroundColor: c.warnBg }}>
              <Txt size={12} bold color={c.warn} numberOfLines={1}>{removed}</Txt>
            </View>
          ) : null}
        </Row>
        {note ? <Txt size={12} color={note.tone === 'danger' ? c.danger : c.warn} numberOfLines={2}>{t(note.text)}</Txt> : null}
      </View>
      {side.text ? <Txt size={12} bold={side.err} color={side.err ? c.danger : c.muted} style={{ maxWidth: 84, textAlign: 'right' }}>{t(side.text)}</Txt> : null}
      <View style={{ alignSelf: 'stretch', alignItems: 'center', justifyContent: side.views ? 'space-between' : 'center', minWidth: 32 }}>
        <Icon name="right" size={16} color={c.faint} />
        {side.views ? (
          <View accessible accessibilityLabel={t('{n} vues', { n: side.views })} style={{ flexDirection: 'row', alignItems: 'center', gap: 3 }}>
            <Icon name="eye" size={12} color={c.muted} />
            <Txt size={11} color={c.muted} style={{ fontVariant: ['tabular-nums'] }}>{side.views}</Txt>
          </View>
        ) : null}
      </View>
    </Pressable>
  )
}

/** Carte avec un titre (sections de la nouvelle publication). */
export function Section({ title, aside, children }: { title: string; aside?: ReactNode; children: ReactNode }) {
  return (
    <Card style={{ gap: space.md }}>
      <Row style={{ justifyContent: 'space-between' }}>
        <Txt bold size={17} accessibilityRole="header">{title}</Txt>
        {typeof aside === 'string' ? <Txt small muted numberOfLines={1} style={{ flexShrink: 1, textAlign: 'right' }}>{aside}</Txt> : aside}
      </Row>
      {children}
    </Card>
  )
}

/** Case à cocher (ou bouton radio) tactile, 44 px au moins. */
export function Check({ label: text, checked, onChange, disabled, hint, radio }:
  { label: ReactNode; checked: boolean; onChange: (v: boolean) => void; disabled?: boolean; hint?: string; radio?: boolean }) {
  const { c } = useTheme()
  return (
    <Pressable onPress={() => { if (disabled) return; Haptics.selectionAsync().catch(() => {}); onChange(radio ? true : !checked) }} disabled={disabled}
      accessibilityRole={radio ? 'radio' : 'checkbox'} accessibilityState={{ checked, disabled: !!disabled }}
      accessibilityLabel={typeof text === 'string' ? text : undefined} accessibilityHint={hint}
      style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'flex-start', gap: space.md, minHeight: 44, paddingVertical: 10, opacity: disabled ? 0.45 : pressed ? 0.7 : 1 })}>
      <View style={{ width: 22, height: 22, borderRadius: radio ? 11 : 6, marginTop: 1, borderWidth: 2, borderColor: checked ? c.primary : c.borderStrong,
        backgroundColor: checked && !radio ? c.primary : 'transparent', alignItems: 'center', justifyContent: 'center' }}>
        {checked ? (radio ? <View style={{ width: 10, height: 10, borderRadius: 5, backgroundColor: c.primary }} />
          : <Icon name="check" size={14} color={c.onPrimary} strokeWidth={3} />) : null}
      </View>
      <View style={{ flex: 1, gap: 2 }}>
        {typeof text === 'string' ? <Txt>{text}</Txt> : text}
        {hint ? <Txt small muted>{hint}</Txt> : null}
      </View>
    </Pressable>
  )
}

/** Choix parmi quelques valeurs, en pastilles (remplace un <select>). */
export function Choice<T extends string>({ label: text, value, options, onChange, disabled, isDisabled }:
  { label: string; value: T; options: [T, string][]; onChange: (v: T) => void; disabled?: boolean; isDisabled?: (v: T) => boolean }) {
  const { c } = useTheme()
  return (
    <View style={{ gap: 6 }} accessibilityRole="radiogroup" accessibilityLabel={text}>
      <Txt small bold>{text}</Txt>
      <Row gap={8} wrap>
        {options.map(([v, l]) => {
          const on = v === value, off = disabled || !!isDisabled?.(v)
          return (
            <Pressable key={v} onPress={() => { if (off) return; Haptics.selectionAsync().catch(() => {}); onChange(v) }} disabled={off}
              accessibilityRole="radio" accessibilityState={{ checked: on, disabled: off }} accessibilityLabel={l}
              style={({ pressed }) => ({ minHeight: 44, paddingHorizontal: 14, borderRadius: radius.md, justifyContent: 'center',
                backgroundColor: on ? c.ink : c.surface, borderWidth: StyleSheet.hairlineWidth * 2, borderColor: on ? c.ink : c.borderStrong,
                opacity: off ? 0.4 : pressed ? 0.7 : 1 })}>
              <Txt small bold={on} color={on ? c.onInk : c.text}>{l}</Txt>
            </Pressable>
          )
        })}
      </Row>
    </View>
  )
}

const fmtDay = (d: Date) => d.toLocaleDateString(locale(), { weekday: 'short', day: 'numeric', month: 'short' })
const fmtHour = (d: Date) => d.toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' })

/** Jour et heure : sélecteurs compacts sur iOS, boîtes de dialogue sur Android. */
/** Jour + créneau de 15 minutes (00, 15, 30, 45). Aujourd'hui : seulement à partir de 15 minutes après maintenant. */
export function DateTimeField({ label: text, value, onChange, disabled }:
  { label?: string; value: Date; onChange: (d: Date) => void; disabled?: boolean; minimumDate?: Date }) {
  const { c, dark } = useTheme()
  const [now, setNow] = useState(() => new Date())
  // Relu chaque minute : un créneau devenu trop proche disparaît, et la valeur passe au suivant.
  useEffect(() => { const t = setInterval(() => setNow(new Date()), 60e3); return () => clearInterval(t) }, [])
  const first = earliestSlot(now)
  // Heure devenue trop proche (l'écran est resté ouvert) : on ne la change pas en silence, l'écran prévient (voir TooSoon).
  const dayKey = value.toDateString()
  const firstMs = first.getTime()
  const slots = useMemo(() => daySlots(value, now), [dayKey, firstMs]) // eslint-disable-line react-hooks/exhaustive-deps -- value comparée par jour et now par premier créneau : la liste ne se recalcule que si l'un d'eux change, pas à chaque Date neuve
  const pickDay = (d: Date | undefined) => { if (d) onChange(toSlot(merge(value, d, 'date'), now)) }
  const ref = useRef<ScrollViewInstance>(null)
  const idx = slots.findIndex(x => x.getTime() === value.getTime())
  const CHIP = 64
  useEffect(() => { if (idx >= 0) ref.current?.scrollTo({ x: Math.max(0, idx * (CHIP + 8) - CHIP), animated: false }) }, [idx, dayKey])

  const day = RNPlatform.OS === 'ios' ? (
    <DateTimePicker value={value} mode="date" display="compact" locale={locale()} minimumDate={first} disabled={disabled}
      themeVariant={dark ? 'dark' : 'light'} accentColor={c.primary} accessibilityLabel={t('{label} : jour', { label: text || t('Date') })}
      onValueChange={(_, d) => pickDay(d)} />
  ) : (
    <Pressable onPress={() => { if (!disabled) DateTimePickerAndroid.open({ value, mode: 'date', minimumDate: first, onValueChange: (_, d) => pickDay(d) }) }}
      disabled={disabled} accessibilityRole="button" accessibilityLabel={t('Jour : {day}', { day: fmtDay(value) })}
      style={({ pressed }) => ({ alignSelf: 'flex-start', minHeight: 44, borderRadius: radius.md, borderWidth: StyleSheet.hairlineWidth * 2, borderColor: c.borderStrong,
        backgroundColor: c.surface, flexDirection: 'row', alignItems: 'center', gap: 8, paddingHorizontal: 12, opacity: disabled ? 0.45 : pressed ? 0.7 : 1 })}>
      <Icon name="calendar" size={18} color={c.muted} /><Txt>{fmtDay(value)}</Txt><Icon name="down" size={16} color={c.muted} />
    </Pressable>
  )
  return (
    <View style={{ gap: 8, opacity: disabled ? 0.45 : 1 }}>
      {text ? <Txt small bold>{text}</Txt> : null}
      {day}
      <ScrollView ref={ref} horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 8, paddingVertical: 2 }}
        accessibilityLabel={t('{label} : créneaux de 15 minutes', { label: text || t('Heure') })}>
        {slots.map(t => {
          const on = t.getTime() === value.getTime()
          return (
            <Pressable key={t.getTime()} disabled={disabled} onPress={() => { Haptics.selectionAsync().catch(() => {}); onChange(t) }}
              accessibilityRole="radio" accessibilityState={{ checked: on }} accessibilityLabel={fmtHour(t)}
              style={({ pressed }) => ({ width: CHIP, minHeight: 44, borderRadius: radius.md, alignItems: 'center', justifyContent: 'center',
                backgroundColor: on ? c.primary : c.surface, borderWidth: on ? 0 : StyleSheet.hairlineWidth * 2, borderColor: c.borderStrong, opacity: pressed ? 0.7 : 1 })}>
              <Txt bold={on} color={on ? c.onPrimary : c.text}>{fmtHour(t)}</Txt>
            </Pressable>
          )
        })}
      </ScrollView>
      {value.toDateString() === now.toDateString() ? <Txt size={12} muted>{t('Aujourd’hui : au plus tôt {time} (15 minutes d’avance).', { time: fmtHour(first) })}</Txt> : null}
    </View>
  )
}

/** Heure actuelle, relue chaque minute et au retour dans l'app. */
export function useNow(): Date {
  const [now, setNow] = useState(() => new Date())
  useEffect(() => {
    const t = setInterval(() => setNow(new Date()), 30e3)
    const sub = AppState.addEventListener('change', st => { if (st === 'active') setNow(new Date()) })
    return () => { clearInterval(t); sub.remove() }
  }, [])
  return now
}

/** Heure prévue passée ou à moins de 15 minutes : prévenir, et proposer le prochain créneau ou de publier tout de suite. */
export function TooSoon({ at, now, onNext, onNow }: { at: Date; now: Date; onNext: (d: Date) => void; onNow?: () => void }) {
  const { c } = useTheme()
  const next = earliestSlot(now)
  if (at.getTime() >= next.getTime()) return null
  return (
    <View accessibilityRole="alert" style={{ gap: space.sm, padding: space.md, borderRadius: radius.md, backgroundColor: c.warnBg, borderWidth: 1, borderColor: c.warn }}>
      <Txt bold color={c.warn}>{t('Attention : il est {time}', { time: fmtHour(now) })}</Txt>
      <Txt small>
        {t(at.getTime() <= now.getTime()
          ? 'L’heure prévue ({when}) est déjà passée : il faut 15 minutes d’avance au minimum.'
          : 'L’heure prévue ({when}) est trop proche : il faut 15 minutes d’avance au minimum.',
        { when: `${fmtHour(at)}${at.toDateString() !== now.toDateString() ? `, ${fmtDay(at)}` : ''}` })}
      </Txt>
      <Row gap={space.sm} wrap>
        <Pressable onPress={() => onNext(next)} accessibilityRole="button"
          style={({ pressed }) => ({ minHeight: 40, paddingHorizontal: 12, borderRadius: radius.md, backgroundColor: c.primary, justifyContent: 'center', opacity: pressed ? 0.8 : 1 })}>
          <Txt small bold color={c.onPrimary}>{t('Planifier à {time}', { time: fmtHour(next) })}</Txt>
        </Pressable>
        {onNow ? (
          <Pressable onPress={onNow} accessibilityRole="button"
            style={({ pressed }) => ({ minHeight: 40, paddingHorizontal: 12, borderRadius: radius.md, borderWidth: StyleSheet.hairlineWidth * 2, borderColor: c.borderStrong, backgroundColor: c.surface, justifyContent: 'center', opacity: pressed ? 0.7 : 1 })}>
            <Txt small bold>{t('Publier maintenant')}</Txt>
          </Pressable>
        ) : null}
      </Row>
    </View>
  )
}

function merge(base: Date, picked: Date | undefined, part: 'date' | 'time'): Date {
  if (!picked) return base
  const d = new Date(base)
  if (part === 'date') d.setFullYear(picked.getFullYear(), picked.getMonth(), picked.getDate())
  else d.setHours(picked.getHours(), picked.getMinutes(), 0, 0)
  return d
}
