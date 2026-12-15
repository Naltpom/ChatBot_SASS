// FICHIER COPIÉ depuis shared/cm-core/socle/types-launch.ts : ne le modifiez pas ici (node shared/sync.mjs).
export interface LaunchStatus {
  available: boolean; maintenance: boolean; maintenance_end: string | null
  /** Ouverture programmée (CM_APP_OPEN_AT) ; vrai nombre d'inscrits, affiché à partir d'un seuil (sinon null). */
  opens_at?: string | null; waitlist_count?: number | null
}
export type BetaRole = 'cm' | 'createur' | 'agence' | 'marque' | 'autre'
export type BetaAccounts = '1' | '2-5' | '6-20' | '20+'
/** Prix prêt à payer par mois (« nsp » : ne sait pas encore). */
export type BetaPrice = 'gratuit' | '0-5' | '5-10' | '10-20' | '20-50' | '50+' | 'nsp'

export type LaunchAccess = 'ok' | 'waitlist' | 'maintenance' | 'provisional'

export interface BetaForm {
  role: BetaRole | null; accounts: BetaAccounts | null; price: BetaPrice | null
  instagram: string | null; tiktok: string | null; youtube: string | null; networks?: BetaNet[]
  android: boolean; ios?: boolean; play_email: string | null; notify: boolean; message: string | null
}

/** `step` : dernière étape franchie du questionnaire, de 0 (compte créé) à 7 (demande finalisée). */
export interface BetaEntry extends BetaForm {
  networks: BetaNet[]; ios: boolean
  created_at: string | null; invited_at: string | null; filled_at: string | null; step: number; timing?: BetaTiming | null
}

export interface LaunchMe extends LaunchStatus {
  access: LaunchAccess; journey?: 'classique' | 'planifier' | 'discussion'; staff: boolean; beta: boolean; entry: BetaEntry | null
  position: number | null; total: number; play_test_url: string | null
  /** « Plus rapide que X % des inscrits » (demande finalisée, à partir de 5 chronos). */
  speed?: { faster_than: number; count: number } | null
  /** Faux : adresse pas confirmée, pas de numéro (`position` null). */
  email_confirmed: boolean
}

/** Un compte indiqué dans le questionnaire (pseudo sans @, @chaîne ou lien YouTube, nom ou lien de Page Facebook). */
export interface BetaNet { p: BetaNetwork; h: string }

export interface BetaTiming {
  active_ms: number; steps: Partial<Record<BetaScreen, { ms: number; first_ms: number | null; visits: number }>>
  backs: number; resumes: number; edits: number; finished_at?: string | null
}

export type BetaNetwork = 'instagram' | 'tiktok' | 'youtube' | 'threads' | 'facebook'

/** Chrono du questionnaire : temps actif (onglet visible) en tout et par écran, temps avant le premier geste, retours
 *  en arrière, pauses, modifications après le ticket. L'API le borne et le fige à la finalisation. */
export type BetaScreen = 'intro' | 'role' | 'accounts' | 'networks' | 'price' | 'tests' | 'message'
