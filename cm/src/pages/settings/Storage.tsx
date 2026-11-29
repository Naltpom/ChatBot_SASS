// Réglages → Stockage Google Drive : les Drive reliés (où sont gardées les vidéos), dans l'ordre de remplissage.
import { StorageCard } from '../../components/Storage'
import { t } from '../../i18n'
import { SetHead } from './shared'

export default function StorageSettings() {
  return (
    <>
      <SetHead title={t('Stockage Google Drive')}>{t('Où sont gardées vos vidéos. Obligatoire pour publier.')}</SetHead>
      <StorageCard />
    </>
  )
}
