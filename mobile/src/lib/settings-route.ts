// Anciennes adresses des Réglages (/settings?section=…, /settings?passkey=1 des versions d'avant le sommaire,
// liens de notifications) → la rubrique d'aujourd'hui. Sans React (testé : settings-route.test.ts).
export type SettingsTarget = { pathname: string; params?: Record<string, string> }

const SECTION: Record<string, string> = {
  notifications: '/settings/notifications',
  '2fa': '/settings/security', security: '/settings/security', securite: '/settings/security', passkey: '/settings/security',
  appearance: '/settings/preferences', apparence: '/settings/preferences', preferences: '/settings/preferences',
  help: '/settings/help', aide: '/settings/help', feedback: '/settings/help',
  account: '/account', compte: '/account', storage: '/storage', stockage: '/storage',
}

/** Rubrique à ouvrir pour ces paramètres de /settings ; null : le sommaire. */
export function settingsTarget(params: { section?: string; passkey?: string }): SettingsTarget | null {
  // « Activer l'empreinte » proposé après la connexion : l'activation se lance dans Sécurité.
  if (params.passkey === '1') return { pathname: '/settings/security', params: { passkey: '1' } }
  const to = params.section ? SECTION[params.section] : undefined
  return to ? { pathname: to } : null
}
