// FICHIER COPIÉ depuis shared/cm-core/apps/chain/app.ts : ne le modifiez pas ici (node shared/sync.mjs).
import type { AppDef } from '../../socle/apps.ts'

export const CHAIN: AppDef = {
  id: 'chain', name: 'Chain Maker', color: '#047857', icon: 'bolt', siteHome: '/chain',
  appHome: { route: '/chain' }, featureKey: 'app_chain', kind: 'app', maison: false, access: 'cm_admins',
}
