// Maintenance (même rôle que cm/src/apps/accueil/maintenance/Maintenance.tsx) : CM_APP_MAINTENANCE=true côté API. Fin prévue dans
// l'heure du téléphone, temps restant ; l'état est relu toutes les minutes et au retour dans l'app.
import { useEffect, useState } from 'react'
import { AppState, View } from 'react-native'
import { getLaunchStatus } from '../../../lib/api'
import { useSession } from '../../../lib/session'
import { useChanged } from '../../../lib/hooks'
import { Button, Card, H1, Icon, Row, Screen, Txt } from '../../../ui/kit'
import { Logo } from '../../../ui/Logo'
import { radius, space, useTheme } from '../../../ui/theme'
import { locale, t } from '../../../lib/i18n'

function endText(iso: string | null, now: number) {
  if (!iso) return null
  const end = new Date(iso)
  if (Number.isNaN(end.getTime())) return null
  const time = end.toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' })
  const sameDay = new Date(now).toDateString() === end.toDateString()
  const when = sameDay ? t('aujourd’hui à {h}', { h: time }) : t('{d} à {h}', { d: end.toLocaleDateString(locale(), { weekday: 'long', day: 'numeric', month: 'long' }), h: time })
  const ms = end.getTime() - now
  if (ms <= 0) return { when, left: null, late: true }
  const min = Math.ceil(ms / 60000)
  const left = min < 60 ? t('dans {n} min', { n: min }) : min < 48 * 60 ? t('dans {h} h {m}', { h: Math.floor(min / 60), m: String(min % 60).padStart(2, '0') }) : null
  return { when, left, late: false }
}

export default function Maintenance() {
  const { me, launchStatus, refresh, signOut } = useSession()
  const { c } = useTheme()
  const [now, setNow] = useState(() => Date.now())
  const [end, setEnd] = useState<string | null>(launchStatus?.maintenance_end ?? null)
  const [checking, setChecking] = useState(false)

  const check = async () => {
    setChecking(true)
    try {
      const st = await getLaunchStatus()
      setEnd(st.maintenance_end)
      if (!st.maintenance) await refresh()
    } catch { /* toujours fermé ou pas de réseau */ } finally { setChecking(false); setNow(Date.now()) }
  }
  useEffect(() => {
    const tick = setInterval(() => setNow(Date.now()), 30_000)
    const poll = setInterval(check, 60_000)
    const sub = AppState.addEventListener('change', st => { if (st === 'active') check() })
    return () => { clearInterval(tick); clearInterval(poll); sub.remove() }
  }, []) // eslint-disable-line react-hooks/exhaustive-deps -- une seule fois au montage : minuteries et écoute posées pour la vie de l'écran, check est recréé à chaque rendu
  const endChanged = useChanged(launchStatus?.maintenance_end)
  if (endChanged) setEnd(launchStatus?.maintenance_end ?? null)

  const e = endText(end, now)
  return (
    <Screen>
      <View style={{ alignItems: 'center', gap: space.md, paddingTop: space.xl * 2 }}>
        <View style={{ width: 96, height: 96, borderRadius: 48, backgroundColor: c.surface2, alignItems: 'center', justifyContent: 'center' }}>
          <Icon name="settings" size={48} color={c.primary} />
        </View>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: 6, paddingHorizontal: 10, paddingVertical: 5, borderRadius: 999, backgroundColor: c.warnBg }}>
          <View style={{ width: 7, height: 7, borderRadius: 4, backgroundColor: c.warn }} />
          <Txt small bold color={c.warn}>{t('Maintenance en cours').toUpperCase()}</Txt>
        </View>
        <H1 style={{ textAlign: 'center' }}>{t('On peaufine Chapote CM.')}</H1>
        <Txt muted center>{t('Le site et l’app sont fermés quelques instants, le temps d’une mise à jour.')}</Txt>
      </View>
      {e ? (
        <View style={{ alignItems: 'center', gap: 2, padding: space.lg, borderRadius: radius.md, backgroundColor: c.surface }}>
          <Txt small bold muted>{(e.late ? t('C’est un peu plus long que prévu') : t('Retour prévu')).toUpperCase()}</Txt>
          <Txt size={22} bold center>{e.late ? t('Encore quelques minutes') : e.when.charAt(0).toUpperCase() + e.when.slice(1)}</Txt>
          {e.left ? <Txt small bold color={c.accent}>{e.left}</Txt> : null}
        </View>
      ) : null}
      <Card style={{ gap: space.sm }}>
        <Row gap={space.sm} style={{ alignItems: 'flex-start' }}><Icon name="check" size={18} color={c.ok} /><Txt style={{ flex: 1 }}>{t('Vos publications programmées partent quand même à l’heure.')}</Txt></Row>
        <Row gap={space.sm} style={{ alignItems: 'flex-start' }}><Icon name="check" size={18} color={c.ok} /><Txt style={{ flex: 1 }}>{t('Rien n’est perdu : vos comptes, vos vidéos et vos réglages vous attendent.')}</Txt></Row>
      </Card>
      <Button kind="primary" icon="refresh" title={t('Réessayer')} loading={checking} onPress={check} />
      {me ? <Button kind="ghost" icon="logout" title={t('Se déconnecter')} onPress={() => { signOut() }} /> : null}
      <Row gap={space.sm} style={{ justifyContent: 'center', opacity: 0.6 }}><Logo size={20} bg={c.logo} /><Txt small muted>Chapote CM</Txt></Row>
    </Screen>
  )
}
