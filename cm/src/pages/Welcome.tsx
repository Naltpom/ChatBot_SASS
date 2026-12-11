// Bienvenue : les trois étapes annoncées par l'accueil (landing/etapes-logic), avec les mêmes mots.
// 1 Tes informations · 2 Tes comptes · 3 Première vidéo.
// L'étape de départ est la première non faite (on peut quitter et revenir) ; « Explorer d'abord » laisse regarder
// le planning sans rien connecter. Rien n'est bloquant : le site reste utilisable à tout moment.
// Ordinateur : même mise en page que connexion et inscription (formulaire à gauche, panneau de marque à droite).
import { useEffect, useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ALL, getPosts, PLATFORM_LABEL, startOAuth, type Platform } from '../api'
import { connectChoices } from './accounts-logic'
import { getIdentity, putIdentity, type Identity } from '../api/parcours'
import { Brand, Icon, Loading, Msg } from '../components/ui'
import { PlatformLogo } from '../components/PlatformLogo'
import { TooYoung } from '../components/TooYoung'
import { Invitations } from '../components/Invitations'
import { markWelcomeLeave, takeNewAccount, takeWelcomeReturn, WELCOME_STEPS } from '../onboarding'
import Demo from '../landing/Demo'
import { useSession } from '../session'
import { useChangedOrMount } from '../hooks'
import { t } from '../i18n'
import { platformDef } from '../core/platforms.ts'
import { betaNetworkStates, isOpen } from '../landing/plateformes-logic'

const NETWORKS = betaNetworkStates()
const OPEN = NETWORKS.filter(isOpen).map(n => n.name).join(' · ')
const SOON = NETWORKS.filter(n => !isOpen(n)).map(n => n.name).join(', ')

/** Type de compte attendu (clé i18n du registre commun). */
const hint = (p: Platform) => platformDef(p).signupHint

function Steps({ step }: { step: number }) {
  return (
    <ol className="reg-steps" aria-label={t('Étapes')}>
      {WELCOME_STEPS.map((l, i) => <li key={l} className={i + 1 <= step ? 'on' : ''} aria-current={i + 1 === step ? 'step' : undefined}>{t(l)}</li>)}
    </ol>
  )
}

/** Étape « Tes informations » (aussi celle de la finalisation des parcours d'inscription, pages/parcours). */
export function IdentityStep({ id, onDone, cta, intro }: { id: Identity; onDone: (i: Identity) => void; cta?: string; intro?: string }) {
  const [first, setFirst] = useState(id.first_name || '')
  const [last, setLast] = useState(id.last_name || '')
  const [born, setBorn] = useState(id.birth_date || '')
  const [ok, setOk] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const fixed = !!id.birth_date
  const missing = [!first.trim() && t('le prénom'), !last.trim() && t('le nom'), !born && t('la date de naissance'), !ok && t('l’accord sur les conditions')].filter(Boolean) as string[]
  const submit = async (e: FormEvent) => {
    e.preventDefault(); if (missing.length) return
    setErr(''); setBusy(true)
    try { onDone(await putIdentity({ first_name: first.trim(), last_name: last.trim(), birth_date: born, accept_terms: true })) }
    catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <form className="col" style={{ gap: 16 }} onSubmit={submit}>
      <div className="col" style={{ gap: 6 }}>
        <h1>{t('Faisons connaissance')}</h1>
        <p className="muted">{intro ?? t('Trois informations, puis on connecte tes comptes.')}</p>
      </div>
      {err && <Msg kind="err">{err}</Msg>}
      <label className="field" htmlFor="w-first">{t('Prénom')}
        <input id="w-first" className="input" value={first} onChange={e => setFirst(e.target.value)} autoComplete="given-name" maxLength={80} />
      </label>
      <label className="field" htmlFor="w-last">{t('Nom')}
        <input id="w-last" className="input" value={last} onChange={e => setLast(e.target.value)} autoComplete="family-name" maxLength={80} />
      </label>
      <label className="field" htmlFor="w-born">{t('Date de naissance')}
        <input id="w-born" className="input" type="date" value={born} disabled={fixed} max={new Date().toISOString().slice(0, 10)}
               onChange={e => setBorn(e.target.value)} autoComplete="bday" />
        {fixed && <span className="field-hint">{t('Déjà enregistrée. Une erreur ? Écris à contact@chapote.fr.')}</span>}
      </label>
      <label className="check small">
        <input type="checkbox" checked={ok} onChange={e => setOk(e.target.checked)} />
        <span>{t('J’accepte les ')}<a href={id.legal.cgu} target="_blank" rel="noreferrer">{t('conditions d’utilisation')}</a>{t(', les')}{' '}
          <a href={id.legal.cgv} target="_blank" rel="noreferrer">{t('conditions de vente')}</a>{t(' et la')}{' '}
          <a href={id.legal.privacy} target="_blank" rel="noreferrer">{t('politique de confidentialité')}</a>.</span>
      </label>
      <p className="tiny muted">{t('Chapote CM est réservé aux {n} ans et plus. Ta date de naissance ne sert qu’à le vérifier.', { n: id.min_age })}</p>
      <button className="btn btn-primary btn-lg btn-block" disabled={busy || missing.length > 0}>{cta ?? t('Continuer : connecter mes comptes')}</button>
      {missing.length > 0 && <p className="tiny muted" style={{ textAlign: 'center' }}>{t('Il manque : {items}.', { items: missing.join(', ') })}</p>}
    </form>
  )
}

