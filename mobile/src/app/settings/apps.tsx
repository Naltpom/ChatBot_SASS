// Réglages › Apps (mêmes choix que sur le site, enregistrés sur le compte) : l'app ouverte au lancement et le
// portail des nouvelles apps. Seulement à partir de deux apps ; sinon retour aux Réglages.
import { useRouter } from 'expo-router'
import { useEffect, useState } from 'react'
import { Pressable, View } from 'react-native'
import { useAppsPrefs } from '../../features/apps/prefs'
import { APP_HINT, AppTile } from '../../features/apps/Launcher'
import { SwitchRow } from '../../features/admin/ui'
import { useSaved } from '../../features/settings'
import { useSession } from '../../lib/session'
import { t } from '../../lib/i18n'
import { Card, Divider, Icon, Label, Msg, Screen, Skeleton, Txt } from '../../ui/kit'
import { space, useTheme } from '../../ui/theme'
import { APPS, launcherApps, type AppsOpen, type AppsPrefs } from '../../core/apps.ts'

export default function AppsSettings() {
  const router = useRouter()
  const { c } = useTheme()
  const { ready } = useSession()
  const { apps, enabled, prefs, save, reload } = useAppsPrefs()
  const [ok, toast] = useSaved()
  const [err, setErr] = useState('')
  useEffect(() => {
    if (!ready) return
    if (!enabled) {
      if (router.canGoBack()) router.back()
      else router.replace('/settings')
      return
    }
    reload().catch(() => {})
  }, [ready, enabled]) // eslint-disable-line react-hooks/exhaustive-deps -- reload et router omis : relu ou quitté seulement quand ready ou enabled change

  const set = (patch: Partial<AppsPrefs>) => {
    setErr('')
    save(patch).then(ok).catch((e: Error) => setErr(e?.message || t('Enregistrement impossible')))
  }

  const choices: { value: AppsOpen; label: string; hint?: string }[] = [
    { value: 'last', label: t('Dernière app utilisée'), hint: t('Par défaut') },
    ...launcherApps(apps).map(id => {
      const usage = 'site' in APPS[id].appHome ? t('Sur le site ; l’app s’ouvre sur la maison') : t(APP_HINT[id])
      return { value: id, label: APPS[id].name, hint: APPS[id].access === 'invited' ? t('{usage} · Sur invitation', { usage }) : usage }
    }),
    { value: 'portal', label: t('Choisir à chaque ouverture') },
  ]

  return (
    <View style={{ flex: 1 }}>
      <Screen>
        {err ? <Msg kind="err">{err}</Msg> : null}
        <Card>
          <Label>{t('À l’ouverture')}</Label>
          {!prefs ? <Skeleton h={48} n={3} /> : choices.map((ch, i) => {
            const on = prefs.open === ch.value
            return (
              <View key={ch.value}>
                {i ? <Divider /> : null}
                <Pressable onPress={() => { if (!on) set({ open: ch.value }) }} accessibilityRole="radio" accessibilityState={{ checked: on }}
                  accessibilityLabel={ch.hint ? `${ch.label}. ${ch.hint}` : ch.label}
                  style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 52, opacity: pressed ? 0.6 : 1 })}>
                  {ch.value === 'last' || ch.value === 'portal'
                    ? <View style={{ width: 28, alignItems: 'center' }}><Icon name={ch.value === 'last' ? 'clock' : 'grid'} size={20} color={c.muted} /></View>
                    : <AppTile id={ch.value} size={28} />}
                  <View style={{ flex: 1, minWidth: 0 }}>
                    <Txt>{ch.label}</Txt>
                    {ch.hint ? <Txt size={12} muted numberOfLines={1}>{ch.hint}</Txt> : null}
                  </View>
                  {on ? <Icon name="check" size={18} color={c.primary} /> : null}
                </Pressable>
              </View>
            )
          })}
          <Txt size={12} muted>{t('Le même choix sur le site et dans l’app. Un lien ou une notification ouvre toujours sa page.')}</Txt>
        </Card>
        <Card>
          <SwitchRow label={t('Montrer le portail quand une nouvelle app arrive')} value={prefs?.portal_new ?? true} disabled={!prefs}
            onChange={v => set({ portal_new: v })} />
        </Card>
      </Screen>
      {toast}
    </View>
  )
}
