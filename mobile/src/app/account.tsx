// Mon compte : nom, mot de passe, confidentialité, suppression du compte (RGPD). La vérification en deux étapes
// (application d'authentification, codes de secours, clés d'accès, empreinte) est dans Réglages → Sécurité et
// connexion ; l'ancien lien /account?section=2fa y mène.
import * as WebBrowser from 'expo-web-browser'
import { Redirect, useLocalSearchParams, useRouter } from 'expo-router'
import { useEffect, useState } from 'react'
import { Linking } from 'react-native'
import { API_URL, ApiError } from '../lib/http'
import { changePassword, deleteAccount, forgotPassword, saveName } from '../lib/api'
import { useSession } from '../lib/session'
import { Button, Card, Divider, Field, Label, Msg, Screen, Txt } from '../ui/kit'
import { NavRow } from '../features/settings'
import { showDialog } from '../ui/dialog'
import { t } from '../lib/i18n'
import {
  deletionDone, deletionFallback, deletionFallsBackToEmail, deletionNeedsPassword, deletionRequest, deletionSsoHint, deletionWarning,
} from '../core/account-deletion.ts'
import { SSO_NAME, ssoSource } from '../core/sso.ts'

export default function Account() {
  const { me, refresh, signOut } = useSession()
  const router = useRouter()
  // Ancien lien « Sécuriser votre compte » : la vérification en deux étapes est dans Sécurité et connexion.
  const only2fa = useLocalSearchParams<{ section?: string }>().section === '2fa'
  const [name, setName] = useState(me?.name || '')
  useEffect(() => { if (me?.name) setName(n => n || me.name) }, [me?.name])
  const [msg, setMsg] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null)
  const [pw, setPw] = useState({ current: '', next: '' })
  const run = async (fn: () => Promise<string | void>) => {
    setMsg(null)
    try { const r = await fn(); if (r) setMsg({ kind: 'ok', text: r }) } catch (e: any) { setMsg({ kind: 'err', text: e?.message || t('Erreur') }) }
  }

  const saveMyName = () => run(async () => { await saveName(name.trim()); await refresh(); return t('Nom enregistré.') })
  const savePw = () => run(async () => {
    await changePassword(pw.current, pw.next)
    setPw({ current: '', next: '' })
    return t('Mot de passe changé.')
  })
  const forgot = () => run(async () => {
    await forgotPassword(me?.email ?? '')
    return t('Un lien pour choisir un mot de passe a été envoyé à {email}.', { email: me?.email ?? '' })
  })
  // Même suppression que le site (shared/cm-core/account-deletion.ts), lancée dans l'app (règle 5.1.1(v) de l'App
  // Store) : DELETE /api/auth/me, compte fermé tout de suite, accès révoqué chez Apple. L'e-mail à l'adresse RGPD ne
  // sert plus qu'en repli (serveur qui ne sait pas encore supprimer, ou en panne).
  const sso = ssoSource(me?.auth_source)
  const needsPw = deletionNeedsPassword(me?.auth_source)
  const [delOpen, setDelOpen] = useState(false)
  const [delPw, setDelPw] = useState('')
  const doDelete = () => run(async () => {
    try {
      await deleteAccount(needsPw ? delPw : undefined)
    } catch (e) {
      if (e instanceof ApiError && deletionFallsBackToEmail(e.status)) {
        await Linking.openURL(deletionRequest(me?.email).href).catch(() => {})
        return deletionFallback(me?.email, t)
      }
      throw e
    }
    // La session n'existe plus côté serveur : on la quitte ici après l'avoir dit.
    showDialog(t('Supprimer mon compte'), deletionDone(t), [{ text: t('OK'), onPress: () => { void signOut() } }])
  })
  const askDelete = () => showDialog(t('Supprimer mon compte'), deletionWarning(t), [
    { text: t('Annuler'), style: 'cancel' },
    { text: t('Supprimer mon compte'), style: 'destructive', onPress: needsPw ? () => setDelOpen(true) : doDelete },
  ])

  if (only2fa) return <Redirect href="/settings/security" />
  return (
    <Screen>
      {msg ? <Msg kind={msg.kind}>{msg.text}</Msg> : null}
      <Card>
        <Label>{t('Profil')}</Label>
        <Txt small muted>{me?.email}</Txt>
        <Field label={t('Nom')} value={name} onChangeText={setName} autoCapitalize="words" />
        <Button title={t('Enregistrer le nom')} onPress={saveMyName} disabled={!name.trim() || name.trim() === me?.name} />
      </Card>

      {/* Compte créé avec Google ou Apple : pas de mot de passe, la connexion passe par le fournisseur. Pas de
          « Créer un mot de passe » : le serveur n'envoie aucun lien à ces comptes (forgot_password, comptes locaux
          seulement), la personne aurait attendu un e-mail qui ne vient pas. */}
      {sso ? (
        <Card>
          <Label>{t('Mot de passe')}</Label>
          <Txt small muted>{t('Votre compte a été créé avec {fournisseur} : il n’a pas de mot de passe, la connexion passe par {fournisseur}.', { fournisseur: SSO_NAME[sso] })}</Txt>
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
        {sso ? <Txt small muted>{deletionSsoHint(me?.auth_source, t)}</Txt> : null}
        {delOpen ? (
          <>
            <Field label={t('Mot de passe')} value={delPw} onChangeText={setDelPw} secureTextEntry autoComplete="current-password" onSubmitEditing={doDelete} />
            <Button kind="danger" icon="trash" title={t('Supprimer mon compte')} onPress={doDelete} disabled={!delPw} />
            <Button kind="ghost" title={t('Annuler')} onPress={() => { setDelOpen(false); setDelPw('') }} />
          </>
        ) : <Button kind="danger" icon="trash" title={t('Supprimer mon compte')} onPress={askDelete} />}
      </Card>
    </Screen>
  )
}