export default function Welcome() {
  const nav = useNavigate()
  const { me, accounts, accountsReady, refresh, signOut, invitationList, setIdentity, config } = useSession()
  const [answered, setAnswered] = useState('')
  const [id, setId] = useState<Identity | null>(null)
  const [posted, setPosted] = useState<boolean | null>(null)
  const [step, setStep] = useState<number | null>(null)
  const [err, setErr] = useState('')
  const own = accounts.filter(a => a.mine !== false)

  // Arrivé ici (inscription, retour de connexion ou bouton Retour du navigateur) : les deux drapeaux ont servi.
  useEffect(() => { takeNewAccount(); takeWelcomeReturn() }, [])
  // Serveur pas à jour ou hors ligne : on ne bloque pas, l'étape 1 est simplement sautée.
  useEffect(() => { getIdentity().then(setId).catch(() => setId({ done: true, blocked_until: null, min_age: 15 } as Identity)) }, [])
  // Une publication déjà programmée ou publiée : la première vidéo est faite.
  useEffect(() => {
    getPosts(ALL, new Date(Date.now() - 365 * 864e5), new Date(Date.now() + 365 * 864e5), { limit: 1 })
      .then(p => setPosted(p.length > 0)).catch(() => setPosted(false))
  }, [])
  // Étape de départ : la première qui reste à faire.
  const start = step != null || !id || !accountsReady || posted === null ? null
    // Tout est déjà en place (connexion Google d'un compte existant, par exemple) : rien à guider.
    : id.done && !id.blocked_until && own.length && posted ? 'done'
      : !id.done ? 1 : !own.length ? 2 : 3
  const startChanged = useChangedOrMount(id, accountsReady, posted)
  if (startChanged && typeof start === 'number') setStep(start)
  useEffect(() => {
    if (start === 'done') nav('/planning', { replace: true })
  }, [id, accountsReady, posted]) // eslint-disable-line react-hooks/exhaustive-deps -- lancé quand identité, comptes et publications sont lus ; start et nav sont lus à ce moment

  const leave = async (start: () => Promise<{ authorize_url: string }>) => {
    setErr('')
    try { const { authorize_url } = await start(); markWelcomeLeave(); window.location.assign(authorize_url) }
    catch (e) { setErr((e as Error).message) }
  }

  const loading = step == null || !id
  // Retour possible jusqu'à l'étape 2 ; l'étape 1 n'est plus proposée une fois faite.
  const back = !loading && step > (id.done ? 2 : 1) ? step - 1 : null
  return (
    <div className="auth">
      <div className="auth-main">
        <div className="auth-top"><Brand />{!id?.blocked_until && step != null && step >= 2 && <Link to="/planning" className="small muted">{t('Explorer d’abord')}</Link>}</div>
        <div className="auth-form">
          {loading ? <Loading /> : (
            <>
              {!id.blocked_until && <Steps step={step} />}
              {err && <Msg kind="err">{err}</Msg>}
              {/* Sous l'âge minimum : même règle que l'app (compte créé, ouvert à l'anniversaire). */}
              {id.blocked_until ? <TooYoung id={id} onSignOut={signOut} /> : <>
              {step === 1 && <IdentityStep id={id} onDone={i => { setId(i); setIdentity(i); refresh(); setStep(2) }} />}
              {step === 2 && (
                <>
                  {/* Invité par quelqu'un : l'invitation d'abord (on n'a pas forcément de comptes à soi). */}
                  {answered && <Msg kind="ok">{answered}</Msg>}
                  {invitationList.length > 0 && (
                    <Invitations list={invitationList} title={invitationList.length > 1 ? t('{n} invitations t’attendent', { n: invitationList.length }) : t('Une invitation t’attend')}
                                 onAnswered={text => setAnswered(text)} />
                  )}
                  {invitationList.length > 1 && <Link to="/partage" className="small">{t('Voir toutes les invitations')}</Link>}
                  <div className="col" style={{ gap: 6 }}>
                    <h1>{invitationList.length > 0 || answered ? t('Tu as aussi tes propres comptes ? Connecte-les')
                      : me?.name ? t('{prenom}, connecte tes comptes', { prenom: me.name.split(' ')[0] }) : t('Connecte tes comptes')}</h1>
                    <p className="muted">{t('Chapote publie à ta place et relève tes chiffres. La connexion se fait sur la page officielle de chaque réseau, puis tu reviens ici.')}</p>
                  </div>
                  <div className="col" style={{ gap: 10 }}>
                    {connectChoices(config).map(p => {
                      const list = own.filter(a => a.platform === p)
                      return (
                        <button key={p} type="button" className="card row" style={{ gap: 12, textAlign: 'left', alignItems: 'center' }} onClick={() => leave(() => startOAuth(p, null))}
                                aria-label={list.length ? t('Ajouter un autre compte {plateforme}', { plateforme: PLATFORM_LABEL[p] }) : t('Connecter {plateforme}', { plateforme: PLATFORM_LABEL[p] })}>
                          <PlatformLogo platform={p} size={32} />
                          <span className="col" style={{ gap: 0, flex: 1, minWidth: 0 }}>
                            <b>{PLATFORM_LABEL[p]}</b>
                            <span className="small muted" style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{list.length ? list.map(a => a.name || a.handle).join(', ') : t(hint(p))}</span>
                          </span>
                          {list.length ? <span className="small strong" style={{ color: 'var(--ok)' }}><Icon name="check" size={16} /> {t('Connecté')}</span> : <span className="small strong" style={{ color: 'var(--primary)' }}>{t('Connecter')}</span>}
                        </button>
                      )
                    })}
                  </div>
                  <p className="small muted">{t('Tu peux en connecter plusieurs, et en ajouter d’autres plus tard.')}</p>
                  {own.length > 0
                    ? <button type="button" className="btn btn-primary btn-lg btn-block" onClick={() => setStep(3)}>{t('Continuer : ma première vidéo')}</button>
                    : <>
                        <button type="button" className="btn btn-lg btn-block" onClick={() => nav('/planning')}>{t('Explorer d’abord')}</button>
                        <p className="tiny muted" style={{ textAlign: 'center' }}>{t('Sans compte connecté, tu peux regarder le site ; il te proposera d’en connecter un quand il en aura besoin.')}</p>
                      </>}
                </>
              )}
              {step === 3 && (
                <>
                  <div className="col" style={{ gap: 6 }}>
                    <h1>{t('Dernière étape : ta première vidéo')}</h1>
                    <p className="muted">{t('C’est le moment où Chapote commence à travailler pour toi. Une minute suffit.')}</p>
                  </div>
                  <ol className="card col" style={{ gap: 10, margin: 0, paddingLeft: 36 }}>
                    <li>{t('Choisis une vidéo sur ton ordinateur.')}</li>
                    <li>{t('Écris la légende une fois : elle part sur chaque compte.')}</li>
                    <li>{t('Choisis l’heure. Chapote publie, même ordinateur éteint.')}</li>
                  </ol>
                  <Link className="btn btn-primary btn-lg btn-block" to="/nouvelle"><Icon name="plus" size={18} />{t('Planifier ma première vidéo')}</Link>
                  <Link className="btn btn-ghost btn-block" to="/planning">{t('Je le ferai plus tard')}</Link>
                </>
              )}
              {back != null && !id.blocked_until && (
                <button type="button" className="btn btn-ghost btn-sm" style={{ alignSelf: 'center' }} onClick={() => setStep(back)}>
                  <Icon name="left" size={14} />{t('Revenir à l’étape {n}', { n: back })}
                </button>
              )}
              </>}
            </>
          )}
        </div>
      </div>
      <aside className="auth-aside" aria-hidden="true">
        <div style={{ fontSize: 15, fontWeight: 600, color: '#a1a1a6' }}>
          {OPEN}{SOON && <><br />{t('Bientôt : {names}', { names: SOON })}</>}
        </div>
        <h2>{t('Planifie une fois.')}<br /><span className="em">{t('Publie partout.')}</span></h2>
        <div className="dm-frame"><Demo autoOnly /></div>
      </aside>
    </div>
  )
}
