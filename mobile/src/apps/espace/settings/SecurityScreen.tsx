// Réglages → Sécurité et connexion (même structure que le site, /reglages/securite) :
// - sans vérification en deux étapes : une proposition, une phrase pour dire pourquoi ;
// - Appareils connectés (où mène l'alerte « Nouvelle connexion ») : ce téléphone d'abord, déconnecter un appareil
//   ou tous les autres ;
// - Vérification en deux étapes : l'empreinte de l'app (clé gardée dans la puce sécurisée de ce téléphone, à la
//   place du code), les clés d'accès (ajoutées sur le site : l'app ne sait pas en créer), l'application
//   d'authentification (TwoFASheet), les codes de secours ;
// - Appareils de confiance (« C'est mon appareil », choisi à la connexion sur le site), s'il y en a ;
// - Mot de passe : dans Mon compte.
// ?passkey=1 (proposition après la connexion, « Activer ») lance l'activation de l'empreinte une fois.
// ?bloc=appareils (alerte « Nouvelle connexion », comme /reglages/securite#appareils sur le site) : l'écran
// défile jusqu'aux appareils connectés.
import { useLocalSearchParams, useRouter } from 'expo-router'
import { useCallback, useEffect, useRef, useState } from 'react'
import { View, type ScrollViewInstance } from 'react-native'
import * as Clipboard from 'expo-clipboard'
import { fmtAgo } from '../../../lib/format'
import { useSession } from '../../../lib/session'
import { deleteBioKey, deletePasskey, getBioKeys, type BioKey } from '../../../lib/api'
import { get2fa, getSessions, regenerateCodes, revokeOtherSessions, revokeSession, revokeTrusted, type SessionRow, type TrustedRow, type TwoFAStatus } from '../../../lib/api-security'
import { appLabel, shownCount } from '../../../lib/security-logic'
import { passwordSection } from '../../../core/socle/sso.ts'
import { Button, Card, Divider, Field, Icon, Label, Msg, Row, Screen, Sheet, Skeleton, Txt } from '../../../ui/kit'
import { space, useTheme } from '../../../ui/theme'
import { enablePasskey, forgetPasskey, passkeyAvailable, passkeyDone, passkeyError, passkeyIdHere } from '../../../lib/passkey'
import { showDialog } from '../../../ui/dialog'
import { TwoFASheet } from './TwoFASheet'
import { NavRow, useSaved } from './parts'
import { t } from '../../../lib/i18n'

function Badge({ label }: { label: string }) {
  const { c } = useTheme()
  return <View style={{ backgroundColor: c.surface2, borderRadius: 999, paddingHorizontal: 8, paddingVertical: 2 }}><Txt size={12}>{label}</Txt></View>
}

function Sub({ children }: { children: string }) {
  return <Txt bold style={{ marginTop: space.sm }}>{children}</Txt>
}

