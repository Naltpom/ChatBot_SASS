// Pièces communes des écrans d'administration de l'app (app/admin/*) : rubriques, pastilles d'état, carré d'icône,
// chargement avec re-vérification, ouverture d'une page d'administration sur le site. Hors de app/ : expo-router
// ferait sinon de ce fichier un écran.
import * as WebBrowser from 'expo-web-browser'
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { StyleSheet, Switch, View } from 'react-native'
import { API_URL, call } from '../../lib/http'
import { t } from '../../lib/i18n'
import { Icon, Txt, type IconName } from '../../ui/kit'
import { GROUP_HEX, space, useTheme } from '../../ui/theme'
import type { Tone } from './logic'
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
