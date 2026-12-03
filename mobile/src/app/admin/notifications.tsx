// Administration → Niveaux des notifications (comme cm.chapote.fr/admin/notifications) : le niveau de chaque type
// (critique, important, info) décide où il arrive par défaut ; « Rétablir » le rend au catalogue.
// API : services/cm_admin_levels.py.
import { View } from 'react-native'
import { getAdminLevels, resetAdminLevel, setAdminLevel, type AdminNotifType, type Level } from '../../lib/api-admin'
import { t } from '../../lib/i18n'
import { Button, Card, Label, Msg, Row, Screen, Seg, Skeleton, Txt } from '../../ui/kit'
import { useSaved } from '../../features/settings'
import { Pill, useAdminData } from '../../features/admin/ui'
import { adminCall, adminError } from '../../features/admin/stepup'

export default function AdminLevelsScreen() {
  const { data, setData, err, setErr, reload, refresh, refreshing } = useAdminData(getAdminLevels)
  const [ok, toast] = useSaved()
  const set = async (x: AdminNotifType, level: Level) => {
    if (level === x.level) return
    setErr('')
    try { setData(await adminCall(() => level === x.default_level ? resetAdminLevel(x.key) : setAdminLevel(x.key, level))); ok() }
    catch (e) { setErr(adminError(e)) }
  }
  const reset = async (x: AdminNotifType) => {
    try { setData(await adminCall(() => resetAdminLevel(x.key))); ok() } catch (e) { setErr(adminError(e)) }
  }
  const levels = data?.levels || []
  const cats: { key: string; label: string; items: AdminNotifType[] }[] = []
  for (const x of data?.types || []) {
    let c = cats.find(k => k.key === x.category)
    if (!c) { c = { key: x.category, label: x.category_label, items: [] }; cats.push(c) }
    c.items.push(x)
  }
  const label = (l: Level) => levels.find(v => v.key === l)?.label || l
  return (
    <View style={{ flex: 1 }}>
      <Screen onRefresh={refresh} refreshing={refreshing}>
        <Txt small muted>{t('Le niveau de chaque notification décide où elle arrive par défaut. Chaque personne peut ensuite la régler pour elle.')}</Txt>
        {err ? <><Msg kind="err">{err}</Msg>{!data ? <Button title={t('Réessayer')} icon="refresh" onPress={reload} /> : null}</> : null}
        {!data && !err ? <Skeleton h={110} n={4} /> : null}
        {cats.map(cat => (
          <View key={cat.key} style={{ gap: 8 }}>
            <Label>{cat.label}</Label>
            {cat.items.map(x => (
              <Card key={x.key}>
                <Row style={{ justifyContent: 'space-between', alignItems: 'flex-start' }}>
                  <Txt bold style={{ flex: 1 }}>{x.label}</Txt>
                  {x.overridden ? <Pill tone="warn" dot>{t('Modifié')}</Pill> : null}
                </Row>
                <Txt small muted>{x.description}</Txt>
                <Seg label={x.label} value={x.level} onChange={l => set(x, l)} options={levels.map(l => [l.key, l.label] as [Level, string])} />
                {x.overridden ? (
                  <Row style={{ justifyContent: 'space-between' }}>
                    <Txt size={12} faint>{t('Catalogue : {niveau}', { niveau: label(x.default_level) })}</Txt>
                    <Button small kind="ghost" title={t('Rétablir')} onPress={() => reset(x)} />
                  </Row>
                ) : null}
              </Card>
            ))}
          </View>
        ))}
      </Screen>
      {toast}
    </View>
  )
}
