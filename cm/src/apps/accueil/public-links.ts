// Liens internes des pages publiques dans la langue affichée (règle : public-pages.ts). Module à part : i18n reste
// sans dépendance vers les registres des pages, qui partagent des modules avec le reste de l'app.
import { getLang, settingLang } from '../../lib/i18n'
import { localHref } from '../../public-pages'

/** Lien interne d'une page publique, vers la version de la page visée dans la langue affichée. */
export const localPath = (href: string): string => localHref(href, getLang(), settingLang())
