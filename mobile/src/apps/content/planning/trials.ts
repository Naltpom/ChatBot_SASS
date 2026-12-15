// Chiffres des versions d'essai d'un Reel Instagram (encart de la fiche de publication). Contrat : docs/CM_ROUTINES.md §11.
import { call } from '../../../lib/http'
import { trialStatsPath, type TrialComparison } from '../../../core/apps/content/composer/trial-compare.ts'

export const getTrialStats = (postId: number) => call<TrialComparison>(trialStatsPath(postId))
