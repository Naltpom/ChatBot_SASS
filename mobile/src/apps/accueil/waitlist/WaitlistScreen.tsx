// Liste d'attente de la bêta privée (même rôle que cm/src/apps/accueil/waitlist/Waitlist.tsx) : connecté, mais pas encore
// d'accès (CM_APP_AVAILABLE=false côté API). Place dans la liste, étapes, profil bêta (rôle, comptes, pseudos,
// test Android avec l'adresse Google du téléphone). L'accès est relu au retour dans l'app.
import { useRef, useState } from 'react'
import { useRouter } from 'expo-router'
import { Linking, Pressable, Switch, View } from 'react-native'
import { ApiError, leaveWaitlist, requestEmailVerification, saveBetaForm, type BetaAccounts, type BetaForm, type BetaPrice, type BetaRole, type LaunchMe } from '../../../lib/api'
import { useSession } from '../../../lib/session'
import { useChanged, useChangedOrMount } from '../../../lib/hooks'
import { showDialog } from '../../../ui/dialog'
import { Button, Card, Chip, Field, H1, H2, Icon, Msg, PlatformLogo, Row, Screen, Txt } from '../../../ui/kit'
import { Logo } from '../../../ui/Logo'
import { radius, space, useTheme } from '../../../ui/theme'
import { locale, t } from '../../../lib/i18n'
import { useIdentity } from '../../../lib/identity'
import { confirmCheckOutcome, needsEmailConfirmation, waitlistFirstName } from '../../../lib/waitlist-logic'
import { track } from '../../../lib/analytics'

// Mesure d'audience (mêmes événements que le site) : questions du profil bêta, regroupées comme les écrans du
// questionnaire du site. Jamais la réponse elle-même.
type Question = 'role' | 'accounts' | 'networks' | 'price' | 'tests' | 'message'
const QUESTION: Partial<Record<keyof BetaForm, Question>> = {
  role: 'role', accounts: 'accounts', price: 'price', instagram: 'networks', tiktok: 'networks', youtube: 'networks',
  android: 'tests', play_email: 'tests', message: 'message',
}

const ROLES: [BetaRole, string][] = [
  ['cm', 'Community manager'], ['createur', 'Créateur ou créatrice'], ['agence', 'Agence'], ['marque', 'Marque'], ['autre', 'Autre'],
]
const ACCOUNTS: [BetaAccounts, string][] = [['1', '1'], ['2-5', '2 à 5'], ['6-20', '6 à 20'], ['20+', 'Plus de 20']]
const PRICES: [BetaPrice, string][] = [
  ['gratuit', 'Seulement si c’est gratuit'], ['0-5', 'Moins de 5 €'], ['5-10', '5 à 10 €'], ['10-20', '10 à 20 €'],
  ['20-50', '20 à 50 €'], ['50+', 'Plus de 50 €'], ['nsp', 'Je ne sais pas encore'],
]
const EMAIL_OK = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/
const EMPTY: BetaForm = { role: null, accounts: null, price: null, instagram: '', tiktok: '', youtube: '', android: false, play_email: '', notify: true, message: '' }

function Step({ n, title, sub, state }: { n: number; title: string; sub: string; state: 'done' | 'now' | 'next' }) {
  const { c } = useTheme()
  const bg = state === 'done' ? c.ok : state === 'now' ? c.primary : c.surface3
  const fg = state === 'next' ? c.muted : state === 'now' ? c.onPrimary : '#fff'
  return (
    <Row gap={space.md} style={{ alignItems: 'flex-start' }}>
      <View style={{ width: 28, height: 28, borderRadius: 14, backgroundColor: bg, alignItems: 'center', justifyContent: 'center' }}>
        {state === 'done' ? <Icon name="check" size={16} color="#fff" /> : <Txt small bold color={fg}>{String(n)}</Txt>}
      </View>
      <View style={{ flex: 1, gap: 2 }}>
        <Txt bold>{title}</Txt>
        <Txt small muted>{sub}</Txt>
      </View>
    </Row>
  )
}

