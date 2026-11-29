// Liste d'attente de la bêta privée (CM_APP_AVAILABLE=false, services/cm_launch.py) : ce que voit une
// personne connectée qui n'a pas encore l'accès. Sa place, les étapes, et son profil bêta (rôle, comptes,
// pseudos, test Android avec l'adresse Google que demande Google Play). En attendant : la démo de l'app.
import { useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, leaveWaitlist, saveBetaForm, type BetaAccounts, type BetaForm, type BetaPrice, type BetaRole } from '../api'
import { PlatformLogo } from '../components/PlatformLogo'
import { Brand, Msg } from '../components/ui'
import { confirmDialog } from '../components/confirm'
import Demo from '../landing/Demo'
import { useSession } from '../session'
import { getLang, t } from '../i18n'
import { waitlistFirstName } from '../waitlist-logic'
import '../launch.css'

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

function Tick() {
  return <svg viewBox="0 0 20 20" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M4 10.5l4 4 8-9" /></svg>
}

function AndroidMark() {
  return (
    <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">
      <path fill="#34A853" d="M6 18c0 .55.45 1 1 1h1v3.5a1.5 1.5 0 003 0V19h2v3.5a1.5 1.5 0 003 0V19h1c.55 0 1-.45 1-1V8H6v10zM3.5 8A1.5 1.5 0 002 9.5v7a1.5 1.5 0 003 0v-7A1.5 1.5 0 003.5 8zm17 0a1.5 1.5 0 00-1.5 1.5v7a1.5 1.5 0 003 0v-7A1.5 1.5 0 0020.5 8zm-4.97-5.84l1.3-1.3a.5.5 0 10-.7-.7l-1.48 1.47A5.96 5.96 0 0012 1c-.96 0-1.86.23-2.66.63L7.85.15a.5.5 0 10-.7.7l1.31 1.31A5.97 5.97 0 006 7h12a5.97 5.97 0 00-2.47-4.84zM10 5H9V4h1v1zm5 0h-1V4h1v1z" />
    </svg>
  )
}

const dateFmt = (iso: string | null) => {
  if (!iso) return ''
  try { return new Intl.DateTimeFormat(getLang() === 'en' ? 'en-GB' : 'fr-FR', { day: 'numeric', month: 'long' }).format(new Date(iso)) } catch { return '' }
}

