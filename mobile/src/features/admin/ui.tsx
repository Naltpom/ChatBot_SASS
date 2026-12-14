// Pièces communes des écrans d'administration de l'app (app/admin/*) : rubriques, pastilles d'état, carré d'icône,
// chargement avec re-vérification, ouverture d'une page d'administration sur le site, courbe du stockage des médias,
// confirmation d'un quota de stockage abaissé, barre d'onglets d'une fiche, réglage compact à deux ou trois états, logo d'un
// réseau.
// Hors de app/ : expo-router ferait sinon de ce fichier un écran.
import * as WebBrowser from 'expo-web-browser'
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { Pressable, StyleSheet, Switch, View } from 'react-native'
import Svg, { Polygon, Polyline } from 'react-native-svg'
import { API_URL, call } from '../../lib/http'
import { isPlatform } from '../../lib/platforms'
import { locale, t } from '../../lib/i18n'
import { Chip, Icon, Msg, PlatformLogo, Row, Skeleton, Txt, type IconName } from '../../ui/kit'
import { showDialog } from '../../ui/dialog'
import { GROUP_HEX, radius, space, useTheme } from '../../ui/theme'
import { getStorageQuotaImpact, getStorageSeries, type AdminApp, type QuotaUsage } from '../../lib/api-admin'
import type { AdminStorageSeries } from '../../core/socle/types.ts'
import { STORAGE_DEFAULT_RANGE, STORAGE_RANGES, confirmLoweredQuota, curvePoints, sizeText } from '../../core/socle/storage.ts'
import { APP_SHORT, appName, kindLabel, quotaSource, quotaTone, quotaValue, type Tone } from './logic'
import { TwitchLogo } from '../accounts/TwitchLogo'
import { adminCall, adminError } from './stepup'

/** Rubriques de l'administration, dans l'ordre du site. `web` : seulement sur le site (ouverte dans le navigateur). */
export const SECTIONS: { key: string; to: string; label: string; icon: IconName; color: string; web?: boolean }[] = [
  { key: 'stories', to: '/admin/stories', label: 'User stories', icon: 'list', color: GROUP_HEX.purple },
  { key: 'news', to: '/admin/news', label: 'Nouveautés', icon: 'star', color: GROUP_HEX.amber },
  { key: 'users', to: '/admin/users', label: 'Utilisateurs', icon: 'users', color: GROUP_HEX.teal },
  { key: 'diffusion', to: '/admin/diffusion', label: 'Diffusion par plateforme', icon: 'calendar', color: GROUP_HEX.blue },
  { key: 'notifications', to: '/admin/notifications', label: 'Niveaux des notifications', icon: 'bell', color: GROUP_HEX.orange },
  { key: 'legal', to: '/admin/legal', label: 'Textes légaux', icon: 'shield', color: GROUP_HEX.indigo },
  { key: 'rgpd', to: '/admin/rgpd', label: 'RGPD : effacer un compte', icon: 'trash', color: GROUP_HEX.red },
  { key: 'proto-cut', to: '/clip', label: 'Clip Maker', icon: 'video', color: GROUP_HEX.pink },
]

export function useToneColor() {
  const { c } = useTheme()
  return (tone: Tone) => ({ ok: c.ok, warn: c.warn, danger: c.danger, muted: c.muted, info: GROUP_HEX.blue, purple: GROUP_HEX.purple }[tone])
}

/** Pastille d'état colorée (« Publiée », « Brouillon », « En cours »…). */
export function Pill({ tone = 'muted', dot, children }: { tone?: Tone; dot?: boolean; children: ReactNode }) {
  const color = useToneColor()(tone)
  return (
    <View style={{ flexDirection: 'row', alignItems: 'center', gap: 5, alignSelf: 'flex-start', paddingHorizontal: 8, paddingVertical: 3,
      borderRadius: 999, backgroundColor: `${color}1F` }}>
      {dot ? <View style={{ width: 6, height: 6, borderRadius: 3, backgroundColor: color }} /> : null}
      <Txt size={12} bold color={color} numberOfLines={1}>{children}</Txt>
    </View>
  )
}

/** Carré d'icône coloré d'une rubrique. */
export function SectionIcon({ icon, color, size = 40 }: { icon: IconName; color: string; size?: number }) {
  return (
    <View style={{ width: size, height: size, borderRadius: size * 0.3, backgroundColor: `${color}22`, alignItems: 'center', justifyContent: 'center' }}>
      <Icon name={icon} size={Math.round(size * 0.5)} color={color} />
    </View>
  )
}