// Adresse pas encore confirmée : pas de numéro sur la liste tant que le lien de confirmation n'est pas ouvert.
function ConfirmEmail({ email, onCheck }: { email: string; onCheck: () => Promise<LaunchMe | null> }) {
  const [sending, setSending] = useState(false)
  const [sent, setSent] = useState(false)
  const [checking, setChecking] = useState(false)
  const [checked, setChecked] = useState<'' | 'network' | 'pending'>('')
  const [err, setErr] = useState('')
  const resend = async () => {
    setErr(''); setSending(true)
    try { await requestEmailVerification(); setSent(true) } catch (e) { setErr((e as ApiError).message || t('L’envoi n’a pas marché. Réessayez dans un instant.')) } finally { setSending(false) }
  }
  const check = async () => {
    setChecking(true); setChecked('')
    try {
      const outcome = confirmCheckOutcome(await onCheck())
      if (outcome !== 'confirmed') setChecked(outcome)
    } finally { setChecking(false) }
  }
  return (
    <Card style={{ gap: space.md }}>
      <Row gap={space.md}>
        <Txt size={26}>✉️</Txt>
        <View style={{ flex: 1, gap: 2 }}>
          <H2>{t('Confirmez votre e-mail')}</H2>
          <Txt small muted>{t('Votre numéro sur la liste arrive dès que votre adresse est confirmée.')}</Txt>
        </View>
      </Row>
      <Txt>{t('Ouvrez le lien de confirmation envoyé à {email}.', { email })}</Txt>
      {sent ? <Msg kind="ok">{t('Nouveau lien envoyé à {email}.', { email })}</Msg> : null}
      {checked === 'pending' ? <Msg kind="info">{t('Adresse pas encore confirmée : ouvrez le lien de l’e-mail, puis réessayez.')}</Msg> : null}
      {checked === 'network' ? <Msg kind="err">{t('Connexion impossible : vérifiez votre réseau.')}</Msg> : null}
      {err ? <Msg kind="err">{err}</Msg> : null}
      <Button kind="primary" title={t('J’ai confirmé')} loading={checking} onPress={check} />
      <Button title={t('Renvoyer le lien')} loading={sending} disabled={sent} onPress={resend} />
    </Card>
  )
}