export default function Security() {
  const { me, refresh, signOut } = useSession()
  const router = useRouter()
  const { c } = useTheme()
  const [ok, toast] = useSaved()
  const [msg, setMsg] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null)
  const [tf, setTf] = useState<TwoFAStatus | null>(null)
  const [devs, setDevs] = useState<{ sessions: SessionRow[]; trusted_devices: TrustedRow[] } | null>(null)
  const [all, setAll] = useState(false)
  const [totpOpen, setTotpOpen] = useState(false)
  const [regen, setRegen] = useState(false)
  const [regenCode, setRegenCode] = useState('')
  const [regenErr, setRegenErr] = useState('')
  const [codes, setCodes] = useState<string[] | null>(null)

  const load2fa = useCallback(() => get2fa().then(setTf).catch(e => setMsg({ kind: 'err', text: (e as Error).message })), [])
  const loadDevs = useCallback(() => getSessions().then(setDevs).catch(e => setMsg({ kind: 'err', text: (e as Error).message })), [])
  useEffect(() => { load2fa(); loadDevs() }, [load2fa, loadDevs])
  const run = async (fn: () => Promise<string | undefined> | Promise<void>) => {
    setMsg(null)
    try { const r = await fn(); if (r) setMsg({ kind: 'ok', text: r }); else ok() } catch (e) { setMsg({ kind: 'err', text: (e as Error)?.message || t('Erreur') }) }
  }

  // ---- Empreinte de l'app (clé dans la puce sécurisée du téléphone), version 6 et plus.
  const [bio, setBio] = useState(false)
  const [bioKeys, setBioKeys] = useState<BioKey[] | null>(null)
  const [hereId, setHereId] = useState<number | null>(null)
  const meId = me?.id
  useEffect(() => { if (meId !== undefined) passkeyDone(meId).then(setBio) }, [meId])
  // Liste du compte et clé de ce téléphone relues ENSEMBLE : comparer une liste ancienne à une clé toute neuve
  // faisait croire que la clé avait été retirée, et l'effaçait juste après l'activation.
  const loadBio = () => {
    if (!me || !passkeyAvailable) return Promise.resolve()
    const id = me.id
    return Promise.all([getBioKeys(), passkeyIdHere(id)]).then(([list, here]) => {
      setBioKeys(list); setHereId(here)
      // La clé de ce téléphone n'est plus sur le compte (retirée ailleurs) : on peut la refaire.
      if (here && !list.some(k => k.id === here)) return forgetPasskey(id).then(() => { setBio(false); setHereId(null) })
    }).catch(() => { setBioKeys(null) })
  }
  useEffect(() => { if (me) loadBio() }, [me?.id, bio]) // eslint-disable-line react-hooks/exhaustive-deps -- loadBio recréé à chaque rendu : relu quand le compte ou l'état de l'empreinte change
  const activateBio = () => run(async () => {
    if (!me) return
    try { const r = await enablePasskey(me.id); setBio(true); if (r?.length) setCodes(r) } catch (e) { throw new Error(passkeyError(e), { cause: e }) }
  })
  const removeBio = (k: BioKey) => showDialog(t('Retirer « {nom} » ?', { nom: k.name || t('Téléphone') }),
    k.id === hereId ? t('Ce téléphone ne pourra plus se connecter avec l’empreinte. Vous pourrez la réactiver ensuite.')
      : t('Ce téléphone ne pourra plus se connecter avec l’empreinte.'), [
      { text: t('Annuler'), style: 'cancel' },
      { text: t('Retirer'), style: 'destructive', onPress: () => run(async () => {
        await deleteBioKey(k.id)
        if (me && k.id === hereId) { await forgetPasskey(me.id); setBio(false) }
        await loadBio()
      }) },
    ])
  // Arrivée depuis la proposition après connexion (« Activer ») : on lance l'activation une fois.
  const { passkey: autoPk, bloc } = useLocalSearchParams<{ passkey?: string; bloc?: string }>()
  const started = useRef(false)
  useEffect(() => {
    if (autoPk !== '1' || started.current || !me || !passkeyAvailable) return
    started.current = true
    passkeyDone(me.id).then(d => { if (!d) activateBio() })
  }, [autoPk, me?.id]) // eslint-disable-line react-hooks/exhaustive-deps -- activateBio recréé à chaque rendu : started limite l'activation à une par arrivée

  // ---- Clés d'accès, codes de secours
  const removeKey = (k: TwoFAStatus['passkeys'][number]) => {
    const last = tf && !tf.totp_enabled && tf.passkeys.length === 1
    showDialog(t('Retirer « {nom} » ?', { nom: k.name || t('Clé d’accès') }),
      last ? t('C’est votre seule méthode : la vérification en deux étapes sera désactivée.') : t('Elle ne servira plus pour se connecter.'), [
        { text: t('Annuler'), style: 'cancel' },
        { text: t('Retirer'), style: 'destructive', onPress: () => run(async () => { await deletePasskey(k.id); await load2fa(); await refresh() }) },
      ])
  }
  // Erreur (code faux) montrée dans la fenêtre : le message de la page est caché derrière.
  const submitRegen = async () => {
    setRegenErr('')
    try {
      const r = await regenerateCodes(regenCode.replaceAll(/\s/g, ''))
      setRegen(false); setRegenCode(''); setCodes(r.recovery_codes); await load2fa()
    } catch (e) { setRegenErr((e as Error)?.message || t('Erreur')) }
  }

  // ---- Appareils
  const revoke = (s: SessionRow) => {
    if (s.current) {
      showDialog(t('Se déconnecter de ce téléphone ?'), '', [
        { text: t('Annuler'), style: 'cancel' },
        { text: t('Se déconnecter'), style: 'destructive', onPress: () => { signOut() } },
      ])
      return
    }
    showDialog(t('Déconnecter « {nom} » ?', { nom: s.label }), t('Il faudra s’y reconnecter.'), [
      { text: t('Annuler'), style: 'cancel' },
      { text: t('Déconnecter'), style: 'destructive', onPress: () => run(async () => {
        const r = await revokeSession(s)
        if (r.current) { await signOut(); return }
        await loadDevs()
        return t('Appareil déconnecté.')
      }) },
    ])
  }
  const revokeOthers = () => showDialog(t('Déconnecter tous les autres appareils ?'), t('Ce téléphone reste connecté.'), [
    { text: t('Annuler'), style: 'cancel' },
    { text: t('Déconnecter'), style: 'destructive', onPress: () => run(async () => {
      const r = await revokeOtherSessions()
      await loadDevs()
      return r.signed_out > 1 ? t('{n} appareils déconnectés.', { n: r.signed_out }) : t('Les autres appareils sont déconnectés.')
    }) },
  ])
  const dropTrust = (d: TrustedRow) => run(async () => { await revokeTrusted(d.id); await loadDevs(); return t('Ce navigateur redemandera la vérification à la prochaine connexion.') })

  const sessions = devs?.sessions || []
  const others = sessions.filter(s => !s.current).length
  const shown = sessions.slice(0, shownCount(sessions.length, all))
  const trusted = devs?.trusted_devices || []
  const enabled = !!tf?.enabled
  const totpChanged = () => { load2fa(); refresh() }

  const offer = tf && !enabled ? (
    <Card>
      <Label>{t('Vérification en deux étapes')}</Label>
      <Row gap={space.md} style={{ alignItems: 'flex-start' }}>
        <View style={{ width: 40, height: 40, borderRadius: 12, backgroundColor: c.infoBg, alignItems: 'center', justifyContent: 'center' }}>
          <Icon name="shield" size={22} color={c.primary} />
        </View>
        <View style={{ flex: 1, gap: 2 }}>
          <Txt bold>{t('Protégez votre compte')}</Txt>
          <Txt small>{t('Chapote peut publier sur vos réseaux : avec une deuxième étape, quelqu’un qui connaît votre mot de passe ne peut pas entrer.')}</Txt>
        </View>
      </Row>
      <Button kind="primary" icon="shield" title={t('Utiliser une application d’authentification')} onPress={() => setTotpOpen(true)} />
      <Txt size={12} muted>{t('Ou ajoutez une clé d’accès (empreinte, visage, Windows Hello) sur le site cm.chapote.fr : Réglages → Sécurité et connexion.')}</Txt>
    </Card>
  ) : null

  const verification = tf && enabled ? (
    <Card>
      <Label>{t('Vérification en deux étapes')}</Label>
      <Row gap={6}>
        <Icon name="check" size={16} color={c.ok} />
        <Txt small style={{ flex: 1 }}><Txt small bold color={c.ok}>{t('Activée')}</Txt>{' · '}{tf.required ? t('Obligatoire pour votre compte.') : t('Demandée à la connexion, sauf sur vos appareils de confiance (14 jours).')}</Txt>
      </Row>

      {passkeyAvailable ? (
        <>
          <Sub>{t('Empreinte dans l’app')}</Sub>
          <Row gap={space.md} style={{ justifyContent: 'space-between' }}>
            <Txt small muted style={{ flex: 1 }}>{bio ? t('Activée sur ce téléphone : à la connexion, l’empreinte remplace le code.')
              : t('À la connexion dans l’app, votre empreinte ou votre visage remplace le code.')}</Txt>
            {!bio ? <Button small kind="primary" title={t('Activer')} onPress={activateBio} /> : null}
          </Row>
          {bioKeys?.map(k => (
            <Row key={k.id} gap={space.md} style={{ justifyContent: 'space-between', minHeight: 44 }}>
              <View style={{ flex: 1 }}>
                <Txt numberOfLines={1}>{k.name || t('Téléphone')}{k.id === hereId ? t(' (ce téléphone)') : ''}</Txt>
                <Txt size={12} muted>{k.last_used_at ? t('Utilisée {quand}', { quand: fmtAgo(k.last_used_at) }) : t('Ajoutée {quand}', { quand: fmtAgo(k.created_at) })}</Txt>
              </View>
              <Button small kind="danger" title={t('Retirer')} onPress={() => removeBio(k)} />
            </Row>
          ))}
        </>
      ) : null}

      <Sub>{t('Clés d’accès')}</Sub>
      {tf.passkeys.map(k => (
        <Row key={k.id} gap={space.md} style={{ justifyContent: 'space-between', minHeight: 44 }}>
          <View style={{ flex: 1 }}>
            <Txt numberOfLines={1}>{k.name || t('Clé d’accès')}</Txt>
            <Txt size={12} muted>{k.last_used_at ? t('Utilisée {quand}', { quand: fmtAgo(k.last_used_at) }) : k.created_at ? t('Ajoutée {quand}', { quand: fmtAgo(k.created_at) }) : t('Jamais utilisée')}</Txt>
          </View>
          {tf.required && !tf.totp_enabled && tf.passkeys.length === 1 ? null : <Button small kind="danger" title={t('Retirer')} onPress={() => removeKey(k)} />}
        </Row>
      ))}
      <Txt size={12} muted>{t('Windows Hello, Touch ID, empreinte du téléphone : elles s’ajoutent sur le site cm.chapote.fr (Réglages → Sécurité et connexion) et servent à vous connecter sur le site, même sans mot de passe.')}</Txt>

      <Sub>{t('Application d’authentification')}</Sub>
      <Row gap={space.md} style={{ justifyContent: 'space-between' }}>
        <Txt small muted style={{ flex: 1 }}>{tf.totp_enabled ? t('Activée : un code à 6 chiffres, sans réseau.') : t('Un code à 6 chiffres sur votre téléphone, en secours de la clé d’accès.')}</Txt>
        {tf.totp_enabled
          ? (tf.required && tf.passkeys.length === 0 ? null : <Button small kind="danger" title={t('Désactiver')} onPress={() => setTotpOpen(true)} />)
          : <Button small title={t('Configurer')} onPress={() => setTotpOpen(true)} />}
      </Row>

      <Sub>{t('Codes de secours')}</Sub>
      <Row gap={space.md} style={{ justifyContent: 'space-between' }}>
        <Txt small color={tf.recovery_remaining <= 2 ? c.warn : undefined} style={{ flex: 1 }}>
          {tf.recovery_remaining === 0 ? t('Plus aucun code : créez-en de nouveaux.')
            : tf.recovery_remaining === 1 ? t('1 code restant, à usage unique.') : t('{n} codes restants, à usage unique.', { n: tf.recovery_remaining })}
        </Txt>
        {tf.totp_enabled ? <Button small title={t('Nouveaux codes')} onPress={() => { setRegenCode(''); setRegenErr(''); setRegen(true) }} /> : null}
      </Row>
      {!tf.totp_enabled ? <Txt size={12} muted>{t('De nouveaux codes se créent avec votre clé d’accès, sur le site (Réglages → Sécurité et connexion).')}</Txt> : null}
    </Card>
  ) : null

  // Arrivée depuis l'alerte « Nouvelle connexion » : une fois la page chargée, défiler jusqu'aux appareils.
  const scroll = useRef<ScrollViewInstance>(null)
  const devicesY = useRef<number | null>(null)
  const scrolled = useRef(false)
  const toDevices = () => {
    if (bloc !== 'appareils' || scrolled.current || devicesY.current == null || !devs || !tf) return
    scrolled.current = true
    setTimeout(() => scroll.current?.scrollTo({ y: Math.max(0, (devicesY.current ?? 0) - 12), animated: true }), 150)
  }
  useEffect(toDevices, [bloc, devs, tf])
  useEffect(() => { scrolled.current = false }, [bloc])

  return (
    <View style={{ flex: 1 }}>
    <Screen onRefresh={() => { load2fa(); loadDevs() }} scrollRef={scroll}>
      {msg ? <Msg kind={msg.kind}>{msg.text}</Msg> : null}
      {offer}

      <View onLayout={e => { devicesY.current = e.nativeEvent.layout.y; toDevices() }}>
      <Card>
        <Label>{devs ? t('Appareils connectés · {n}', { n: sessions.length }) : t('Appareils connectés')}</Label>
        {!devs ? <Skeleton h={48} n={2} /> : (
          <>
            <Txt size={12} muted>{t('Un appareil que vous ne connaissez pas ? Déconnectez-le, puis changez votre mot de passe.')}</Txt>
            {shown.map((s, i) => {
              const where = appLabel(s.app, s.kind)
              const sub = [where ? t(where) : '', s.last_seen_at && !s.current ? t('dernière activité {quand}', { quand: fmtAgo(s.last_seen_at) }) : ''].filter(Boolean).join(' · ')
              return (
                <View key={`${s.kind}${s.id}`} style={{ gap: space.sm }}>
                  {i > 0 ? <Divider /> : null}
                  <Row gap={space.md} style={{ justifyContent: 'space-between' }}>
                    <View style={{ flex: 1, gap: 4 }}>
                      <Txt bold numberOfLines={1}>{s.label}</Txt>
                      {s.current || s.trusted ? (
                        <Row gap={6} wrap>
                          {s.current ? <Badge label={t('Cet appareil')} /> : null}
                          {s.trusted ? <Badge label={t('Appareil de confiance')} /> : null}
                        </Row>
                      ) : null}
                      {sub ? <Txt size={12} muted>{sub}</Txt> : null}
                    </View>
                    <Button small kind="danger" title={t('Déconnecter')} onPress={() => revoke(s)} />
                  </Row>
                </View>
              )
            })}
            {shown.length < sessions.length ? <Button small kind="ghost" title={t('Afficher les {n} autres', { n: sessions.length - shown.length })} onPress={() => setAll(true)} /> : null}
            {others > 0 ? <Button icon="logout" title={t('Déconnecter tous les autres appareils')} onPress={revokeOthers} /> : null}
          </>
        )}
      </Card>
      </View>

      {verification}

      {trusted.length ? (
        <Card>
          <Label>{t('Appareils de confiance')}</Label>
          <Txt size={12} muted>{t('« C’est mon appareil » se coche à la connexion sur le site : sur ces navigateurs, la vérification en deux étapes n’est redemandée que toutes les 2 semaines.')}</Txt>
          {trusted.map(d => (
            <Row key={d.id} gap={space.md} style={{ justifyContent: 'space-between', minHeight: 44 }}>
              <View style={{ flex: 1 }}>
                <Txt numberOfLines={1}>{d.label}</Txt>
                <Txt size={12} muted>{d.expires_at ? t('Jusqu’au {date}', { date: new Date(d.expires_at).toLocaleDateString(undefined, { day: 'numeric', month: 'long' }) }) : ''}</Txt>
              </View>
              <Button small kind="danger" title={t('Retirer')} onPress={() => dropTrust(d)} />
            </Row>
          ))}
        </Card>
      ) : null}

      <Card>
        <NavRow icon="settings" label={t('Mot de passe')} value={{ google: t('Compte créé avec Google : pas de mot de passe. Vous pouvez en créer un.'), apple: t('Compte créé avec Apple : la connexion passe par Apple, sans mot de passe.'), form: t('Le changer déconnecte vos autres appareils.') }[passwordSection(me?.auth_source)]}
          onPress={() => router.push('/account')} />
      </Card>

      <TwoFASheet visible={totpOpen} enabled={!!tf?.totp_enabled} onClose={() => setTotpOpen(false)} onChanged={totpChanged} />
      <Sheet visible={regen} title={t('Nouveaux codes de secours')} onClose={() => setRegen(false)}>
        <Txt muted>{t('Les anciens codes ne marcheront plus.')}</Txt>
        <Field label={t('Code de l’application d’authentification')} value={regenCode} onChangeText={setRegenCode}
          keyboardType="number-pad" textContentType="oneTimeCode" autoComplete="one-time-code" onSubmitEditing={submitRegen} />
        {regenErr ? <Msg kind="err">{regenErr}</Msg> : null}
        <Button kind="primary" title={t('Créer de nouveaux codes')} onPress={submitRegen} disabled={regenCode.replaceAll(/\s/g, '').length < 6} />
      </Sheet>
      <Sheet visible={!!codes} title={t('Vos codes de secours')} onClose={() => setCodes(null)}>
        <Txt muted>{t('Si vous n’avez plus votre clé d’accès ni votre téléphone, un de ces codes vous laisse entrer, une seule fois chacun. Gardez-les en lieu sûr (gestionnaire de mots de passe, papier) : ils ne seront plus affichés.')}</Txt>
        <Card><Txt selectable style={{ fontFamily: 'monospace', lineHeight: 24 }}>{(codes || []).join('\n')}</Txt></Card>
        <Button title={t('Copier les codes')} icon="copy" onPress={() => Clipboard.setStringAsync((codes || []).join('\n'))} />
        <Button kind="primary" title={t('Je les ai notés')} onPress={() => { setCodes(null); ok() }} />
      </Sheet>
    </Screen>
    {toast}
    </View>
  )
}
