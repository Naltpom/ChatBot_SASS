// FICHIER COPIÉ depuis shared/cm-core/api-launch.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Lancement : bêta privée, liste d'attente, maintenance, questionnaire bêta. Types des réponses et appels, communs au
// site (cm/src/api.ts) et à l'app (mobile/src/lib/api.ts) : chaque projet passe son transport et sa langue
// (`launchCalls({ call, callPage }, getLang)` : le questionnaire bêta part avec la langue affichée). Restent dans
// chaque projet : la lecture de l'état sans session de l'app (fetchLaunchStatus de mobile/src/lib/http.ts, sur
// LAUNCH_STATUS_PATH), le chrono envoyé en `keepalive` et l'administration de la bêta (site). Routes jamais bloquées
// par la garde (api/src/services/cm_launch.py).
// Source unique : shared/cm-core/ (voir accounts.ts). Ni DOM ni React ici.
import { jsonInit, type Transport } from './api-base.ts'

/** « provisional » : compte provisoire d'un parcours d'inscription du site (pages/parcours) ; `journey` dit lequel. */
export type LaunchAccess = 'ok' | 'waitlist' | 'maintenance' | 'provisional'
export interface LaunchStatus {
  available: boolean; maintenance: boolean; maintenance_end: string | null
  /** Ouverture programmée (CM_APP_OPEN_AT) ; vrai nombre d'inscrits, affiché à partir d'un seuil (sinon null). */
  opens_at?: string | null; waitlist_count?: number | null
}
/** État public du lancement (sans session dans l'app). */
export const LAUNCH_STATUS_PATH = '/api/cm/launch/status'

export type BetaRole = 'cm' | 'createur' | 'agence' | 'marque' | 'autre'
export type BetaAccounts = '1' | '2-5' | '6-20' | '20+'
/** Prix prêt à payer par mois (« nsp » : ne sait pas encore). */
export type BetaPrice = 'gratuit' | '0-5' | '5-10' | '10-20' | '20-50' | '50+' | 'nsp'
export type BetaNetwork = 'instagram' | 'tiktok' | 'youtube'
/** Un compte indiqué dans le questionnaire (pseudo sans @, ou @chaîne / lien YouTube). */
export interface BetaNet { p: BetaNetwork; h: string }
/** Questionnaire. `networks` (comptes en liste) et `ios` ne sont remplis que par le site : l'app envoie le
 *  questionnaire sans eux. */
export interface BetaForm {
  role: BetaRole | null; accounts: BetaAccounts | null; price: BetaPrice | null
  instagram: string | null; tiktok: string | null; youtube: string | null; networks?: BetaNet[]
  android: boolean; ios?: boolean; play_email: string | null; notify: boolean; message: string | null
}
/** Chrono du questionnaire : temps actif (onglet visible) en tout et par écran, temps avant le premier geste, retours
 *  en arrière, pauses, modifications depuis le ticket. L'API le borne et le fige à la finalisation. */
export type BetaScreen = 'intro' | 'role' | 'accounts' | 'networks' | 'price' | 'tests' | 'message'
export interface BetaTiming {
  active_ms: number; steps: Partial<Record<BetaScreen, { ms: number; first_ms: number | null; visits: number }>>
  backs: number; resumes: number; edits: number; finished_at?: string | null
}
/** `step` : dernière étape franchie du questionnaire, de 0 (compte créé) à 7 (demande finalisée). */
export interface BetaEntry extends BetaForm {
  created_at: string | null; invited_at: string | null; filled_at: string | null; step: number; timing?: BetaTiming | null
}
/** Envoi du questionnaire : `final` faux = brouillon d'une étape ; vrai = demande finalisée (e-mail du ticket). */
export type BetaSave = Partial<BetaForm> & { name?: string; step?: number; final?: boolean; timing?: BetaTiming }
export interface LaunchMe extends LaunchStatus {
  access: LaunchAccess; journey?: 'classique' | 'planifier' | 'discussion'; staff: boolean; beta: boolean; entry: BetaEntry | null
  position: number | null; total: number; play_test_url: string | null
  /** « Plus rapide que X % des inscrits » (demande finalisée, à partir de 5 chronos). */
  speed?: { faster_than: number; count: number } | null
}

/** Appels du lancement, sur le transport du projet. `lang` : langue affichée, enregistrée avec le questionnaire. */
export function launchCalls(t: Transport, lang: () => string) {
  const send = <T>(method: string, path: string, body?: unknown) => t.call<T>(path, jsonInit(method, body))
  return {
    /** Avec la session (le site) ; l'app lit cet état sans session (fetchLaunchStatus). */
    getLaunchStatus: () => t.call<LaunchStatus>(LAUNCH_STATUS_PATH),
    getLaunchMe: () => t.call<LaunchMe>('/api/cm/launch/me'),
    saveBetaForm: (f: BetaSave) => send<LaunchMe>('PUT', '/api/cm/launch/me', { ...f, lang: lang() }),
    leaveWaitlist: () => send<LaunchMe>('DELETE', '/api/cm/launch/me'),
  }
}