export default function Waitlist() {
  const { me, identity, launch, reloadLaunch, refresh, signOut } = useSession()
  const entry = launch?.entry ?? null
  const filled = !!entry?.filled_at                  // la place est réservée dès l'arrivée ; le profil, ensuite
  const [form, setForm] = useState<BetaForm>(EMPTY)
  // Jamais le début de l'adresse e-mail (nom posé par défaut à l'inscription) : champ vide, ticket neutre.
  const [name, setName] = useState(() => waitlistFirstName(me, identity?.first_name))
  const [editing, setEditing] = useState(!filled)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [saved, setSaved] = useState(false)
  const [playErr, setPlayErr] = useState('')

  useEffect(() => { document.title = `${t('Liste d’attente')} · Chapote CM` }, [])
  useEffect(() => {
    if (!entry) return
    setForm({
      role: entry.role, accounts: entry.accounts, price: entry.price, instagram: entry.instagram || '', tiktok: entry.tiktok || '',
      youtube: entry.youtube || '', android: entry.android, play_email: entry.play_email || '', notify: entry.notify, message: entry.message || '',
    })
    setEditing(!entry.filled_at)
  }, [entry?.created_at, entry?.filled_at]) // eslint-disable-line react-hooks/exhaustive-deps

  // L'accès peut être donné pendant que la page est ouverte : on relit l'état au retour sur l'onglet.
  useEffect(() => {
    const again = () => { if (document.visibilityState === 'visible') reloadLaunch() }
    document.addEventListener('visibilitychange', again)
    return () => document.removeEventListener('visibilitychange', again)
  }, [reloadLaunch])

  const set = <K extends keyof BetaForm>(k: K, v: BetaForm[K]) => { setForm(f => ({ ...f, [k]: v })); setSaved(false) }
  const toggleAndroid = (on: boolean) => {
    setForm(f => ({ ...f, android: on, play_email: on && !f.play_email ? (me?.email || '') : f.play_email }))
    setSaved(false)
  }

  const submit = async (e: FormEvent) => {
    e.preventDefault(); setErr('')
    const play = (form.play_email || '').trim()
    if (form.android && play && !EMAIL_OK.test(play)) { setPlayErr(t('Adresse incomplète (ex. prenom@gmail.com).')); document.getElementById('b-play')?.focus(); return }
    setBusy(true)
    try {
      await saveBetaForm({ ...form, play_email: form.android ? play || null : null, name: name.trim() || undefined })
      await refresh()                                  // prénom du compte (ticket) et profil relus
      setSaved(true); setEditing(false)
      window.scrollTo({ top: 0, behavior: 'smooth' })
    } catch (x) {
      setErr((x as ApiError).message || t('L’enregistrement n’a pas marché. Réessayez.'))
    } finally { setBusy(false) }
  }

  const clear = async () => {
    if (!await confirmDialog({ message: t('Effacer vos réponses ? Votre place reste réservée, mais vous ne serez plus prévenu par e-mail.'), confirmLabel: t('Effacer'), danger: true })) return
    try { await leaveWaitlist(); await reloadLaunch(); setForm({ ...EMPTY, notify: false }); setEditing(true) } catch (x) { setErr((x as ApiError).message) }
  }

  const position = launch?.position
  const step2 = filled

  return (
    <div className="lw">
      <header className="lw-top">
        <Brand />
        <div className="lw-who">
          <span className="lw-mail" title={me?.email}>{me?.email}</span>
          <button type="button" className="btn btn-sm" onClick={signOut}>{t('Se déconnecter')}</button>
        </div>
      </header>

      <main className="lw-main">
        <div className="lw-col">
          <section className="lw-hero" aria-labelledby="lw-title">
            <p className="lw-eyebrow"><i aria-hidden="true" />{t('Bêta privée')}</p>
            <h1 id="lw-title">{step2 ? t('Vous êtes sur la liste.') : t('Votre place est réservée.')}</h1>
            <p className="lw-lead">
              {step2
                ? t('Nous ouvrons la bêta par petits groupes, pour écouter chaque retour. Vous recevrez un e-mail dès que votre accès est prêt.')
                : t('Chapote CM s’ouvre par petits groupes. Dites-nous en un peu plus sur vous : c’est ce qui nous aide à choisir les premiers bêta-testeurs.')}
            </p>

            <div className="lw-ticket" aria-label={t('Votre ticket')}>
              <div className="lw-ticket-main">
                <span className="lw-ticket-k">{t('Chapote CM · Bêta')}</span>
                <span className={`lw-ticket-n${position ? '' : ' empty'}`}>N°&nbsp;{position ?? '?'}</span>
                <span className="lw-ticket-s">{position ? t('Place réservée') : t('Votre numéro arrive avec votre profil')}</span>
              </div>
              <div className="lw-ticket-side">
                {name.trim() ? <span>{name.trim()}</span> : <span className="lw-ticket-noname">{t('Votre prénom')}</span>}
                {entry?.created_at && <small>{t('Inscrit le {d}', { d: dateFmt(entry.created_at) })}</small>}
                {filled && entry?.android && <span className="lw-tag"><AndroidMark />{t('Testeur Android')}</span>}
              </div>
            </div>

            <ol className="lw-steps">
              <li className="done"><b aria-hidden="true"><Tick /></b><span><strong>{t('Compte créé')}</strong><small>{t('Le même que sur chapote.fr')}</small></span></li>
              <li className={step2 ? 'done' : 'now'} aria-current={step2 ? undefined : 'step'}>
                <b aria-hidden="true">{step2 ? <Tick /> : '2'}</b><span><strong>{t('Profil bêta')}</strong><small>{step2 ? t('Merci !') : t('Une minute, juste en dessous')}</small></span>
              </li>
              <li className={step2 ? 'now' : ''} aria-current={step2 ? 'step' : undefined}>
                <b aria-hidden="true">3</b><span><strong>{t('Votre accès')}</strong><small>{t('Par e-mail, dès qu’une place s’ouvre')}</small></span>
              </li>
            </ol>
          </section>

          {saved && <Msg kind="ok">{t('Profil enregistré. On vous écrit dès que votre accès est prêt.')}</Msg>}

          {editing ? (
            <form className="card lw-form" onSubmit={submit} noValidate aria-labelledby="lw-form-title">
              <div className="col" style={{ gap: 4 }}>
                <h2 id="lw-form-title">{t('Votre profil bêta')}</h2>
                <p className="muted small">{t('Tout est facultatif. Plus vous en dites, mieux on prépare l’app pour vous.')}</p>
              </div>

              <label className="field" htmlFor="b-name">{t('Votre prénom')}
                <input id="b-name" className="input" value={name} onChange={e => { setName(e.target.value); setSaved(false) }} maxLength={80} autoComplete="given-name" placeholder={t('Ex. Camille')} />
                <span className="field-hint">{t('Affiché sur votre ticket, et dans nos e-mails.')}</span>
              </label>

              <fieldset className="lw-set">
                <legend>{t('Vous êtes')}</legend>
                <div className="lw-chips">
                  {ROLES.map(([v, l]) => (
                    <button key={v} type="button" className="chip" aria-pressed={form.role === v} onClick={() => set('role', form.role === v ? null : v)}>{t(l)}</button>
                  ))}
                </div>
              </fieldset>

              <fieldset className="lw-set">
                <legend>{t('Combien de comptes gérez-vous ?')}</legend>
                <div className="lw-chips">
                  {ACCOUNTS.map(([v, l]) => (
                    <button key={v} type="button" className="chip" aria-pressed={form.accounts === v} onClick={() => set('accounts', form.accounts === v ? null : v)}>{t(l)}</button>
                  ))}
                </div>
              </fieldset>

              <fieldset className="lw-set">
                <legend>{t('Combien seriez-vous prêt à payer par mois ?')}</legend>
                <p className="field-hint">{t('Juste pour nous aider, rien n’est décidé : Chapote CM est gratuit pendant la bêta.')}</p>
                <div className="lw-chips">
                  {PRICES.map(([v, l]) => (
                    <button key={v} type="button" className="chip" aria-pressed={form.price === v} onClick={() => set('price', form.price === v ? null : v)}>{t(l)}</button>
                  ))}
                </div>
              </fieldset>

              <fieldset className="lw-set">
                <legend>{t('Vos réseaux')}</legend>
                <p className="field-hint">{t('Pour voir ce que vous publiez. Votre pseudo, ou le lien du profil.')}</p>
                <div className="lw-nets">
                  <label className="lw-net" htmlFor="b-ig"><PlatformLogo platform="instagram" size={22} /><span className="sr-only">Instagram</span>
                    <input id="b-ig" className="input" value={form.instagram || ''} onChange={e => set('instagram', e.target.value)} placeholder={t('@pseudo Instagram')} maxLength={120} autoCapitalize="none" spellCheck={false} />
                  </label>
                  <label className="lw-net" htmlFor="b-tt"><PlatformLogo platform="tiktok" size={22} /><span className="sr-only">TikTok</span>
                    <input id="b-tt" className="input" value={form.tiktok || ''} onChange={e => set('tiktok', e.target.value)} placeholder={t('@pseudo TikTok')} maxLength={120} autoCapitalize="none" spellCheck={false} />
                  </label>
                  <label className="lw-net" htmlFor="b-yt"><PlatformLogo platform="youtube" size={22} /><span className="sr-only">YouTube</span>
                    <input id="b-yt" className="input" value={form.youtube || ''} onChange={e => set('youtube', e.target.value)} placeholder={t('@chaîne YouTube')} maxLength={160} autoCapitalize="none" spellCheck={false} />
                  </label>
                </div>
              </fieldset>

              <div className={`lw-android${form.android ? ' on' : ''}`}>
                <label className="lw-switch" htmlFor="b-android">
                  <span className="lw-android-ico"><AndroidMark /></span>
                  <span className="lw-android-txt">
                    <strong>{t('Tester l’app Android avant tout le monde')}</strong>
                    <small>{t('Accès en avant-première sur Google Play, contre vos retours.')}</small>
                  </span>
                  <input id="b-android" type="checkbox" role="switch" checked={form.android} onChange={e => toggleAndroid(e.target.checked)} />
                  <i aria-hidden="true" />
                </label>
                {form.android && (
                  <div className="lw-android-more">
                    <label className="field" htmlFor="b-play">{t('Adresse Gmail de votre téléphone Android')}
                      <input id="b-play" className="input" type="email" inputMode="email" autoCapitalize="none" spellCheck={false}
                             value={form.play_email || ''} aria-invalid={!!playErr} aria-describedby="b-play-hint"
                             onChange={e => { set('play_email', e.target.value); if (playErr) setPlayErr('') }} placeholder="prenom@gmail.com" maxLength={254} />
                      {playErr && <span className="field-err" role="alert">{playErr}</span>}
                      <span id="b-play-hint" className="field-hint">{t('Google Play n’ouvre le test qu’au compte Google utilisé sur le téléphone (celui du Play Store).')}</span>
                    </label>
                    <ul className="lw-facts">
                      <li>{t('Google Play demande 12 testeurs pendant 14 jours avant la sortie publique.')}</li>
                      <li>{t('Gardez l’app installée pendant ces 14 jours, et dites-nous ce qui manque.')}</li>
                    </ul>
                  </div>
                )}
              </div>

              <label className="field" htmlFor="b-msg">{t('Qu’attendez-vous de Chapote CM ?')}
                <textarea id="b-msg" className="input" rows={3} maxLength={1000} value={form.message || ''} onChange={e => set('message', e.target.value)}
                          placeholder={t('Comment publiez-vous aujourd’hui ? Qu’est-ce qui vous fait perdre du temps ?')} />
              </label>

              <label className="check" htmlFor="b-notify">
                <input id="b-notify" type="checkbox" checked={form.notify} onChange={e => set('notify', e.target.checked)} />
                <span>{t('Prévenez-moi par e-mail quand Chapote CM ouvre au public.')}</span>
              </label>

              {err && <Msg kind="err">{err}</Msg>}
              <div className="lw-actions">
                <button className="btn btn-primary btn-lg" disabled={busy}>
                  {busy ? <><span className="spin" aria-hidden="true" />{t('Enregistrement…')}</> : filled ? t('Enregistrer') : t('Envoyer mon profil')}
                </button>
                {filled && <button type="button" className="btn btn-ghost" onClick={() => setEditing(false)}>{t('Annuler')}</button>}
              </div>
              <p className="tiny muted">{t('Vos réponses servent seulement à préparer la bêta. Vous pouvez les effacer à tout moment ; elles partent aussi avec votre compte.')} <Link to="/privacy">{t('Confidentialité')}</Link></p>
            </form>
          ) : entry && filled && (
            <section className="card lw-summary" aria-labelledby="lw-sum-title">
              <div className="card-head">
                <h2 id="lw-sum-title">{t('Votre profil bêta')}</h2>
                <button type="button" className="btn btn-sm" onClick={() => setEditing(true)}>{t('Modifier')}</button>
              </div>
              <dl>
                {entry.role && <><dt>{t('Vous êtes')}</dt><dd>{t(ROLES.find(r => r[0] === entry.role)?.[1] || '')}</dd></>}
                {entry.accounts && <><dt>{t('Comptes gérés')}</dt><dd>{t(ACCOUNTS.find(r => r[0] === entry.accounts)?.[1] || '')}</dd></>}
                {entry.price && <><dt>{t('Prix par mois')}</dt><dd>{t(PRICES.find(r => r[0] === entry.price)?.[1] || '')}</dd></>}
                {(entry.instagram || entry.tiktok || entry.youtube) && <><dt>{t('Réseaux')}</dt><dd className="lw-handles">
                  {entry.instagram && <span><PlatformLogo platform="instagram" size={16} />@{entry.instagram}</span>}
                  {entry.tiktok && <span><PlatformLogo platform="tiktok" size={16} />@{entry.tiktok}</span>}
                  {entry.youtube && <span><PlatformLogo platform="youtube" size={16} />{entry.youtube}</span>}
                </dd></>}
                <dt>{t('App Android')}</dt><dd>{entry.android ? t('Testeur · {email}', { email: entry.play_email || '' }) : t('Non')}</dd>
                <dt>{t('E-mail à l’ouverture')}</dt><dd>{entry.notify ? t('Oui') : t('Non')}</dd>
              </dl>
            </section>
          )}

          <footer className="lw-foot">
            <Link to="/avis">{t('Écrire à Nathan')}</Link>
            {filled && <button type="button" className="lw-linkbtn" onClick={clear}>{t('Effacer mes réponses')}</button>}
            <Link to="/privacy">{t('Confidentialité')}</Link>
            <Link to="/terms">{t('Conditions d’utilisation')}</Link>
          </footer>
        </div>

        <aside className="lw-aside" aria-label={t('Démo de l’app')}>
          <div className="dm-frame"><Demo /></div>
          <p>{t('En attendant, essayez la démo : c’est l’écran de l’app. Rien n’est publié.')}</p>
        </aside>
      </main>
    </div>
  )
}
