// Parcours « classique » (cm/src/parcours.ts) : l'inscription habituelle (/inscription puis /bienvenue), sans rien
// changer. Ici, seulement le départ : l'API pose un marqueur signé (cookie httpOnly) qu'elle vérifie elle-même à la
// création du compte pour donner l'accès bêta et noter le parcours. Déjà connecté : le planning.
import { useEffect, useRef, useState } from 'react'
import { Navigate, useNavigate } from 'react-router-dom'
import { startJourney } from '../../api/parcours'
import { Loading, Msg } from '../../components/ui'
import { useSession } from '../../session'
import { JOURNEY_PATHS, markClassique } from '../../parcours'
import { JourneyFrame, useNoIndex } from './shared'
import { t } from '../../i18n'

export default function Classique() {
  useNoIndex()
  const { me, launch, ready } = useSession()
  const nav = useNavigate()
  const [err, setErr] = useState('')
  const once = useRef(false)
  const signedIn = !!me && launch?.access !== 'provisional'
  useEffect(() => {
    if (!ready || signedIn || once.current) return
    once.current = true
    startJourney('classique')
      .then(r => { if (r.next) markClassique(); nav(r.redirect || (r.journey && r.journey !== 'classique' ? JOURNEY_PATHS[r.journey] : r.next || '/inscription'), { replace: true }) })
      .catch(e => setErr((e as Error).message))
  }, [ready, signedIn]) // eslint-disable-line react-hooks/exhaustive-deps -- once borne le départ à un seul ; nav, neuve quand l'adresse change, est lue à ce moment
  if (ready && signedIn) return <Navigate to="/planning" replace />
  return (
    <JourneyFrame>
      {err ? <Msg kind="err">{err}</Msg> : <Loading />}
    </JourneyFrame>
  )
}
