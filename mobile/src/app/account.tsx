// Mon compte : nom, mot de passe, confidentialité, suppression du compte (RGPD). La vérification en deux étapes
// (application d'authentification, codes de secours, clés d'accès, empreinte) est dans Réglages → Sécurité et
// connexion ; l'ancien lien /account?section=2fa y mène.
import * as WebBrowser from 'expo-web-browser'
import { Redirect, useLocalSearchParams, useRouter } from 'expo-router'
import { useEffect, useState } from 'react'
import { Linking } from 'react-native'
import { API_URL, call } from '../lib/http'
import { useSession } from '../lib/session'
import { Button, Card, Divider, Field, Label, Msg, Screen, Txt } from '../ui/kit'
import { NavRow } from '../features/settings'
import { showDialog } from '../ui/dialog'
import { t } from '../lib/i18n'
import { errorInfo } from '../lib/session-logic'
import { passwordSection } from '../lib/account-logic'

const PRIVACY_EMAIL = 'nathan.provost78990@gmail.com'
const send = <T,>(method: string, path: string, body?: unknown) => call<T>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) })

export default function Account() {
  const { me, refresh } = useSession()
  const router = useRouter()
  // Ancien lien « Sécuriser votre compte » : la vérification en deux étapes est dans Sécurité et connexion.
  const only2fa = useLocalSearchParams<{ section?: string }>().section === '2fa'
  const [name, setName] = useState(me?.name || '')
  useEffect(() => { if (me?.name) setName(n => n || me.name) }, [me?.name])
  const [msg, setMsg] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null)
  const [pw, setPw] = useState({ current: '', next: '' })
  const run = async (fn: () => Promise<string | undefined> | Promise<void>) => {
    setMsg(null)
    try { const r = await fn(); if (r) setMsg({ kind: 'ok', text: r }) } catch (e) { setMsg({ kind: 'err', text: errorInfo(e).message || t('Erreur') }) }
  }

  const saveName = () => run(async () => { await send('PATCH', '/api/auth/me', { name: name.trim() }); await refresh(); return t('Nom enregistré.') })
  const savePw = () => run(async () => {
    await send('POST', '/api/auth/password', { current_password: pw.current, new_password: pw.next })
    setPw({ current: '', next: '' })
    return t('Mot de passe changé.')
  })
  const [pwSent, setPwSent] = useState(false)
  const forgotCall = () => call('/api/auth/password/forgot', { method: 'POST', body: JSON.stringify({ email: me?.email }) })
  const forgot = () => run(async () => {
    await forgotCall()
    return t('Un lien pour choisir un mot de passe a été envoyé à {email}.', { email: me?.email ?? '' })
  })
  const askDelete = () => showDialog(t('Supprimer mon compte'),
    t('Toutes vos données Chapote seront supprimées sous 7 jours (comptes connectés, planning, bibliothèque, commentaires). Un e-mail de demande va s’ouvrir.'), [
      { text: t('Annuler'), style: 'cancel' },
      { text: t('Continuer'), style: 'destructive', onPress: () => {
        const subject = encodeURIComponent(t('Suppression de mon compte Chapote'))
        const body = encodeURIComponent(t('Bonjour,\n\nJe demande la suppression de mon compte Chapote et de toutes mes données.\nCompte : {email}\n\nMerci.', { email: me?.email ?? '' }))
        Linking.openURL(`mailto:${PRIVACY_EMAIL}?subject=${subject}&body=${body}`).catch(() => setMsg({ kind: 'err', text: t('Écrivez à {destinataire} depuis {email}.', { destinataire: PRIVACY_EMAIL, email: me?.email ?? '' }) }))
      } },
    ])

  const pwSection = passwordSection(me?.auth_source)

  if (only2fa) return <Redirect href="/settings/security" />
  return (
    <Screen>
      {msg ? <Msg kind={msg.kind}>{msg.text}</Msg> : null}
      <Card>
        <Label>{t('Profil')}</Label>
        <Txt small muted>{me?.email}</Txt>
        <Field label={t('Nom')} value={name} onChangeText={setName} autoCapitalize="words" />
        <Button title={t('Enregistrer le nom')} onPress={saveName} disabled={!name.trim() || name.trim() === me?.name} />
      </Card>

      {pwSection === 'google' && !pwSent ? (
        <Card>
          <Label>{t('Mot de passe')}</Label>
          <Txt small muted>{t('Votre compte a été créé avec Google : il n’a pas de mot de passe. Créez-en un pour pouvoir aussi vous connecter avec votre e-mail.')}</Txt>
          <Button kind="primary" title={t('Créer un mot de passe')} onPress={() => run(async () => { await forgotCall(); setPwSent(true); return t('Un e-mail a été envoyé à {email} : touchez le lien pour choisir votre mot de passe.', { email: me?.email ?? '' }) })} />
        </Card>
      ) : pwSection === 'google' ? null : pwSection === 'apple' ? (
        <Card>
          <Label>{t('Mot de passe')}</Label>
          <Txt small muted>{t('Compte créé avec Apple : la connexion passe par Apple, sans mot de passe.')}</Txt>
        </Card>
      ) : (
      <Card>
        <Label>{t('Mot de passe')}</Label>
        <Field label={t('Mot de passe actuel')} value={pw.current} onChangeText={v => setPw({ ...pw, current: v })} secureTextEntry autoComplete="current-password" />
        <Field label={t('Nouveau mot de passe')} value={pw.next} onChangeText={v => setPw({ ...pw, next: v })} secureTextEntry autoComplete="new-password" hint={t('8 caractères au moins.')} />
        <Button kind="primary" title={t('Changer le mot de passe')} onPress={savePw} disabled={!pw.current || pw.next.length < 8} />
        <Button kind="ghost" title={t('Mot de passe oublié ? Recevoir un lien')} onPress={forgot} />
      </Card>
      )}

      <Card>
        <NavRow icon="shield" label={t('Sécurité et connexion')} value={me?.twofa_enabled ? t('Vérification en deux étapes activée') : t('Vérification en deux étapes désactivée')}
          onPress={() => router.push('/settings/security')} />
      </Card>

      <Card>
        <Label>{t('Confidentialité')}</Label>
        <Button title={t('Politique de confidentialité')} icon="shield" onPress={() => WebBrowser.openBrowserAsync(`${API_URL}/privacy`)} />
        <Button title={t('Conditions d’utilisation')} icon="external" onPress={() => WebBrowser.openBrowserAsync(`${API_URL}/terms`)} />
        <Divider />
        <Txt bold>{t('Supprimer mon compte')}</Txt>
        <Txt small muted>{t('Toutes vos données sont supprimées sous 7 jours. Pour un réseau seulement : Comptes → Déconnecter.')}</Txt>
        <Button kind="danger" icon="trash" title={t('Supprimer mon compte')} onPress={askDelete} />
      </Card>
    </Screen>
  )
}
