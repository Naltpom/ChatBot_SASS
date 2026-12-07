import { useEffect, useState } from 'react'
import { PLATFORM_LABEL } from '../../api'
import { PlatformLogo } from '../../components/PlatformLogo'
import { t } from '../../i18n'
import { texteTape, type EtatDemo } from './fonctions-logic.ts'

const A_TRAITER = 4
const OUVERTURE_MS = 350
const DEBUT_FRAPPE_MS = 800
const PAR_LETTRE_MS = 45
const APPUI_MS = 350
const PAUSE_MS = 500
const PAS_MS = 40

/** Instant de l'envoi : la frappe finie, une pause, puis l'appui sur « Publier ». */
const envoiMs = (reponse: string) => DEBUT_FRAPPE_MS + Array.from(reponse).length * PAR_LETTRE_MS + PAUSE_MS

/** Le fil à `ms` millisecondes du début de la démo (0 : rien d'ouvert ; Infinity : réponse envoyée). */
function Fil({ ms, reponse }: { ms: number; reponse: string }) {
  const envoi = envoiMs(reponse)
  const envoye = ms >= envoi
  const ouvert = ms >= OUVERTURE_MS && !envoye
  const appui = ms >= envoi - APPUI_MS && !envoye
  return (
    <div className="ta-fn-cm">
      <div className="ta-fn-tete">
        <b>{t('Commentaires')}</b>
        <span className="ta-fn-seg">
          <span className="ta-fn-seg-on">{t('À traiter')}<span className={envoye ? 'ta-fn-compte ta-fn-compte-moins' : 'ta-fn-compte'}>{envoye ? A_TRAITER - 1 : A_TRAITER}</span></span>
          <span>{t('Mot-clé')}</span><span>{t('Messages')}</span>
        </span>
      </div>
      <div className={envoye ? 'ta-fn-cc ta-fn-cc-fait' : 'ta-fn-cc'}>
        <span className="ta-fn-av ta-fn-av-a">C</span>
        <div className="ta-fn-cc-corps">
          <span className="ta-fn-cc-h"><b>Camille K.</b><PlatformLogo platform="instagram" size={10} />{PLATFORM_LABEL.instagram}</span>
          <span>{t('C’est quoi le morceau à la fin ?')}</span>
          <span className="ta-fn-suite">
            <span className={envoye ? 'ta-fn-avant ta-fn-cache' : 'ta-fn-avant'}>
              <span className="ta-fn-actions"><span className={ouvert ? 'ta-fn-lien ta-fn-lien-on' : 'ta-fn-lien'}>{t('Répondre')}</span><span>{t('Lu')}</span></span>
              <span className={ouvert ? 'ta-fn-champ' : 'ta-fn-champ ta-fn-cache'}>
                <span className="ta-fn-saisie">
                  <span className="ta-fn-cache"><span className="ta-fn-tape">{reponse}</span></span>
                  <span><span className="ta-fn-tape">{texteTape(reponse, ms - DEBUT_FRAPPE_MS, PAR_LETTRE_MS)}</span></span>
                </span>
                <span className="ta-fn-boutons"><span>{t('Annuler')}</span><span className={appui ? 'ta-fn-publier ta-fn-appui' : 'ta-fn-publier'}>{t('Publier')}</span></span>
              </span>
            </span>
            <span className={envoye ? 'ta-fn-apres' : 'ta-fn-apres ta-fn-cache'}>
              <span className="ta-fn-vous"><b>{t('Vous')}</b>{reponse}</span>
              <span className="ta-fn-repondu">{t('Répondu')}</span>
            </span>
          </span>
        </div>
      </div>
      <div className="ta-fn-cc">
        <span className="ta-fn-av ta-fn-av-b">T</span>
        <div className="ta-fn-cc-corps">
          <span className="ta-fn-cc-h"><b>Tom V.</b><PlatformLogo platform="youtube" size={10} />{PLATFORM_LABEL.youtube}</span>
          <span>{t('Tu publies la suite quand ?')}</span>
          <span className="ta-fn-actions"><span className="ta-fn-lien">{t('Répondre')}</span><span>{t('Lu')}</span></span>
        </div>
      </div>
    </div>
  )
}

/** Démo qui joue : une minuterie avance le temps jusqu'à l'envoi, puis s'arrête. Démontée (démo plus active), elle
 *  emporte sa minuterie ; remontée, elle repart de zéro. */
function Joue({ reponse }: { reponse: string }) {
  const [ms, setMs] = useState(0)
  useEffect(() => {
    const fin = envoiMs(reponse)
    const debut = performance.now()
    const id = window.setInterval(() => {
      const ecoule = performance.now() - debut
      setMs(ecoule)
      if (ecoule >= fin) window.clearInterval(id)
    }, PAS_MS)
    return () => window.clearInterval(id)
  }, [reponse])
  return <Fil ms={ms} reponse={reponse} />
}

/** Page Commentaires : une réponse tapée lettre par lettre, publiée, et « À traiter » passe de 4 à 3. */
export default function DemoCommentaires({ etat }: { etat: EtatDemo }) {
  const reponse = t('Merci ! Le titre est dans la description.')
  if (etat === 'joue') return <Joue reponse={reponse} />
  return <Fil ms={etat === 'fin' ? Number.POSITIVE_INFINITY : 0} reponse={reponse} />
}
