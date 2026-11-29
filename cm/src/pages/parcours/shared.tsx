// Pièces communes des parcours d'inscription cachés (cm/src/parcours.ts) : pages en noindex, cadre (même mise en
// page que l'inscription), retour des connexions TikTok / YouTube / Instagram / Google Drive pendant un parcours
// provisoire.
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { exchangeDriveOAuth, exchangeOAuth, PLATFORM_LABEL, type Platform } from '../../api'
import { getJourney } from '../../api/parcours'
import { Brand, Loading, Msg } from '../../components/ui'
import { JOURNEY_PATHS, type Journey } from '../../parcours'
import { t } from '../../i18n'
import '../../parcours.css'

/** Les parcours ne sont pas liés et ne doivent pas être indexés. */
export function useNoIndex() {
  useEffect(() => {
    const m = document.createElement('meta')
    m.name = 'robots'; m.content = 'noindex,nofollow'
    document.head.appendChild(m)
    return () => { m.remove() }
  }, [])
}

/** Cadre des écrans de parcours : formulaire à gauche, panneau de marque à droite sur ordinateur. */
export function JourneyFrame({ children, top, wide, aside }: { children: ReactNode; top?: ReactNode; wide?: boolean; aside?: ReactNode }) {
  return (
    <div className="auth">
      <div className="auth-main">
        <div className="auth-top"><Brand />{top}</div>
        <div className={`auth-form${wide ? ' pc-wide' : ''}`}>{children}</div>
      </div>
      <aside className="auth-aside" aria-hidden="true">
        <div style={{ fontSize: 15, fontWeight: 600, color: '#a1a1a6' }}>TikTok · YouTube Shorts · Instagram Reels</div>
        <h2>{t('Planifiez une fois.')}<br /><span className="em">{t('Publiez partout.')}</span></h2>
        <p style={{ color: '#d1d1d6', fontSize: 17, maxWidth: 420 }}>{aside ?? t('Choisissez la vidéo et l’heure d’abord. Le compte se crée ensuite, en deux minutes.')}</p>
      </aside>
    </div>
  )
}

/** Inscription finalisée (nouvelle session normale) : rechargement complet sur le planning, avec le message de bienvenue
 *  (état d'historique lu par le routeur comme `location.state`). */
export function openPlanning(flash?: string) {
  window.history.replaceState({ usr: { flash: flash ?? t('Bienvenue ! Votre vidéo part dans votre Google Drive et sera publiée à l’heure prévue.') }, key: 'parcours', idx: 0 }, '', '/planning')
  window.location.reload()
}

/** Message d'arrivée sur le planning à la fin du parcours « discussion » (la vidéo de test est déjà publiée). */
export const discussionWelcome = () => t('Bienvenue ! Votre compte est prêt et votre vidéo de test part dans votre Google Drive.')

/** Retour d'une connexion (plateforme ou Google Drive) pendant un parcours provisoire : échange du code, puis retour
 *  au parcours. Drive : c'est la dernière étape ; si l'inscription est finalisée, la session devient normale et on
 *  ouvre le planning. */
export function JourneyCallback({ platform, journey }: { platform: Platform | 'drive'; journey: Journey }) {
  const nav = useNavigate()
  const [err, setErr] = useState('')
  const once = useRef(false)
  const back = JOURNEY_PATHS[journey]
  useEffect(() => {
    if (once.current) return
    once.current = true
    const p = new URLSearchParams(window.location.search)
    window.history.replaceState(null, '', window.location.pathname)
    const code = p.get('code'), state = p.get('state')
    if (p.get('error') || !code || !state) {
      setErr(p.get('error') === 'access_denied' || p.get('error_reason') === 'user_denied'
        ? t('Vous avez refusé l’accès : rien n’a été connecté.')
        : t('Connexion interrompue ({reason}).', { reason: p.get('error_description') || p.get('error') || t('réponse incomplète') }))
      return
    }
    const done = async () => {
      if (platform === 'drive') {
        await exchangeDriveOAuth(code, state)
        const s = await getJourney().catch(() => null)
        if (s && !s.provisional) { openPlanning(journey === 'discussion' ? discussionWelcome() : undefined); return }
      } else {
        await exchangeOAuth(platform, code, state)
      }
      nav(back, { replace: true })
    }
    done().catch(e => setErr((e as Error).message))
  }, []) // eslint-disable-line react-hooks/exhaustive-deps
  const label = platform === 'drive' ? 'Google Drive' : PLATFORM_LABEL[platform]
  return (
    <JourneyFrame>
      <h1>{t('Connexion {platform}', { platform: label })}</h1>
      {!err && <Loading label={t('Connexion en cours…')} />}
      {err && <><Msg kind="err">{err}</Msg><Link to={back} className="btn btn-block">{t('Revenir à ma publication')}</Link></>}
    </JourneyFrame>
  )
}
