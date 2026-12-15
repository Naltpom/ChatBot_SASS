// Lien vers la même page publique dans l'autre langue que celle affichée (public-pages.ts) ; rien sans autre version.
import { Link, useLocation } from 'react-router-dom'
import { getLang, settingLang, type Lang } from '../../lib/i18n'
import { switchTarget } from '../../public-pages'

/** Nom de chaque langue dans cette langue : le lien se lit par qui parle la langue de la page visée. */
const LANG_NAME: Record<Lang, string> = { fr: 'Français', en: 'English' }

export default function LangSwitch({ className, style }: { className?: string; style?: React.CSSProperties }) {
  const { pathname } = useLocation()
  const target = switchTarget(pathname, getLang(), settingLang())
  if (!target) return null
  return (
    <Link to={target.path} hrefLang={target.lang} lang={target.lang} className={`lang-switch${className ? ` ${className}` : ''}`} style={style}>
      {LANG_NAME[target.lang]}
    </Link>
  )
}
