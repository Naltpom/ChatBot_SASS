import { aiSettingsWebPath } from '../../core/apps/espace/settings/ai-settings.ts'
import { isOAuth, PLATFORM_IDS } from '../../core/socle/platforms.ts'
import { SECTIONS } from '../../pages/settings/sections.ts'
import { defineApp, type AppRoute, type PageLoader } from '../define.ts'

const SECTION_PAGES: Record<string, PageLoader> = {
  compte: () => import('../../pages/settings/Account'),
  preferences: () => import('../../pages/settings/Preferences'),
  apps: () => import('../../pages/settings/AppsSettingsPage'),
  notifications: () => import('../../pages/settings/Notifications'),
  securite: () => import('../../pages/settings/Security'),
  stockage: () => import('../../pages/settings/Storage'),
  ia: () => import('../../pages/settings/AiSettings'),
  aide: () => import('../../pages/settings/Help'),
}
const callback = () => import('../../pages/Callback')

const settings: AppRoute[] = [
  { index: true, page: async () => ({ default: (await import('../../pages/Settings')).SettingsHome }) },
  ...SECTIONS.map(s => ({ path: s.id, page: SECTION_PAGES[s.id], title: s.short ?? s.label, tabTitle: s.label, back: '/reglages' })),
  { path: 'assistant-ia', redirect: aiSettingsWebPath('chatbot'), back: '/reglages' },
  { path: 'connexions-ia', redirect: aiSettingsWebPath('mcp'), back: '/reglages' },
  { path: '*', redirect: '/reglages', back: '/reglages' },
]

export default defineApp({
  id: 'espace',
  routes: [
    { path: '/reglages', page: () => import('../../pages/Settings'), title: 'Réglages', tabTitle: 'Réglages', backLabel: 'Retour aux réglages', children: settings },
    { path: '/comptes', page: () => import('../../pages/Accounts'), title: 'Mes réseaux', tabTitle: 'Mes réseaux' },
    { path: '/accounts', redirect: '/comptes' },
    { path: '/partage', page: () => import('../../pages/People'), title: 'Partage', tabTitle: 'Partage' },
    { path: '/invitations', redirect: '/partage' },
    { path: '/personnes', redirect: '/partage' },
    { path: '/equipe', redirect: '/partage' },
    // Liens des e-mails d'équipe communs à chapote.fr (email_service : /register).
    { path: '/register', redirect: '/partage' },
    { path: '/quoi-de-neuf', page: () => import('../../pages/WhatsNew'), title: 'Quoi de neuf' },
    ...PLATFORM_IDS.filter(isOAuth).map(p => ({ path: `/${p}/callback`, page: callback, props: { platform: p } })),
    { path: '/drive/callback', page: () => import('../../pages/DriveCallback') },
    { path: '/twitch/callback', page: () => import('../../pages/TwitchCallback') },
  ],
})
