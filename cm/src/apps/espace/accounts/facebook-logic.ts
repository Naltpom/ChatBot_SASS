// Choix des Pages Facebook au retour de la connexion (apps/espace/accounts/Callback.tsx, parcours : pages/journeys/shared.tsx) :
// logique pure, testée par facebook-logic.test.ts. L'échange du code ne connecte rien : il rend les Pages de la
// personne ; elle coche celles à connecter, puis /facebook/pages/connect les connecte (et dit celles refusées).
import { isPlatform, platformDef } from '../../../core/socle/platforms.ts'

export interface PageChoiceLike { id: string; can_publish: boolean; connected: boolean }

/** Cochées au départ : les Pages déjà connectées ; sinon, s'il n'y a qu'une Page où publier, celle-là. */
export function initialSelection(pages: PageChoiceLike[]): Set<string> {
  const connected = pages.filter(p => p.connected).map(p => p.id)
  if (connected.length) return new Set(connected)
  const publishable = pages.filter(p => p.can_publish)
  return new Set(publishable.length === 1 ? [publishable[0].id] : [])
}

/** Pages à envoyer, dans l'ordre de la liste (une Page cochée qui n'est plus listée est ignorée). */
export function pickedIds(pages: { id: string }[], selected: ReadonlySet<string>): string[] {
  return pages.filter(p => selected.has(p.id)).map(p => p.id)
}

/** Reconnexion en lot : le compte à noter au retour. La Page attendue si elle vient d'être connectée, sinon la
 *  première connectée (la file notera « un autre compte »). */
export function returnedAccount(accounts: { platform: string; id: number }[], expected: { platform: string; id: number } | null): number | null {
  // Comptes de la plateforme à choix de Pages (registre commun : `pagePicker`, Facebook).
  const pages = (p: string) => isPlatform(p) && platformDef(p).pagePicker
  const fb = accounts.filter(a => pages(a.platform))
  if (expected && pages(expected.platform) && fb.some(a => a.id === expected.id)) return expected.id
  return fb[0]?.id ?? null
}

/** Pages refusées, une ligne chacune : « Nom : raison ». */
export function refusedLines(refused: { id: string; name?: string | null; message: string }[] | null | undefined): string[] {
  return (refused || []).map(r => `${r.name || r.id} : ${r.message}`)
}
