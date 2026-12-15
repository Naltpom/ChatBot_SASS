// FICHIER COPIÉ depuis shared/cm-core/apps/community/app.ts : ne le modifiez pas ici (node shared/sync.mjs).
import type { AppDef } from '../../socle/apps.ts'

export const COMMUNITY: AppDef = {
  id: 'community', name: 'Community Manager', color: '#1d4ed8', icon: 'comment', siteHome: '/commentaires',
  appHome: { route: '/inbox' }, featureKey: 'app_community', kind: 'app', maison: true, access: 'members',
}
