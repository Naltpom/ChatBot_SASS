// Stockage Drive de l'espace : obligatoire pour publier (docs/CM_ROUTINES.md §9).
import AsyncStorage from '@react-native-async-storage/async-storage'
import { useLocalSearchParams, useRouter } from 'expo-router'
import { View } from 'react-native'
import { openAuthorize, startDriveOAuth, type Space, type Storage } from '../lib/api'
import { fmtSize } from '../lib/format'
import { t } from '../lib/i18n'
import { useSession } from '../lib/session'
import { driveSpace } from '../core/spaces.ts'
import { Button, Msg, Txt } from '../ui/kit'
import { radius, useTheme } from '../ui/theme'

/** Lien vers l'écran Stockage d'un espace précis (« perso » = espace perso). Le Drive est rangé PAR ESPACE. */
export const storageHref = (org: number | null) => ({ pathname: '/storage' as const, params: { org: org == null ? 'perso' : String(org) } })

/** Espace dont l'écran Stockage parle : celui demandé (?org=), sinon l'espace choisi s'il a des comptes, sinon celui
 *  de mes comptes (avec « Afficher : Tous », l'espace de session est le perso, souvent vide : il montrait le Drive
 *  du perso alors que le bandeau parlait de l'espace des comptes). */
export function useStorageOrg(): number | null {
  const { org: param } = useLocalSearchParams<{ org?: string }>()
  const { org, spaces } = useSession()
  const asked = param === 'perso' ? null : param && /^\d+$/.test(param) ? Number(param) : undefined
  return driveSpace(spaces, org, asked)              // règle commune avec le site (src/core/spaces.ts)
}

export const storageLater = (org: number | null) => `cm.storage-later.${org ?? 'perso'}`
export const markLater = (org: number | null) => AsyncStorage.setItem(storageLater(org), String(Date.now())).catch(() => {})
export const laterAt = async (org: number | null) => Number(await AsyncStorage.getItem(storageLater(org)).catch(() => null)) || 0

/** Ouvre la connexion Google Drive (même connexion que le site, dans le navigateur). */
export async function connectDrive(org: number | null, name?: string) {
  const { authorize_url } = await startDriveOAuth(org, name)
  await openAuthorize(authorize_url)
}

export function usedRatio(s: Storage): number | null {
  if (s.used_bytes == null) return null
  const cap = s.quota_gb != null ? s.quota_gb * 1024 ** 3 : s.drive_free_bytes != null ? s.used_bytes + s.drive_free_bytes : null
  return cap ? Math.min(1, s.used_bytes / cap) : null
}

export function Gauge({ s }: { s: Storage }) {
  const { c } = useTheme()
  const r = usedRatio(s)
  const color = s.state === 'full' ? c.danger : s.state === 'almost_full' ? c.warn : c.primary
  const cap = s.quota_gb != null ? t('{n} Go réservés', { n: s.quota_gb }) : s.drive_free_bytes != null ? t('{size} libres sur le Drive', { size: fmtSize(s.drive_free_bytes) }) : ''
  const used = s.used_bytes != null ? fmtSize(s.used_bytes) : '—'
  return (
    <View style={{ gap: 6 }} accessible accessibilityLabel={`${t('Stockage : {used} utilisés', { used })}${cap ? `, ${cap}` : ''}`}>
      <View style={{ height: 10, borderRadius: radius.sm, backgroundColor: c.surface2, overflow: 'hidden' }}>
        <View style={{ width: `${Math.round((r ?? 0) * 100)}%`, height: '100%', backgroundColor: color }} />
      </View>
      <Txt small muted>{t('{used} utilisés par Chapote', { used })}{cap ? ` · ${cap}` : ''}</Txt>
    </View>
  )
}

/** Bandeau presque plein / plein / Drive manquant, pour l'espace affiché. */
export function StorageBanner({ space }: { space: Space | undefined }) {
  const router = useRouter()
  const st = space?.storage?.state
  if (!st || st === 'ok') return null
  const text = st === 'missing' ? t('Connectez un Google Drive pour publier sur ces comptes.')
    : st === 'full' ? t('Stockage Drive plein : libérez de la place ou augmentez le quota pour publier.')
    : t('Stockage Drive presque plein (90 %).')
  return (
    <Msg kind={st === 'almost_full' ? 'warn' : 'err'}>
      <Txt small>{text}</Txt>
      <Button small kind="ghost" title={t('Voir le stockage')} onPress={() => router.push(storageHref(space?.org_id ?? null))} style={{ alignSelf: 'flex-start' }} />
    </Msg>
  )
}