/** Interrupteur avec libellé et explication. */
export function SwitchRow({ label, hint, value, onChange, disabled }: { label: string; hint?: string | null; value: boolean; onChange: (v: boolean) => void; disabled?: boolean }) {
  const { c } = useTheme()
  return (
    <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 48 }}>
      <View style={{ flex: 1, minWidth: 0 }}>
        <Txt>{label}</Txt>
        {hint ? <Txt size={12} muted>{hint}</Txt> : null}
      </View>
      <Switch value={value} onValueChange={onChange} disabled={disabled} accessibilityLabel={label}
        trackColor={{ true: c.primary, false: c.surface3 }} thumbColor="#fff" />
    </View>
  )
}

/** Barre empilée (répartition d'un total). */
export function StackBar({ parts }: { parts: { value: number; color: string }[] }) {
  const { c } = useTheme()
  const total = parts.reduce((n, p) => n + p.value, 0)
  return (
    <View style={{ flexDirection: 'row', height: 8, borderRadius: 4, overflow: 'hidden', backgroundColor: c.surface2, gap: total ? 2 : 0 }}>
      {parts.filter(p => p.value).map((p, i) => <View key={i} style={{ flexGrow: p.value, backgroundColor: p.color }} />)}
    </View>
  )
}

/** Barre de progression fine. */
export function Bar({ value, max, color }: { value: number; max: number; color?: string }) {
  const { c } = useTheme()
  const pct = max ? Math.min(100, Math.round((value / max) * 100)) : 0
  return (
    <View style={{ height: 6, borderRadius: 3, backgroundColor: c.surface2, overflow: 'hidden' }}>
      <View style={{ width: `${pct}%`, height: '100%', backgroundColor: color || c.primary }} />
    </View>
  )
}

export const hairline = StyleSheet.hairlineWidth

/** Les quatre apps d'une personne en petits carrés : vert ouverte, barré refusée, gris inconnue. */
export function AppSquares({ apps }: { apps: { app: AdminApp; on: boolean | null }[] }) {
  const color = useToneColor()
  return (
    <Row gap={6}>
      {apps.map(({ app, on }) => {
        const c = color(on ? 'ok' : 'muted')
        const state = on ? t('activée') : on === false ? t('refusée') : t('inconnue')
        return (
          <View key={app} accessible accessibilityLabel={`${appName(app)} : ${state}`}
            style={{ width: 30, height: 30, borderRadius: radius.sm - 2, alignItems: 'center', justifyContent: 'center', backgroundColor: `${c}1F` }}>
            <Txt size={12} bold color={c} style={on === false ? { textDecorationLine: 'line-through' } : undefined}>{APP_SHORT[app]}</Txt>
          </View>
        )
      })}
    </Row>
  )
}

/** Pastille de quota d'une nature : « Vidéo 4 / 5 », couleur selon la part utilisée. */
export function QuotaChip({ usage }: { usage: QuotaUsage }) {
  const c = useToneColor()(quotaTone(usage))
  const v = quotaValue(usage)
  const label = t(kindLabel(usage.kind))
  return (
    <View accessible accessibilityLabel={`${label} : ${t(v.text, v.vars)}, ${t(quotaSource(usage))}`}
      style={{ flexDirection: 'row', alignItems: 'center', gap: 6, paddingHorizontal: 10, paddingVertical: 6, borderRadius: radius.sm, backgroundColor: `${c}1F` }}>
      <Txt size={13} color={c}>{label}</Txt>
      <Txt size={13} bold color={c}>{t(v.text, v.vars)}</Txt>
    </View>
  )
}

/** Données d'un écran d'administration : chargement (re-vérification comprise), erreur en clair, rechargement. */
export function useAdminData<T>(load: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null)
  const [err, setErr] = useState('')
  const [refreshing, setRefreshing] = useState(false)
  const seq = useRef(0)
  const depsKey = JSON.stringify(deps)
  const reload = useCallback(() => {
    const n = ++seq.current
    return adminCall(load).then(d => {
      if (n === seq.current) { setData(d); setErr('') }
    }).catch(e => { if (n === seq.current) setErr(adminError(e) || t('Vérification annulée : touchez « Réessayer ».')) })
  }, [depsKey]) // eslint-disable-line react-hooks/exhaustive-deps -- hook générique : load, recréée par l'appelant à chaque rendu, est représentée par les deps qu'il fournit
  useEffect(() => { reload() }, [reload])
  const refresh = useCallback(async () => { setRefreshing(true); try { await reload() } finally { setRefreshing(false) } }, [reload])
  return { data, setData, err, setErr, reload, refresh, refreshing }
}

