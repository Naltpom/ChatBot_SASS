import type { AppDef } from '../../socle/apps.ts'

export const CONTENT: AppDef = {
  id: 'content', name: 'Content Manager', color: '#c93f17', icon: 'calendar', siteHome: '/planning',
  appHome: { route: '/' }, featureKey: 'app_content', kind: 'app', maison: true, access: 'members',
}
