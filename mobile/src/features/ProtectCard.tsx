// « Protégez vos comptes » en haut du Planning (comme le site) : après le premier compte connecté, tant qu'aucune clé
// d'accès n'est enregistrée, proposer d'en ajouter une (Réglages → Sécurité). « Plus tard » : pas avant 30 jours.
import AsyncStorage from '@react-native-async-storage/async-storage'
import { useRouter } from 'expo-router'
import { useEffect, useState } from 'react'
import { View } from 'react-native'
import { get2fa } from '../lib/api-securite'
import { t } from '../lib/i18n'
import { useSession } from '../lib/session'
import { Button, Card, Icon, Row, Txt } from '../ui/kit'
import { space, useTheme } from '../ui/theme'

const SNOOZE = 30 * 864e5

export function ProtectCard() {
  const router = useRouter()
  const { c } = useTheme()
  const { me, accounts } = useSession()
  const own = accounts.some(a => a.mine !== false)
  const key = `cm.protect.snoozed.${me?.id}`
  const [show, setShow] = useState(false)
  useEffect(() => {
    if (!own || !me) { setShow(false); return }
    let alive = true
    AsyncStorage.getItem(key).catch(() => null).then(async at => {
      if (at && Date.now() - Number(at) < SNOOZE) return
      const s = await get2fa().catch(() => null)
      if (alive && s) setShow(s.passkeys.length === 0)
    })
    return () => { alive = false }
  }, [own, me?.id]) // eslint-disable-line react-hooks/exhaustive-deps
  if (!show) return null
  const later = () => { setShow(false); AsyncStorage.setItem(key, String(Date.now())).catch(() => {}) }
  return (
    <Card>
      <Row gap={space.md}>
        <Icon name="shield" size={22} color={c.primary} />
        <View style={{ flex: 1, gap: 2 }}>
          <Txt bold>{t('Protégez vos comptes')}</Txt>
          <Txt small muted>{t('Ajoutez une clé d’accès : connexion avec l’empreinte, le visage ou le code de l’appareil, sans mot de passe à retenir.')}</Txt>
        </View>
      </Row>
      <Row gap={space.sm}>
        <Button small flex title={t('Plus tard')} onPress={later} />
        <Button small flex kind="primary" title={t('Ajouter une clé d’accès')} onPress={() => router.push({ pathname: '/settings/security', params: { passkey: '1' } })} />
      </Row>
    </Card>
  )
}
