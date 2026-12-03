// Administration → Diffusion par plateforme (comme cm.chapote.fr/admin/diffusion) : publication programmée ou non, pour
// tous les utilisateurs. Coupée : à l'heure prévue rien ne part, la personne est prévenue (« C'est l'heure pour … ») et
// publie elle-même. Enregistré dès le choix ; couper demande confirmation. API : services/cm_diffusion.py.
import { View } from 'react-native'
import { getAdminDiffusion, setAdminDiffusion, type AdminDiffusion } from '../../lib/api-admin'
import type { Platform } from '../../lib/api'
import { locale, t } from '../../lib/i18n'
import { Button, Card, Msg, PlatformLogo, Row, Screen, Skeleton, Txt } from '../../ui/kit'
import { showDialog } from '../../ui/dialog'
import { space } from '../../ui/theme'
import { useSaved } from '../../features/settings'
import { Pill, SwitchRow, dayTime, useAdminData } from '../../features/admin/ui'
import { adminCall, adminError } from '../../features/admin/stepup'

export default function AdminDiffusionScreen() {
  const { data, setData, err, setErr, reload, refresh, refreshing } = useAdminData(getAdminDiffusion)
  const [ok, toast] = useSaved()
  const save = async (row: AdminDiffusion, scheduled: boolean) => {
    setErr('')
    try { setData(await adminCall(() => setAdminDiffusion(row.platform, scheduled))); ok() } catch (e) { setErr(adminError(e)) }
  }
  const toggle = (row: AdminDiffusion, scheduled: boolean) => {
    if (scheduled) return save(row, true)
    showDialog(t('Couper la publication programmée ?'),
      t('Couper la publication programmée sur {platform} ? À l’heure prévue, rien ne partira : chaque personne sera prévenue et publiera elle-même.', { platform: row.label }), [
        { text: t('Garder'), style: 'cancel' }, { text: t('Couper'), style: 'destructive', onPress: () => { save(row, false) } },
      ])
  }
  return (
    <View style={{ flex: 1 }}>
      <Screen onRefresh={refresh} refreshing={refreshing}>
        <Txt small muted>{t('Pour chaque plateforme : publication programmée par cm, ou à publier à la main par chaque personne. Vaut pour tous les utilisateurs.')}</Txt>
        {err ? <><Msg kind="err">{err}</Msg>{!data ? <Button title={t('Réessayer')} icon="refresh" onPress={reload} /> : null}</> : null}
        {!data && !err ? <Skeleton h={110} n={4} /> : null}
        {data?.map(row => (
          <Card key={row.platform}>
            <Row gap={space.md}>
              <PlatformLogo platform={row.platform as Platform} size={28} />
              <View style={{ flex: 1 }}><SwitchRow label={row.label} value={row.scheduled} onChange={v => toggle(row, v)} /></View>
            </Row>
            {row.scheduled
              ? <Pill tone="ok" dot>{t('Publication programmée')}</Pill>
              : <Pill tone="warn" dot>{t('À publier à la main')}</Pill>}
            <Txt size={12} muted>{row.scheduled
              ? t('Envoyée par cm à l’heure prévue, sans rien faire.')
              : t('Rien n’est envoyé à {platform} : la notification ouvre la fiche, avec la vidéo, la miniature et le texte à copier, puis « Publié dans l’app ».', { platform: row.label })}</Txt>
            {row.updated_at ? <Txt size={12} faint>{t('Modifié le {date}', { date: dayTime(row.updated_at, locale()) })}</Txt> : null}
          </Card>
        ))}
      </Screen>
      {toast}
    </View>
  )
}
