// Pièces communes des parcours d'inscription cachés (cm/src/parcours.ts) : pages en noindex, cadre (même mise en
// page que l'inscription), retour des connexions TikTok / YouTube / Instagram / Threads / Facebook / Google Drive
// pendant un parcours provisoire (Facebook : choix des Pages avant de revenir au parcours ; Instagram ou Threads refusé
// pendant la phase de test de Meta : aide pour accepter l'invitation de testeur, TesterHelp).
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ApiError, exchangeDriveOAuth, exchangeFacebook, exchangeOAuth, PLATFORM_LABEL, startOAuth, type FacebookPageChoice, type FacebookRefused, type Platform } from '../../api'
import { reportTesterFailure } from '../../api/comptes'
import { FacebookPagePicker, RefusedPages } from '../../components/FacebookPagePicker'
import { TesterHelp } from '../../components/TesterHelp'
import { askTesterUsername, callbackReport, isTesterPlatform, testerHelpFor, type ConnectFailure } from '../../core/meta-testers.ts'
import { getJourney } from '../../api/parcours'
import { Brand, Loading, Msg } from '../../components/ui'
import { JOURNEY_PATHS, type Journey } from '../../parcours'
import { t } from '../../i18n'
import { CM_PLATFORMS, platformDef } from '../../platforms'
import { betaNetworkStates, isOpen } from '../../landing/plateformes-logic'
import '../../parcours.css'

/** Les parcours ne sont pas liés et ne doivent pas être indexés. */
export function useNoIndex() {
  useEffect(() => {
    const m = document.createElement('meta')
    m.name = 'robots'; m.content = 'noindex,nofollow'
    document.head.append(m)
    return () => { m.remove() }
  }, [])
}

const NETWORKS = betaNetworkStates()
const OPEN = NETWORKS.filter(isOpen).map(n => n.name).join(' · ')
const SOON = NETWORKS.filter(n => !isOpen(n)).map(n => n.name).join(', ')

/** Cadre des écrans de parcours : formulaire à gauche, panneau de marque à droite sur ordinateur. */
export function JourneyFrame({ children, top, wide, aside }: { children: ReactNode; top?: ReactNode; wide?: boolean; aside?: ReactNode }) {
  return (
    <div className="auth">
      <div className="auth-main">
        <div className="auth-top"><Brand />{top}</div>
        <div className={`auth-form${wide ? ' pc-wide' : ''}`}>{children}</div>
      </div>
      <aside className="auth-aside" aria-hidden="true">
        <div style={{ fontSize: 15, fontWeight: 600, color: '#a1a1a6' }}>
          {OPEN}{SOON && <><br />{t('Bientôt : {names}', { names: SOON })}</>}
        </div>
        <h2>{t('Planifie une fois.')}<br /><span className="em">{t('Publie partout.')}</span></h2>
        <p style={{ color: '#d1d1d6', fontSize: 17, maxWidth: 420 }}>{aside ?? t('Choisis la vidéo et l’heure d’abord. Le compte se crée ensuite, en deux minutes.')}</p>
      </aside>
    </div>
  )
}

/** Inscription finalisée (nouvelle session normale) : rechargement complet sur le planning, avec le message de bienvenue
 *  (état d'historique lu par le routeur comme `location.state`). */
export function openPlanning(flash?: string) {
  window.history.replaceState({ usr: { flash: flash ?? t('Bienvenue ! Ta vidéo est programmée et sera publiée à l’heure prévue.') }, key: 'parcours', idx: 0 }, '', '/planning')
  window.location.reload()
}

/** Message d'arrivée sur le planning à la fin du parcours « discussion » (la vidéo de test est déjà publiée). */
export const discussionWelcome = () => t('Bienvenue ! Ton compte est prêt : retrouve ta vidéo de test dans ton planning.')

/** Retour d'une connexion (plateforme ou Google Drive) pendant un parcours provisoire : échange du code, puis retour
 *  au parcours. Drive : si l'inscription est finalisée, la session devient normale et on ouvre le planning. */
