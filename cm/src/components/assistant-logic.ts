// Règles de l'Assistant Chapote CM sans React : audience et attributs du <script> de widget.js.

export type Look = { color: string; colorText: string; theme: 'light' | 'dark' }

/** Menu de départ du widget : visiteur ou membre. Simple drapeau, rien de personnel. */
export type Audience = 'guest' | 'member'

export const audienceOf = (signedIn: boolean): Audience => (signedIn ? 'member' : 'guest')

/** Attributs `data-*` du <script> de widget.js (clés de `dataset`), hors clé du bot. */
export function widgetDataset(look: Look, audience: Audience, openNow: boolean): Record<string, string> {
  const data: Record<string, string> = {
    color: look.color,
    colorText: look.colorText,
    theme: look.theme,
    // Adresse de la page sans paramètres (?account=…, codes de connexion) : seul le chemin part.
    urlMode: 'path',
    audience,
  }
  if (openNow) data.open = 'true'
  return data
}