/** Ouvre une page d'administration du site dans le navigateur, connecté au même compte (lien à usage unique). */
export async function openOnSite(path: string) {
  const target = `${API_URL}${path}`
  let url = target
  try {
    const { path: link } = await call<{ path: string }>('/api/cm/mobile/web-link', { method: 'POST', body: JSON.stringify({ next: target }) })
    url = `${API_URL}${link}`
  } catch { /* lien direct : le site demandera la connexion */ }
  await WebBrowser.openBrowserAsync(url)
}

/** Date courte (« 3 déc. 2026 ») et date avec l'heure. */
export const day = (iso: string, loc: string) => new Date(iso).toLocaleDateString(loc, { day: 'numeric', month: 'short', year: 'numeric' })
export const dayTime = (iso: string, loc: string) =>
  new Date(iso).toLocaleString(loc, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })

/** Taille lisible et traduite (« 9,5 Go »). */
export const size = (bytes: number | null | undefined) => { const v = sizeText(bytes); return t(v.text, { n: v.n.toLocaleString(locale()) }) }
/** Quota en clair : taille, ou « sans limite » (null ou 0). */
export const quotaSize = (bytes: number | null | undefined) => (bytes ? size(bytes) : t('sans limite'))

/** Avant d'enregistrer un quota de stockage (`userId` : exception d'une personne, sinon quota par défaut) : abaissé et
 *  dépassé par des tiroirs, il n'est enregistré que si la personne confirme. */
export const confirmStorageQuota = (current: number | null | undefined, next: number | null | undefined, userId?: number) =>
  confirmLoweredQuota(current, next, () => adminCall(() => getStorageQuotaImpact(next ?? 0, userId)), q => new Promise<boolean>(resolve => {
    showDialog(t('Abaisser le quota'), t(q.key, { n: q.n.toLocaleString(locale()), over: size(q.bytesOver), days: q.days }), [
      { text: t('Annuler'), style: 'cancel', onPress: () => resolve(false) },
      { text: t('Confirmer'), style: 'destructive', onPress: () => resolve(true) },
    ], { onDismiss: () => resolve(false) })
  }))
const shortDay = (d: string) => new Date(`${d}T12:00:00`).toLocaleDateString(locale(), { day: 'numeric', month: 'short' })

/** Série du journal par jour pour la période choisie (90 jours d'abord), relue par `reload` ; `userId` : les tiroirs de la
 *  personne. */
export function useStorageSeries(userId?: number) {
  const [days, setDays] = useState<number>(STORAGE_DEFAULT_RANGE)
  const [data, setData] = useState<AdminStorageSeries | null>(null)
  const [err, setErr] = useState('')
  const [rev, setRev] = useState(0)
  const seq = useRef(0)
  useEffect(() => {
    const n = ++seq.current
    adminCall(() => getStorageSeries({ days, user_id: userId }))
      .then(d => { if (n === seq.current) { setData(d); setErr('') } })
      .catch(e => { if (n === seq.current) setErr(adminError(e)) })
  }, [days, userId, rev])
  const reload = useCallback(() => setRev(r => r + 1), [])
  return { days, setDays, data, err, reload }
}

const CW = 300, CH = 100