export function JourneyCallback({ platform, journey }: { platform: Platform | 'drive'; journey: Journey }) {
  const nav = useNavigate()
  const [err, setErr] = useState(() => {
    const p = new URLSearchParams(window.location.search)
    if (!p.get('error') && p.get('code') && p.get('state')) return ''
    return p.get('error') === 'access_denied' || p.get('error_reason') === 'user_denied'
      ? t('Tu as refusé l’accès : rien n’a été connecté.')
      : t('Connexion interrompue ({reason}).', { reason: p.get('error_description') || p.get('error') || t('réponse incomplète') })
  })
  const [failure, setFailure] = useState<ConnectFailure>(() => {
    const p = new URLSearchParams(window.location.search)
    return { callbackError: p.get('error'), callbackErrorCode: p.get('error_code') }
  })
  const [picker, setPicker] = useState<{ selection: string; pages: FacebookPageChoice[]; missing: string[] } | null>(null)
  const [refused, setRefused] = useState<FacebookRefused[] | null>(null)
  const once = useRef(false)
  const back = JOURNEY_PATHS[journey]
  useEffect(() => {
    if (once.current) return
    once.current = true
    const p = new URLSearchParams(window.location.search)
    window.history.replaceState(null, '', window.location.pathname)
    const code = p.get('code'), state = p.get('state')
    if (err || !code || !state) {
      const report = callbackReport(platform, failure)
      if (report && isTesterPlatform(platform)) reportTesterFailure(platform, { error: report }).catch(() => {})
      return
    }
    const done = async () => {
      if (platform === 'drive') {
        await exchangeDriveOAuth(code, state)
        const s = await getJourney().catch(() => null)
        if (s && !s.provisional) { openPlanning(journey === 'discussion' ? discussionWelcome() : undefined); return }
      } else if (platformDef(platform).pagePicker) {
        // Connexion par choix de Pages (Facebook) : les Pages à cocher avant de revenir au parcours.
        const r = await exchangeFacebook(code, state)
        setPicker({ selection: r.selection, pages: r.pages, missing: r.missing_scopes || [] })
        return
      } else {
        await exchangeOAuth(platform, code, state)
      }
      nav(back, { replace: true })
    }
    done().catch(e => {
      const ae = e as ApiError
      setErr(ae.message)
      if (ae.data?.code) setFailure({ apiCode: ae.data.code, usernameKnown: ae.data.username_known === true })
    })
  }, []) // eslint-disable-line react-hooks/exhaustive-deps -- échange du code une seule fois au montage, l'adresse est vidée aussitôt ; back, err, failure, journey, platform et nav sont lus à ce moment
  const tester = testerHelpFor(platform, failure)
  const retry = async () => {
    if (!tester) return
    try { window.location.assign((await startOAuth(tester, null)).authorize_url) } catch (e) { setErr((e as Error).message) }
  }
  const label = platform === 'drive' ? 'Google Drive' : CM_PLATFORMS[platform].connectName?.() ?? PLATFORM_LABEL[platform]
  return (
    <JourneyFrame>
      <h1>{t('Connexion {platform}', { platform: label })}</h1>
      {!err && !picker && !refused && <Loading label={t('Connexion en cours…')} />}
      {!err && picker && !refused && (
        <FacebookPagePicker selection={picker.selection} pages={picker.pages} missingScopes={picker.missing}
                            onDone={r => (r.refused.length ? setRefused(r.refused) : nav(back, { replace: true }))} />
      )}
      {refused && <><RefusedPages refused={refused} /><Link to={back} replace className="btn btn-primary btn-block">{t('Revenir à ma publication')}</Link></>}
      {err && tester && <TesterHelp platform={tester} askUsername={askTesterUsername(tester, failure)} onRetry={retry} />}
      {err && <>{!tester && <Msg kind="err">{err}</Msg>}<Link to={back} className="btn btn-block">{t('Revenir à ma publication')}</Link></>}
    </JourneyFrame>
  )
}
