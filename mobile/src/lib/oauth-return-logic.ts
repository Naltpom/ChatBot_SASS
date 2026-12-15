// Page du site où finir une connexion commencée ailleurs (site chapote.fr, autre compte). L'adresse du lien n'est
// jamais ouverte telle quelle : sur le web, n'importe qui peut fabriquer /oauth-return?url=… et envoyer le code et le
// state vers un autre site. En natif, l'adresse posée par +native-intent.tsx (retour ouvert sur chapote.fr ou
// cm.chapote.fr) est gardée si elle est sur l'un de ces deux sites, sans requête ni fragment ; pour toute autre, c'est
// le retour de cm.chapote.fr.
import { isPlatform } from '../core/socle/platforms.ts'

const SITE = /^https:\/\/(?:cm\.)?chapote\.fr\/[^?#]*$/

/** Adresse du retour à ouvrir (sans la requête), ou null si la plateforme est inconnue. */
export function callbackPage(platform: string, url: string | undefined, web: boolean): string | null {
  if (platform !== 'drive' && !isPlatform(platform)) return null
  if (!web && url && SITE.test(url)) return url
  return `https://cm.chapote.fr/${platform}/callback`
}
