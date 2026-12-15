/** Erreur d'appel à l'API sans réponse exploitable : réseau (statut 0 ou absent) ou serveur en panne (5xx). Réessayer
 *  la même demande a un sens ; un autre statut est un refus. */
export function isUnreachable(e: unknown): boolean {
  const status = (e as { status?: number } | null)?.status
  return status === undefined || status === 0 || status >= 500
}
