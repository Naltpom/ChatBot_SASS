// Règle de la connexion propre au site, sans React (testée dans securite.test.ts) : quelles réponses 401 veulent dire
// « session perdue ». Re-vérification demandée par l'API (needsStepUp), origine d'une connexion, liste d'appareils et
// codes : règles communes avec l'app (core/security.ts).

/** Étapes de connexion : un 401 y veut dire « mauvais identifiants / code », pas « session perdue ».
 *  /api/auth/me : relu au chargement de la page (personne n'est encore connecté, rien à interrompre). */
const AUTH_FLOW = /^\/api\/auth\/(?:(?:login|register|google|apple|logout|logout-all|me|dev-login|password\/forgot|password\/reset)(?:\?|$)|2fa\/(?:login|passkey)\/)/

export const isAuthFlow = (path: string) => AUTH_FLOW.test(path)