export default function Waitlist() {
  const { me, launch, reloadLaunch, refresh, signOut } = useSession()
  const { c } = useTheme()
  const router = useRouter()
  const entry = launch?.entry ?? null
  const filled = !!entry?.filled_at                  // la place est réservée dès l'arrivée ; le profil, ensuite
  const confirming = needsEmailConfirmation(launch)
  const [form, setForm] = useState<BetaForm>(EMPTY)
  // Jamais le début de l'adresse e-mail (nom posé par défaut à l'inscription) : champ vide, ticket neutre.
  const { identity } = useIdentity()
  const [name, setName] = useState(() => waitlistFirstName(me, identity?.first_name))
  const firstNameChanged = useChanged(identity?.first_name)
  if (firstNameChanged) { const f = identity?.first_name?.trim(); if (f) setName(n => n || f) }
  const [editing, setEditing] = useState(!filled)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [playErr, setPlayErr] = useState('')
  const [saved, setSaved] = useState(false)
  const [refreshing, setRefreshing] = useState(false)

  const entryChanged = useChangedOrMount(entry?.created_at, entry?.filled_at)
  if (entryChanged && entry) {
    setForm({ role: entry.role, accounts: entry.accounts, price: entry.price, instagram: entry.instagram || '', tiktok: entry.tiktok || '', youtube: entry.youtube || '',
      android: entry.android, play_email: entry.play_email || '', notify: entry.notify, message: entry.message || '' })
    setEditing(!entry.filled_at)
  }

  // Une fois par question et par passage sur l'écran.
  const answered = useRef(new Set<Question>())
  const answer = (k: keyof BetaForm) => {
    const ecran = QUESTION[k]
    if (!ecran || answered.current.has(ecran)) return
    answered.current.add(ecran)
    track('liste_attente_question', { ecran })
  }
  const intro = (action: 'modifier' | 'effacer' | 'deconnexion' | 'contact') => track('liste_attente_action', { action })  // pas « liste_attente_intro » : l'app n'a pas d'écran d'intro (entonnoir du site)
  const set = <K extends keyof BetaForm>(k: K, v: BetaForm[K]) => { setForm(f => ({ ...f, [k]: v })); setSaved(false); answer(k) }
  const toggleAndroid = (on: boolean) => { setForm(f => ({ ...f, android: on, play_email: on && !f.play_email ? (me?.email || '') : f.play_email })); setSaved(false); answer('android') }

  const save = async () => {
    setErr('')
    const play = (form.play_email || '').trim()
    if (form.android && play && !EMAIL_OK.test(play)) { setPlayErr(t('Adresse incomplète (ex. prenom@gmail.com).')); return }
    setBusy(true)
    try {
      await saveBetaForm({ ...form, play_email: form.android ? play || null : null, name: name.trim() || undefined })
      await refresh()                                  // prénom du compte (ticket) et profil relus
      setSaved(true); setEditing(false)
      if (!filled) track('liste_attente_ticket')       // premier envoi du profil seulement, comme le site
    } catch (e) { setErr((e as ApiError).message || t('L’enregistrement n’a pas marché. Réessayez.')) } finally { setBusy(false) }
  }
  const clear = () => showDialog(t('Effacer vos réponses ?'), t('Votre place reste réservée, mais vous ne serez plus prévenu par e-mail.'), [
    { text: t('Annuler'), style: 'cancel' },
    { text: t('Effacer mes réponses'), style: 'destructive', onPress: async () => {
      try { await leaveWaitlist(); intro('effacer'); await reloadLaunch(); setForm({ ...EMPTY, notify: false }); setEditing(true) } catch (e) { setErr((e as ApiError).message) }
    } },
  ])

  const since = entry?.created_at ? new Date(entry.created_at).toLocaleDateString(locale(), { day: 'numeric', month: 'long' }) : null
  const step2 = filled

  return (
    <Screen onRefresh={async () => { setRefreshing(true); await reloadLaunch(); setRefreshing(false) }} refreshing={refreshing}>
      <Row style={{ justifyContent: 'space-between', paddingTop: space.lg }}>
        <Row gap={space.sm}><Logo size={30} bg={c.logo} /><Txt bold size={17}>Chapote CM</Txt></Row>
        <Button small kind="ghost" icon="logout" title={t('Se déconnecter')} onPress={() => { intro('deconnexion'); signOut() }} />
      </Row>

      <View style={{ gap: space.sm, paddingTop: space.sm }}>
        <View style={{ alignSelf: 'flex-start', flexDirection: 'row', alignItems: 'center', gap: 6, paddingHorizontal: 10, paddingVertical: 5, borderRadius: 999, backgroundColor: c.infoBg }}>
          <View style={{ width: 7, height: 7, borderRadius: 4, backgroundColor: c.accent }} />
          <Txt small bold color={c.accent}>{t('Bêta privée').toUpperCase()}</Txt>
        </View>
        <H1>{step2 ? t('Vous êtes sur la liste.') : t('Votre place est réservée.')}</H1>
        <Txt muted>{step2
          ? t('Nous ouvrons la bêta par petits groupes, pour écouter chaque retour. Vous recevrez un e-mail dès que votre accès est prêt.')
          : t('Chapote CM s’ouvre par petits groupes. Dites-nous en un peu plus sur vous : c’est ce qui nous aide à choisir les premiers bêta-testeurs.')}</Txt>
      </View>

      {/* Ticket (la place dans la liste), ou confirmation de l'adresse tant qu'elle n'a pas de numéro */}
      {confirming ? <ConfirmEmail email={me?.email || ''} onCheck={reloadLaunch} /> : (
        <View style={{ backgroundColor: c.ink, borderRadius: radius.lg, padding: space.lg, gap: 4, overflow: 'hidden' }}>
          <View style={{ position: 'absolute', top: -60, left: -60, width: 200, height: 200, borderRadius: 100, backgroundColor: c.primary, opacity: 0.35 }} />
          <Txt small bold color={c.onInk} style={{ opacity: 0.75, letterSpacing: 1 }}>{t('Chapote CM · Bêta').toUpperCase()}</Txt>
          <Txt size={52} bold color={c.onInk} style={{ letterSpacing: -1, opacity: launch?.position ? 1 : 0.35 }}>{`N° ${launch?.position ?? '?'}`}</Txt>
          <Txt small color={c.onInk} style={{ opacity: 0.8 }}>
            {launch?.position ? t('Place réservée') : t('Votre numéro arrive avec votre profil')}
          </Txt>
          <View style={{ borderTopWidth: 1, borderStyle: 'dashed', borderColor: c.onInk, opacity: 0.3, marginVertical: space.sm }} />
          <Row style={{ justifyContent: 'space-between' }}>
            <Txt small bold color={c.onInk} numberOfLines={1} style={{ flex: 1, opacity: name.trim() ? 1 : 0.6 }}>{name.trim() || t('Votre prénom')}</Txt>
            {since ? <Txt small color={c.onInk} style={{ opacity: 0.75 }}>{t('Inscrit le {d}', { d: since })}</Txt> : null}
          </Row>
          {filled && entry?.android ? <Txt small bold color={c.onInk}>🤖 {t('Testeur Android')}</Txt> : null}
        </View>
      )}

      <Card style={{ gap: space.md }}>
        <Step n={1} title={t('Compte créé')} sub={t('Le même que sur chapote.fr')} state="done" />
        <Step n={2} title={t('Profil bêta')} sub={step2 ? t('Merci !') : t('Une minute, juste en dessous')} state={step2 ? 'done' : 'now'} />
        <Step n={3} title={t('Votre accès')} sub={t('Par e-mail, dès qu’une place s’ouvre')} state={step2 ? 'now' : 'next'} />
      </Card>

      {saved ? <Msg kind="ok">{t('Profil enregistré. On vous écrit dès que votre accès est prêt.')}</Msg> : null}

      {editing ? (
        <Card style={{ gap: space.lg }}>
          <View style={{ gap: 4 }}>
            <H2>{t('Votre profil bêta')}</H2>
            <Txt small muted>{t('Tout est facultatif. Plus vous en dites, mieux on prépare l’app pour vous.')}</Txt>
          </View>
          <Field label={t('Votre prénom')} value={name} onChangeText={v => { setName(v); setSaved(false) }} maxLength={80} placeholder={t('Ex. Camille')}
                 autoComplete="given-name" hint={t('Affiché sur votre ticket, et dans nos e-mails.')} />
          <View style={{ gap: space.sm }}>
            <Txt small bold>{t('Vous êtes')}</Txt>
            <Row wrap gap={space.sm}>
              {ROLES.map(([v, l]) => <Chip key={v} label={t(l)} selected={form.role === v} onPress={() => set('role', form.role === v ? null : v)} />)}
            </Row>
          </View>
          <View style={{ gap: space.sm }}>
            <Txt small bold>{t('Combien de comptes gérez-vous ?')}</Txt>
            <Row wrap gap={space.sm}>
              {ACCOUNTS.map(([v, l]) => <Chip key={v} label={t(l)} selected={form.accounts === v} onPress={() => set('accounts', form.accounts === v ? null : v)} />)}
            </Row>
          </View>
          <View style={{ gap: space.sm }}>
            <Txt small bold>{t('Combien seriez-vous prêt à payer par mois ?')}</Txt>
            <Txt small muted>{t('Juste pour nous aider, rien n’est décidé : Chapote CM est gratuit pendant la bêta.')}</Txt>
            <Row wrap gap={space.sm}>
              {PRICES.map(([v, l]) => <Chip key={v} label={t(l)} selected={form.price === v} onPress={() => set('price', form.price === v ? null : v)} />)}
            </Row>
          </View>
          <View style={{ gap: space.sm }}>
            <Txt small bold>{t('Vos réseaux')}</Txt>
            <Txt small muted>{t('Pour voir ce que vous publiez. Votre pseudo, ou le lien du profil.')}</Txt>
            {/* Champs fixes du formulaire de la bêta (contrat de l'API waitlist, BetaForm) : une nouvelle plateforme
                n'y ajoute pas de champ, d'où une liste à part du registre. */}
            {([['instagram', t('@pseudo Instagram')], ['tiktok', t('@pseudo TikTok')], ['youtube', t('@chaîne YouTube')]] as const).map(([p, ph]) => (
              <Row key={p} gap={space.sm}>
                <PlatformLogo platform={p} size={24} />
                <Field style={{ flex: 1 }} value={form[p] || ''} onChangeText={v => set(p, v)} placeholder={ph} autoCapitalize="none" autoCorrect={false} maxLength={p === 'youtube' ? 160 : 120} accessibilityLabel={ph} />
              </Row>
            ))}
          </View>

          <View style={{ borderRadius: radius.md, padding: space.md, gap: space.md, backgroundColor: form.android ? c.okBg : c.surface2 }}>
            <Pressable onPress={() => toggleAndroid(!form.android)} accessibilityRole="switch" accessibilityState={{ checked: form.android }}>
              <Row gap={space.md}>
                <Txt size={26}>🤖</Txt>
                <View style={{ flex: 1, gap: 2 }}>
                  <Txt bold>{t('Tester l’app Android avant tout le monde')}</Txt>
                  <Txt small muted>{t('Accès en avant-première sur Google Play, contre vos retours.')}</Txt>
                </View>
                <Switch value={form.android} onValueChange={toggleAndroid} trackColor={{ true: c.ok }} accessibilityLabel={t('Tester l’app Android avant tout le monde')} />
              </Row>
            </Pressable>
            {form.android ? (
              <View style={{ gap: space.sm }}>
                <Field label={t('Adresse Gmail de votre téléphone Android')} value={form.play_email || ''} onChangeText={v => { set('play_email', v); setPlayErr('') }}
                       keyboardType="email-address" autoCapitalize="none" autoCorrect={false} placeholder="prenom@gmail.com" maxLength={254} error={playErr || null}
                       hint={t('Google Play n’ouvre le test qu’au compte Google utilisé sur le téléphone (celui du Play Store).')} />
                <Txt small muted>• {t('Google Play demande 12 testeurs pendant 14 jours avant la sortie publique.')}</Txt>
                <Txt small muted>• {t('Gardez l’app installée pendant ces 14 jours, et dites-nous ce qui manque.')}</Txt>
              </View>
            ) : null}
          </View>

          <Field label={t('Qu’attendez-vous de Chapote CM ?')} multiline value={form.message || ''} onChangeText={v => set('message', v)} maxLength={1000}
                 placeholder={t('Comment publiez-vous aujourd’hui ? Qu’est-ce qui vous fait perdre du temps ?')} />
          <Pressable onPress={() => set('notify', !form.notify)} accessibilityRole="checkbox" accessibilityState={{ checked: form.notify }}>
            <Row gap={space.md}>
              <View style={{ width: 22, height: 22, borderRadius: 6, borderWidth: 2, borderColor: form.notify ? c.primary : c.borderStrong, backgroundColor: form.notify ? c.primary : 'transparent', alignItems: 'center', justifyContent: 'center' }}>
                {form.notify ? <Icon name="check" size={14} color={c.onPrimary} /> : null}
              </View>
              <Txt style={{ flex: 1 }}>{t('Prévenez-moi par e-mail quand Chapote CM ouvre au public.')}</Txt>
            </Row>
          </Pressable>
          {err ? <Msg kind="err">{err}</Msg> : null}
          <Button kind="primary" title={filled ? t('Enregistrer') : t('Envoyer mon profil')} loading={busy} onPress={save} />
          {filled ? <Button kind="ghost" title={t('Annuler')} onPress={() => setEditing(false)} /> : null}
          <Txt small faint>{t('Vos réponses servent seulement à préparer la bêta. Vous pouvez les effacer à tout moment ; elles partent aussi avec votre compte.')}</Txt>
        </Card>
      ) : entry && filled ? (
        <Card style={{ gap: space.sm }}>
          <Row style={{ justifyContent: 'space-between' }}>
            <H2>{t('Votre profil bêta')}</H2>
            <Button small title={t('Modifier')} onPress={() => { intro('modifier'); setEditing(true) }} />
          </Row>
          {entry.role ? <Txt><Txt muted>{t('Vous êtes')} : </Txt>{t(ROLES.find(r => r[0] === entry.role)?.[1] || '')}</Txt> : null}
          {entry.accounts ? <Txt><Txt muted>{t('Comptes gérés')} : </Txt>{t(ACCOUNTS.find(r => r[0] === entry.accounts)?.[1] || '')}</Txt> : null}
          {entry.price ? <Txt><Txt muted>{t('Prix par mois')} : </Txt>{t(PRICES.find(r => r[0] === entry.price)?.[1] || '')}</Txt> : null}
          {entry.instagram ? <Row gap={6}><PlatformLogo platform="instagram" size={16} /><Txt>@{entry.instagram}</Txt></Row> : null}
          {entry.tiktok ? <Row gap={6}><PlatformLogo platform="tiktok" size={16} /><Txt>@{entry.tiktok}</Txt></Row> : null}
          {entry.youtube ? <Row gap={6}><PlatformLogo platform="youtube" size={16} /><Txt>{entry.youtube}</Txt></Row> : null}
          <Txt><Txt muted>{t('App Android')} : </Txt>{entry.android ? t('Testeur · {email}', { email: entry.play_email || '' }) : t('Non')}</Txt>
          <Txt><Txt muted>{t('E-mail à l’ouverture')} : </Txt>{entry.notify ? t('Oui') : t('Non')}</Txt>
        </Card>
      ) : null}

      <Row wrap gap={space.lg} style={{ justifyContent: 'center', paddingTop: space.sm }}>
        <Txt small muted onPress={() => { intro('contact'); Linking.openURL('mailto:contact@chapote.fr').catch(() => {}) }}>{t('Écrire à Nathan')}</Txt>
        {filled ? <Txt small muted onPress={clear}>{t('Effacer mes réponses')}</Txt> : null}
        <Txt small muted onPress={() => router.push('/account')}>{t('Mon compte')}</Txt>
        <Txt small muted onPress={() => Linking.openURL('https://cm.chapote.fr/privacy').catch(() => {})}>{t('Confidentialité')}</Txt>
      </Row>
    </Screen>
  )
}
