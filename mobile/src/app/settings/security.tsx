import { t } from '../../lib/i18n'
// Réglages → Sécurité et connexion. VERSION PROVISOIRE de la refonte : reprend tel quel ce qui était dans
// Réglages (connexion avec l'empreinte, téléphones et anciennes clés d'accès, appareils connectés, lien vers la
// double authentification) dans la nouvelle rubrique. Le chantier « Sécurité » la remplace.
// ?passkey=1 (proposition après la connexion, « Activer ») lance l'activation de l'empreinte une fois.
import { useLocalSearchParams, useRouter } from 'expo-router'
import { useCallback, useEffect, useRef, useState } from 'react'
import { View } from 'react-native'
import { call } from '../../lib/http'
import { fmtAgo } from '../../lib/format'
import { useSession } from '../../lib/session'
import { deleteBioKey, deletePasskey, getBioKeys, getPasskeys, type BioKey, type PasskeyRow } from '../../lib/api'
import { Button, Card, Divider, Label, Msg, Row, Screen, Sheet, Txt } from '../../ui/kit'
import { space } from '../../ui/theme'
import { enablePasskey, forgetPasskey, passkeyAvailable, passkeyDone, passkeyError, passkeyIdHere } from '../../lib/passkey'
import { showDialog } from '../../ui/dialog'
import { NavRow, useSaved } from '../../features/settings'

interface DeviceRow { id: number; name: string | null; platform: string | null; push: boolean; created_at: string | null; last_used_at: string | null }

