// Réglages → Stockage : le stockage Chapote (où sont gardés les fichiers des publications), puis les Google Drive
// d'un tiroir qui en a déjà relié un.
import { StorageCard } from '../../components/Storage'
import { t } from '../../lib/i18n'
import { SetHead } from './shared'

export default function StorageSettings() {
  return (
    <>
      <SetHead title={t('Stockage')}>{t('Où sont gardés les fichiers de vos publications.')}</SetHead>
      <StorageCard />
    </>
  )
}
