// Encart « Versions d'essai » de la fiche de publication : une colonne par version d'essai Instagram, une ligne par
// chiffre, la meilleure valeur de chaque ligne mise en avant. Règles : core/trial-compare.
import { Image } from 'expo-image'
import { useEffect, useState } from 'react'
import { ScrollView, View, useWindowDimensions } from 'react-native'
import { BEST_LABEL, severalAccounts, showTrialCompare, trialGrid, versionLabel, type TrialComparison, type TrialVersion } from '../../core/trial-compare.ts'
import { STATUS, fmtDateTime, num } from '../../lib/format'
import { t } from '../../lib/i18n'
import { Icon, StatusText, Txt } from '../../ui/kit'
import { radius, space, useTheme } from '../../ui/theme'
import { apiUrl, useAuthHeaders } from './media'
import { getTrialStats } from './trials'

const LABEL_W = 116
const COL_W = 104
const ROW_H = 36
const THUMB_H = 96
const HEAD_LINE = 18
/** Interligne d'un libellé de ligne (Txt taille 12). */
const LABEL_LINE = 17

function Thumb({ v, headers }: { v: TrialVersion; headers: Record<string, string> | null }) {
  const { c } = useTheme()
  const api = apiUrl('', null)
  const [failed, setFailed] = useState<string[]>([])
  const shown = [v.thumbnail_url, apiUrl(`/api/cm/posts/${v.post_id}/thumbnail`, null)].find(u => !!u && !failed.includes(u)) ?? null
  const isApi = !!shown && shown.startsWith(api)
  return (
    <View style={{ width: THUMB_H * 9 / 16, height: THUMB_H, borderRadius: radius.sm, overflow: 'hidden', backgroundColor: c.surface2, alignItems: 'center', justifyContent: 'center' }}>
      {shown && (!isApi || headers)
        ? <Image key={shown} source={{ uri: shown, headers: isApi ? headers || undefined : undefined }} onError={() => setFailed(f => [...f, shown])}
            style={{ position: 'absolute', top: 0, left: 0, right: 0, bottom: 0 }} contentFit="cover" accessible={false} />
        : <Icon name="video" size={20} color={c.faint} />}
    </View>
  )
}

