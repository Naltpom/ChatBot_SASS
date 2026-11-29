// Réglages → Notifications. VERSION PROVISOIRE de la refonte : les notifications de ce navigateur, comme avant
// (WebPushSettings), dans la nouvelle rubrique. Le chantier « Notifications » la remplace (préférences par
// personne : Téléphone / Navigateur / E-mail, « Recevoir ici », réglages d'un compte via ?compte=).
import { WebPushSettings } from '../../components/WebPushSettings'
import { t } from '../../i18n'
import { SetHead, useSaved } from './shared'

export default function Notifications() {
  const [ok, toast] = useSaved()
  return (
    <>
      <SetHead title={t('Notifications')}>{t('La cloche en haut de l’écran garde toujours l’historique.')}</SetHead>
      <WebPushSettings onSaved={ok} />
      {toast}
    </>
  )
}