export default function Security() {
  const { me } = useSession()
  const router = useRouter()
  const [ok, toast] = useSaved()
  // Connexion par empreinte (clé d'accès), version 6 et plus.
  const [passkey, setPasskey] = useState(false)
  const [pkBusy, setPkBusy] = useState(false)
  const [pkMsg, setPkMsg] = useState<string | null>(null)
  const [codes, setCodes] = useState<string[] | null>(null)
  useEffect(() => { if (me) passkeyDone(me.id).then(setPasskey) }, [me?.id])
  // Téléphones qui se connectent avec l'empreinte (clé dans la puce sécurisée), et anciennes clés d'accès.
  const [keys, setKeys] = useState<BioKey[] | null>(null)
  const [oldKeys, setOldKeys] = useState<PasskeyRow[]>([])
  const [hereId, setHereId] = useState<number | null>(null)
  // Liste du compte et clé de ce téléphone relues ENSEMBLE : comparer une liste ancienne à une clé toute neuve
  // faisait croire que la clé avait été retirée, et l'effaçait juste après l'activation.
  const loadKeys = async () => {
    getPasskeys().then(setOldKeys).catch(() => setOldKeys([]))
    if (!me) return
    const id = me.id
    try {
      const [list, here] = await Promise.all([getBioKeys(), passkeyIdHere(id)])
      setKeys(list); setHereId(here)
      // La clé de ce téléphone n'est plus sur le compte (retirée ailleurs) : on peut la refaire.
      if (here && !list.some(k => k.id === here)) { await forgetPasskey(id); setPasskey(false); setHereId(null) }
    } catch { setKeys(null) }
  }
  useEffect(() => { if (me) loadKeys() }, [me?.id, passkey]) // eslint-disable-line react-hooks/exhaustive-deps
  const removeKey = (k: BioKey) => showDialog(t('Retirer « {nom} » ?', { nom: k.name || t('Téléphone') }),
    k.id === hereId ? t('Ce téléphone ne pourra plus se connecter avec l’empreinte. Vous pourrez la réactiver ensuite.')
      : t('Ce téléphone ne pourra plus se connecter avec l’empreinte.'), [
      { text: t('Annuler'), style: 'cancel' },
      { text: t('Retirer'), style: 'destructive', onPress: async () => {
        try {
          await deleteBioKey(k.id)
          if (me && k.id === hereId) { await forgetPasskey(me.id); setPasskey(false) }
          loadKeys(); ok()
        } catch (e) { setPkMsg((e as Error).message) }
      } },
    ])
  const removeOld = (k: PasskeyRow) => showDialog(t('Retirer « {nom} » ?', { nom: k.name || t('Clé d’accès') }),
    t('Ancienne clé d’accès (Dashlane, Samsung Pass, Google…) : elle ne servira plus. Vous pouvez aussi l’effacer de ce gestionnaire.'), [
      { text: t('Annuler'), style: 'cancel' },
      { text: t('Retirer'), style: 'destructive', onPress: async () => {
        try { await deletePasskey(k.id); loadKeys(); ok() } catch (e) { setPkMsg((e as Error).message) }
      } },
    ])
  // Arrivée depuis la proposition après connexion (« Activer ») : on lance l'activation une fois.
  const { passkey: autoPk } = useLocalSearchParams<{ passkey?: string }>()
  const started = useRef(false)
  useEffect(() => {
    if (autoPk !== '1' || started.current || !me || !passkeyAvailable) return
    started.current = true
    passkeyDone(me.id).then(d => { if (!d) activatePasskey() })
  }, [autoPk, me?.id]) // eslint-disable-line react-hooks/exhaustive-deps
  const activatePasskey = async () => {
    if (!me) return
    setPkBusy(true); setPkMsg(null)
    try { const r = await enablePasskey(me.id); setPasskey(true); if (r?.length) setCodes(r); else ok() }
    catch (e) { setPkMsg(passkeyError(e)) } finally { setPkBusy(false) }
  }

  const [devices, setDevices] = useState<DeviceRow[] | null>(null)
  const load = useCallback(() => { call<DeviceRow[]>('/api/cm/mobile/devices').then(setDevices).catch(() => setDevices(null)) }, [])
  useEffect(() => { load() }, [load])
  const revoke = (d: DeviceRow) => showDialog(t('Déconnecter cet appareil ?'), d.name || t('Appareil'), [
    { text: t('Annuler'), style: 'cancel' },
    { text: t('Déconnecter'), style: 'destructive', onPress: async () => { await call(`/api/cm/mobile/devices/${d.id}`, { method: 'DELETE' }); load() } },
  ])

  return (
    <View style={{ flex: 1 }}>
    <Screen>
      <Card>
        {passkeyAvailable ? (
          <>
            <Row style={{ justifyContent: 'space-between' }} gap={space.md}>
              <View style={{ flex: 1 }}>
                <Txt bold>{t('Se connecter avec l’empreinte')}</Txt>
                <Txt small muted>{passkey ? t('Activé sur ce téléphone. À la connexion, l’empreinte remplace le code à 6 chiffres.')
                  : t('À la connexion, après le mot de passe ou Google, votre empreinte ou votre visage remplace le code à 6 chiffres. Rien n’est redemandé ensuite.')}</Txt>
              </View>
              {!passkey && me?.twofa_enabled ? <Button small kind="primary" title={t('Activer')} loading={pkBusy} onPress={activatePasskey} /> : null}
            </Row>
            {!me?.twofa_enabled ? <Txt size={12} muted>{t('Activez d’abord la double authentification (ci-dessous) : l’empreinte remplace son code à 6 chiffres.')}</Txt> : null}
            {pkMsg ? <Msg kind="err">{pkMsg}</Msg> : null}
            {keys?.length ? (
              <View style={{ gap: 2 }}>
                <Txt small bold muted>{t('Téléphones qui se connectent avec l’empreinte')}</Txt>
                {keys.map(k => (
                  <Row key={k.id} gap={space.md} style={{ justifyContent: 'space-between', minHeight: 44 }}>
                    <View style={{ flex: 1 }}>
                      <Txt numberOfLines={1}>{k.name || t('Téléphone')}{k.id === hereId ? t(' (ce téléphone)') : ''}</Txt>
                      <Txt size={12} muted>{k.last_used_at ? t('Utilisée {quand}', { quand: fmtAgo(k.last_used_at) }) : t('Ajoutée {quand}', { quand: fmtAgo(k.created_at) })}</Txt>
                    </View>
                    <Button small kind="danger" title={t('Retirer')} onPress={() => removeKey(k)} />
                  </Row>
                ))}
              </View>
            ) : null}
            {oldKeys.length ? (
              <View style={{ gap: 2 }}>
                <Txt small bold muted>{t('Anciennes clés d’accès')}</Txt>
                {oldKeys.map(k => (
                  <Row key={k.id} gap={space.md} style={{ justifyContent: 'space-between', minHeight: 44 }}>
                    <View style={{ flex: 1 }}>
                      <Txt numberOfLines={1}>{k.name || t('Clé d’accès')}</Txt>
                      <Txt size={12} muted>{k.last_used_at ? t('Utilisée {quand}', { quand: fmtAgo(k.last_used_at) }) : k.created_at ? t('Ajoutée {quand}', { quand: fmtAgo(k.created_at) }) : t('Jamais utilisée')}</Txt>
                    </View>
                    <Button small kind="danger" title={t('Retirer')} onPress={() => removeOld(k)} />
                  </Row>
                ))}
              </View>
            ) : null}
            <Divider />
          </>
        ) : null}
        <NavRow icon="shield" label={t('Double authentification')} value={me?.twofa_enabled ? t('Activée') : t('Désactivée')} onPress={() => router.push({ pathname: '/account', params: { section: '2fa' } })} />
      </Card>

      <Card>
        <Label>{t('Appareils connectés · {n}', { n: devices?.length ?? '—' })}</Label>
        {devices == null ? <Txt small muted>—</Txt> : devices.length === 0 ? <Txt small muted>{t('Aucun.')}</Txt> : devices.map(d => (
          <Row key={d.id} style={{ justifyContent: 'space-between' }}>
            <View style={{ flex: 1 }}>
              <Txt>{d.name || t('Appareil')}{d.push ? t(' · notifications') : ''}</Txt>
              <Txt small muted>{d.last_used_at ? t('Utilisé {quand}', { quand: fmtAgo(d.last_used_at) }) : ''}</Txt>
            </View>
            <Button small kind="danger" title={t('Déconnecter')} onPress={() => revoke(d)} />
          </Row>
        ))}
      </Card>
      <Sheet visible={!!codes} title={t('Vos codes de secours')} onClose={() => setCodes(null)}>
        <Txt muted>{t('Gardez-les en lieu sûr (gestionnaire de mots de passe, papier). Si vous perdez ce téléphone, un de ces codes remplace l’empreinte, une seule fois chacun. Ils ne seront plus affichés.')}</Txt>
        <Card><Txt selectable style={{ fontFamily: 'monospace', lineHeight: 24 }}>{(codes || []).join('\n')}</Txt></Card>
        <Button kind="primary" title={t('Je les ai notés')} onPress={() => { setCodes(null); ok() }} />
      </Sheet>
    </Screen>
    {toast}
    </View>
  )
}
