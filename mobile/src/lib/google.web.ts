// Web (essai v2.cm.chapote.fr) : pas de connexion Google native. L'écran de connexion renvoie vers cm.chapote.fr
// (bouton Google du site, même cookie de session sur *.chapote.fr) : le bouton Google Identity Services du site
// demanderait d'ajouter l'origine de la v2 dans la console Google (client OAuth web), voir login.tsx.
export const nativeGoogleAvailable = false
export async function googleIdToken(): Promise<string | null> { return null }
