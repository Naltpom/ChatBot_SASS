// Mon stockage Drive : obligatoire pour publier mes comptes (docs/CM_ROUTINES.md §9). Une personne = un tiroir
// (fusion du 01/12/2026) : un seul ensemble de stockages, le mien ; les comptes qu'on me partage rangent leurs vidéos
// dans le Drive de leur propriétaire.
import AsyncStorage from '@react-native-async-storage/async-storage'
import { useRouter } from 'expo-router'
import { View } from 'react-native'
import { openAuthorize, startDriveOAuth, type Space, type Storage } from '../lib/api'
import { fmtSize } from '../lib/format'
import { t } from '../lib/i18n'
import { driveAlert } from '../core/spaces.ts'
import { Button, Msg, Txt } from '../ui/kit'
import { radius, useTheme } from '../ui/theme'

/** Lien vers l'écran Stockage (mon Drive). Un ancien lien avec ?org= reste valable : le paramètre est ignoré. */
export const storageHref = () => ({ pathname: '/storage' as const })

/** « Plus tard » : une clé unique (celle de l'ancien espace perso, pour ne pas redemander tout de suite). */
export const STORAGE_LATER_KEY = 'cm.storage-later.perso'
export const markLater = () => AsyncStorage.setItem(STORAGE_LATER_KEY, String(Date.now())).catch(() => {})
export const laterAt = async () => Number(await AsyncStorage.getItem(STORAGE_LATER_KEY).catch(() => null)) || 0

/** Ouvre la connexion Google Drive (même connexion que le site, dans le navigateur), pour mon tiroir (`org` :
 *  `homeDrawer(spaces)`, qui pendant la transition est l'équipe qui porte encore mes comptes). */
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

/** Bandeau presque plein / plein / Drive manquant, pour mon Drive (`space` = `homeSpace(spaces)` ; rien pour le
 *  tiroir d'une autre personne). Règle commune avec le site : `driveAlert` (src/core/spaces.ts). */
export function StorageBanner({ space }: { space: Space | undefined }) {
  const router = useRouter()
  const st = driveAlert(space)
  if (!st) return null
  const text = st === 'missing' ? t('Connectez un Google Drive pour publier sur ces comptes.')
    : st === 'full' ? t('Stockage Drive plein : libérez de la place ou augmentez le quota pour publier.')
    : t('Stockage Drive presque plein (90 %).')
  return (
    <Msg kind={st === 'almost_full' ? 'warn' : 'err'}>
      <Txt small>{text}</Txt>
      <Button small kind="ghost" title={t('Voir le stockage')} onPress={() => router.push(storageHref())} style={{ alignSelf: 'flex-start' }} />
    </Msg>
  )
}
