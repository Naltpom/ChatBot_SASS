import type { AppDef } from '../../socle/apps.ts'

export const CLIP: AppDef = {
  id: 'clip', name: 'Clip Maker', color: '#7e22ce', icon: 'video', siteHome: '/clip-maker',
  appHome: { route: '/clip' }, featureKey: 'app_clip', kind: 'app', maison: false, access: 'invited',
}
