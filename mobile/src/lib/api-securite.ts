// Sécurité et connexion (Réglages → Sécurité) : appareils connectés et de confiance, vérification en deux étapes
// (application d'authentification, codes de secours, clés d'accès du compte). Mêmes routes, types et appels que le
// site (core/api-auth.ts), servis par chapote.fr (lib/route-logic.ts). L'empreinte de l'app : ./api.ts (BioKey).
import { call, callPage } from './http'
import { authCalls, securityCalls } from '../core/api-auth.ts'

export type { SessionRow, TrustedRow, TwoFAStatus } from '../core/api-auth.ts'
export const {
  getSessions, revokeSession, revokeOtherSessions, revokeTrusted, totpSetup, totpEnable, totpDisable, regenerateCodes, removePasskey,
} = securityCalls({ call, callPage })
export const { get2fa } = authCalls({ call, callPage })
