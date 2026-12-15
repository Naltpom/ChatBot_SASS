// Adresses du site vers l'écran d'une autre app, partagées pour qu'aucune app n'importe l'autre.

/** Nouvelle automatisation de Chain Maker, pré-remplie d'un modèle du catalogue. */
export const templateHref = (key: string) => `/chain/new?modele=${encodeURIComponent(key)}`
