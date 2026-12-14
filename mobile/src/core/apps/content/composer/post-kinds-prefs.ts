// FICHIER COPIÉ depuis shared/cm-core/apps/content/composer/post-kinds-prefs.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Préférence « types indisponibles masqués » de la grille du choix du type, commune au site et à l'app. Module sans
// dépendance : l'appel HTTP qui la lit est chargé au démarrage du site, sans rien des types de publication.

/** Types indisponibles masqués dans la grille (GET /api/cm/profile/apps → hide_unavailable_kinds) ; valeur illisible :
 *  visibles. */
export const hideUnavailableKinds = (raw: unknown): boolean =>
  !!raw && typeof raw === 'object' && (raw as Record<string, unknown>).hide_unavailable_kinds === true

/** Mémoire de la préférence pour un écran : le dernier choix connu de chaque personne, appliqué tout de suite à la
 *  grille rouverte. Une lecture du serveur arrivée après un clic de la personne est ignorée : partie avant le clic,
 *  elle rendrait l'ancien choix. */
export function hidePrefMemory() {
  let last: { user: number; hide: boolean } | null = null
  return {
    /** Valeur de départ de la grille pour cette personne. */
    initial: (user: number): boolean => last?.user === user && last.hide,
    /** Lecture du serveur ; null : ignorée, la personne a déjà choisi sur cet écran. */
    read: (user: number, hide: boolean, touched: boolean): boolean | null => {
      if (touched) return null
      last = { user, hide }
      return hide
    },
    /** Choix de la personne, gardé pour la prochaine ouverture. */
    choose: (user: number, hide: boolean): boolean => {
      last = { user, hide }
      return hide
    },
  }
}
