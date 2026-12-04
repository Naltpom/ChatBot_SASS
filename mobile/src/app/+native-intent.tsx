// Liens système :
// - partage depuis la galerie (« <schéma de la build>://dataUrl=… ») → nouvelle publication ;
// - retour d'une connexion TikTok / YouTube / Instagram / Drive (lien Android sur
//   cm.chapote.fr/<plateforme>/callback ou chapote.fr/<plateforme>/callback) → écran de l'app qui
//   termine la connexion avec la session de l'app.
// Plateformes : celles du registre dont le retour s'ouvre dans l'app (appCallback : TikTok, YouTube, Instagram), plus
// Drive. À garder cohérent avec les intent filters de mobile/app.json (pathPrefix /<plateforme>/callback, non générés).
import { appCallbackPlatforms } from '../lib/platforms'

const CALLBACK = new RegExp(`^(?:https:\\/\\/(?:cm\\.)?chapote\\.fr)?\\/(${[...appCallbackPlatforms(), 'drive'].join('|')})\\/callback\\/?(\\?.*)?$`)

export function redirectSystemPath({ path }: { path: string; initial: boolean }) {
  try {
    if (path.includes('dataUrl=')) return '/new?shared=1'
    // Lien d'invitation https://cm.chapote.fr/api/cm/join?t=… ouvert dans l'app.
    const j = /^(?:https:\/\/cm\.chapote\.fr)?\/api\/cm\/join\/?\?(.*)$/.exec(path)
    if (j) { const t = new URLSearchParams(j[1]).get('t'); return t ? `/join?t=${encodeURIComponent(t)}` : '/' }
    const m = CALLBACK.exec(path)
    if (m) {
      const q = new URLSearchParams((m[2] || '').slice(1))
      q.set('platform', m[1])
      q.set('url', path.startsWith('http') ? path.split('?')[0] : '')
      return `/oauth-return?${q.toString()}`
    }
    return path
  } catch {
    return '/'
  }
}