/** `refreshKey` : la fiche rechargée (tirer pour actualiser) relit aussi les chiffres. */
export function TrialCompare({ postId, refreshKey }: { postId: number; refreshKey?: unknown }) {
  const { c } = useTheme()
  const headers = useAuthHeaders()
  const win = useWindowDimensions()
  // Les tailles fixes suivent la grande police (Txt plafonne à ×1,6) : rien n'est rogné.
  const scale = Math.max(1, Math.min(win.fontScale, 1.6))
  const [boxW, setBoxW] = useState<number | null>(null)
  const [loaded, setLoaded] = useState<{ postId: number; data: TrialComparison | null } | null>(null)

  useEffect(() => {
    let alive = true
    getTrialStats(postId)
      .then(data => { if (alive) setLoaded({ postId, data }) })
      // Route absente ou en erreur : pas d'encart, la fiche reste utilisable ; un encart déjà affiché reste.
      .catch(() => { if (alive) setLoaded(prev => (prev?.postId === postId && prev.data ? prev : { postId, data: null })) })
    return () => { alive = false }
  }, [postId, refreshKey])

  const data = loaded?.postId === postId ? loaded.data : null
  if (!data || !showTrialCompare(data)) return null
  const versions = data.versions
  const accounts = severalAccounts(versions)
  const grid = trialGrid(versions, num)
  // Largeur de l'encart (marges de l'écran tant qu'elle n'est pas mesurée) : une colonne de version tient toujours
  // entière dans la zone qui défile ; les libellés gardent le reste, au moins 40 %, sur trois lignes s'il le faut.
  const width = boxW ?? win.width - 2 * space.lg
  const labelW = Math.min(LABEL_W * scale, Math.max(Math.round(width * 0.4), width - 3 - COL_W * scale))
  const labelLines = labelW < LABEL_W * scale ? 3 : 2
  const colW = Math.max(1, Math.min(COL_W * scale, width - labelW - 3))
  const rowH = Math.max(ROW_H, labelLines * LABEL_LINE + 2) * scale
  const line = HEAD_LINE * scale
  // En-tête : version (2 lignes), miniature, date (2), statut (1), compte (2) ; marges et écarts de space.xs.
  const headH = space.xs * (accounts ? 6 : 5) + THUMB_H + line * (accounts ? 7 : 5)
  const cellBox = { height: rowH, justifyContent: 'center' as const, paddingHorizontal: space.sm, borderTopWidth: 1, borderColor: c.border }

  return (
    <View style={{ gap: space.sm }}>
      <Txt small bold muted accessibilityRole="header">{t('Versions d’essai')}</Txt>
      <View onLayout={e => setBoxW(e.nativeEvent.layout.width)} style={{ flexDirection: 'row', borderRadius: radius.md, borderWidth: 1, borderColor: c.border, backgroundColor: c.surface, overflow: 'hidden' }}>
        <View style={{ width: labelW, borderRightWidth: 1, borderColor: c.border }}>
          <View style={{ height: headH }} />
          {grid.map(row => (
            <View key={row.key} style={cellBox}><Txt size={12} bold numberOfLines={labelLines}>{t(row.label)}</Txt></View>
          ))}
          <View style={[cellBox, { height: rowH + line }]}><Txt size={12} muted numberOfLines={labelLines}>{t('Relevé')}</Txt></View>
        </View>
        <ScrollView horizontal showsHorizontalScrollIndicator contentContainerStyle={{ flexDirection: 'row' }}>
          {versions.map((v, i) => {
            const label = versionLabel(v)
            const at = v.published_at ?? v.scheduled_at
            return (
              <View key={v.target_id} style={{ width: colW }}>
                <View style={{ height: headH, padding: space.xs, gap: space.xs, alignItems: 'flex-start', overflow: 'hidden' }}
                  accessible accessibilityLabel={[label, v.is_main ? t('principale') : null, v.account_name && accounts ? v.account_name : null, at ? fmtDateTime(at) : null, t(STATUS[v.status].label)].filter(Boolean).join(', ')}>
                  <Txt size={12} bold numberOfLines={2}>{label}{v.is_main ? ` · ${t('principale')}` : ''}</Txt>
                  <Thumb v={v} headers={headers} />
                  <Txt size={11} muted numberOfLines={2}>{at ? fmtDateTime(at) : '—'}</Txt>
                  <StatusText status={v.status} />
                  {accounts ? <Txt size={11} muted numberOfLines={2}>{v.account_name ?? '—'}</Txt> : null}
                </View>
                {grid.map(row => {
                  const cell = row.cells[i]
                  return (
                    <View key={row.key} style={[cellBox, cell.best ? { backgroundColor: c.surface2 } : null]} accessible
                      accessibilityLabel={[label, t(row.label), cell.text, cell.best ? t(BEST_LABEL) : null].filter(Boolean).join(', ')}>
                      <Txt size={13} bold={cell.best} color={cell.best ? c.accent : undefined} numberOfLines={1}>{cell.text}{cell.best ? ' ★' : ''}</Txt>
                    </View>
                  )
                })}
                <View style={[cellBox, { height: rowH + line }]}>
                  <Txt size={11} muted numberOfLines={2}>{v.stats_updated_at ? fmtDateTime(v.stats_updated_at) : t('Pas encore de chiffres')}</Txt>
                </View>
              </View>
            )
          })}
        </ScrollView>
      </View>
      <Txt size={12} faint>{t('Chiffres Instagram, avec jusqu’à 48 h de retard. Portée estimée par Instagram. Instagram ne donne pas les abonnés gagnés par un Reel.')}</Txt>
    </View>
  )
}
