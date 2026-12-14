// Version du site, discrète, en bas de la barre latérale (ordinateur) : « v1.1.2 », « dev » en local.
import { t } from '../lib/i18n'
import { WEB_VERSION } from '../lib/version'

export function AppVersion() {
  return <p className="side-version" title={t('Version du site')}>{WEB_VERSION}</p>
}