/** Courbe de l'espace occupé par jour, périodes au choix, puis les 7 derniers jours en clair. */
export function StorageCurve({ days, setDays, data, err, title }: ReturnType<typeof useStorageSeries> & { title: string }) {
  const { c } = useTheme()
  const list = data?.days ?? []
  const curve = curvePoints(list, CW, CH)
  const first = list[0], last = list.at(-1)
  return (
    <View style={{ gap: space.sm }}>
      <Row wrap gap={space.sm}>
        {STORAGE_RANGES.map(n => <Chip key={n} label={t('{n} jours', { n })} selected={days === n} onPress={() => setDays(n)} />)}
      </Row>
      {err ? <Msg kind="err">{err}</Msg> : null}
      {!data && !err ? <Skeleton h={CH} /> : null}
      {data ? (
        <>
          <View accessible accessibilityRole="image" accessibilityLabel={last
            ? t('{title} : {last} le {day}, {max} au plus haut', { title, last: size(last.total_bytes), day: shortDay(last.day), max: size(curve.max) })
            : title}>
            <Txt size={12} muted>{size(curve.max)}</Txt>
            <Svg width="100%" height={CH} viewBox={`0 0 ${CW} ${CH}`} preserveAspectRatio="none">
              {curve.points ? <Polygon points={`0,${CH} ${curve.points} ${CW},${CH}`} fill={c.primary} fillOpacity={0.14} /> : null}
              {curve.points ? <Polyline points={curve.points} fill="none" stroke={c.primary} strokeWidth={2} vectorEffect="non-scaling-stroke" /> : null}
            </Svg>
            {first && last ? (
              <Row style={{ justifyContent: 'space-between' }}>
                <Txt size={12} muted>{shortDay(first.day)}</Txt>
                <Txt size={12} muted>{shortDay(last.day)}</Txt>
              </Row>
            ) : null}
          </View>
          {list.slice(-7).reverse().map(d => (
            <Row key={d.day} style={{ justifyContent: 'space-between' }}>
              <Txt size={13} muted>{shortDay(d.day)}</Txt>
              <Txt size={13}>
                {size(d.total_bytes)}
                {d.net_bytes ? ` (${d.net_bytes > 0 ? '+' : '−'}${size(Math.abs(d.net_bytes))})` : ''}
              </Txt>
            </Row>
          ))}
        </>
      ) : null}
    </View>
  )
}

/** Barre d'onglets d'une fiche : un résumé sous chaque libellé, cibles de 44 px au moins. */
export function TabBar<K extends string>({ label, tabs, value, onChange }: {
  label: string; tabs: { key: K; label: string; summary?: string | null }[]; value: K; onChange: (k: K) => void
}) {
  const { c } = useTheme()
  return (
    <View accessibilityRole="tablist" accessibilityLabel={label} style={{ flexDirection: 'row', borderBottomWidth: hairline, borderColor: c.border }}>
      {tabs.map(tab => {
        const on = tab.key === value
        return (
          <Pressable key={tab.key} onPress={() => onChange(tab.key)} accessibilityRole="tab" accessibilityState={{ selected: on }}
            style={{ flex: 1, minHeight: 44, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 2, paddingVertical: 6,
              borderBottomWidth: 2, borderColor: on ? c.primary : 'transparent' }}>
            <Txt size={13} bold color={on ? c.text : c.muted} numberOfLines={1}>{tab.label}</Txt>
            {tab.summary ? <Txt size={11} muted numberOfLines={1}>{tab.summary}</Txt> : null}
          </Pressable>
        )
      })}
    </View>
  )
}

/** Un état du réglage compact : `short` s'affiche (✓, Déf., ✕), `label` est lu par le lecteur d'écran. */
export interface CompactOption<V extends string> { value: V; short: string; label: string; danger?: boolean }

/** Réglage compact à deux ou trois états, pour une liste dense : chaque bouton fait 44 px. */
export function CompactChoice<V extends string>({ label, value, options, onChange, disabled }: {
  label: string; value: V; options: CompactOption<V>[]; onChange: (v: V) => void; disabled?: boolean
}) {
  const { c } = useTheme()
  return (
    <View accessibilityRole="radiogroup" accessibilityLabel={label}
      style={{ flexDirection: 'row', flexShrink: 0, padding: 2, gap: 2, borderRadius: radius.sm, backgroundColor: c.surface2 }}>
      {options.map(o => {
        const on = o.value === value
        return (
          <Pressable key={o.value} onPress={() => { if (!on) onChange(o.value) }} disabled={disabled}
            accessibilityRole="radio" accessibilityLabel={o.label} accessibilityState={{ checked: on, disabled: !!disabled }}
            style={{ minWidth: 44, minHeight: 44, paddingHorizontal: 6, alignItems: 'center', justifyContent: 'center', borderRadius: radius.sm - 2,
              backgroundColor: on ? c.surface : 'transparent', borderWidth: on ? hairline : 0, borderColor: c.border, opacity: disabled ? 0.45 : 1 }}>
            <Txt size={13} bold={on} color={on ? (o.danger ? c.danger : c.text) : c.muted} numberOfLines={1}>{o.short}</Txt>
          </Pressable>
        )
      })}
    </View>
  )
}

/** Logo d'un réseau de l'administration ; réseau que l'app ne connaît pas : rien. */
export function NetworkLogo({ platform, size = 18 }: { platform: string; size?: number }) {
  if (platform === 'twitch') return <TwitchLogo size={size} />
  return isPlatform(platform) ? <PlatformLogo platform={platform} size={size} /> : null
}
