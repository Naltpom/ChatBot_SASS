// FICHIER COPIÉ depuis shared/cm-core/types-launch.ts : ne le modifiez pas ici (node shared/sync.mjs).
export interface LaunchStatus {
  available: boolean; maintenance: boolean; maintenance_end: string | null
  /** Ouverture programmée (CM_APP_OPEN_AT) ; vrai nombre d'inscrits, affiché à partir d'un seuil (sinon null). */
  opens_at?: string | null; waitlist_count?: number | null
}
export type BetaRole = 'cm' | 'createur' | 'agence' | 'marque' | 'autre'
export type BetaAccounts = '1' | '2-5' | '6-20' | '20+'
/** Prix prêt à payer par mois (« nsp » : ne sait pas encore). */
export type BetaPrice = 'gratuit' | '0-5' | '5-10' | '10-20' | '20-50' | '50+' | 'nsp'
