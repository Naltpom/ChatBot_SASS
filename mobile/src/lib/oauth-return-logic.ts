// Écran oauth-return (app/oauth-return.tsx) : page du site où finir une connexion commencée ailleurs (site chapote.fr,
// autre compte). Jamais une adresse prise telle quelle dans le lien : sur le web (v2.cm.chapote.fr), n'importe qui peut
// fabriquer /oauth-return?url=…, d'où une redirection ouverte. On n'ouvre que le retour d'une plateforme connue sur
// cm.chapote.fr, ou (Android / iOS : lien système déjà filtré par +native-intent.tsx) une adresse de chapote.fr.
import { isPlatform } from '../core/platforms.ts'

const SITE = /^https:\/\/(?:cm\.)?chapote\.fr\/[^?#]*$/

/** Adresse du retour à ouvrir (sans la requête), ou null si la plateforme est inconnue. */
export function callbackPage(platform: string, url: string | undefined, web: boolean): string | null {
  if (platform !== 'drive' && !isPlatform(platform)) return null
  if (!web && url && SITE.test(url)) return url
  return `https://cm.chapote.fr/${platform}/callback`
}
