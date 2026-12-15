// Libellés (en français, traduits avec t() à l'affichage) et couleurs des états et priorités des user stories :
// communs au carnet (Stories.tsx) et au tableau de bord (Admin.tsx).
import type { StoryPriority, StoryStatus } from '../../../lib/admin-public-api'
import type { Tone } from '../shared'

export const STORY_STATUSES: StoryStatus[] = ['idea', 'planned', 'in_progress', 'done', 'dropped']
export const STORY_STATUS_LABEL: Record<StoryStatus, string> = {
  idea: 'Idée', planned: 'Prévue', in_progress: 'En cours', done: 'Faite', dropped: 'Abandonnée',
}
export const STORY_STATUS_TONE: Record<StoryStatus, Tone> = { idea: 'info', planned: 'purple', in_progress: 'warn', done: 'ok', dropped: 'muted' }
export const STORY_PRIORITIES: StoryPriority[] = ['high', 'medium', 'low']
export const STORY_PRIORITY_LABEL: Record<StoryPriority, string> = { high: 'Haute', medium: 'Moyenne', low: 'Basse' }
export const STORY_PRIORITY_TONE: Record<StoryPriority, Tone> = { high: 'danger', medium: 'warn', low: 'muted' }
