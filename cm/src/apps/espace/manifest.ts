import { aiSettingsWebPath } from '../../core/apps/espace/settings/ai-settings.ts'
import { isOAuth, PLATFORM_IDS } from '../../core/socle/platforms.ts'
import { SECTIONS } from './settings/sections.ts'
import { defineApp, type AppRoute, type PageLoader } from '../define.ts'

const SECTION_PAGES: Record<string, PageLoader> = {
  compte: () => import('./settings/Account'),
  preferences: () => import('./settings/Preferences'),
  apps: () => import('./settings/AppsSettingsPage'),
  notifications: () => import('./settings/Notifications'),
  securite: () => import('./settings/Security'),
  stockage: () => import('./settings/Storage'),
  ia: () => import('./settings/AiSettings'),
  aide: () => import('./settings/Help'),
}
const callback = () => import('./accounts/Callback')

const settings: AppRoute[] = [
  { index: true, page: async () => ({ default: (await import('./settings/SettingsPage')).SettingsHome }) },
  ...SECTIONS.map(s => ({ path: s.id, page: SECTION_PAGES[s.id], title: s.short ?? s.label, tabTitle: s.label, back: '/reglages' })),
  { path: 'assistant-ia', redirect: aiSettingsWebPath('chatbot'), back: '/reglages' },
  { path: 'connexions-ia', redirect: aiSettingsWebPath('mcp'), back: '/reglages' },
  { path: '*', redirect: '/reglages', back: '/reglages' },
]

export default defineApp({
  id: 'espace',
  routes: [
    { path: '/reglages', page: () => import('./settings/SettingsPage'), title: 'Réglages', tabTitle: 'Réglages', backLabel: 'Retour aux réglages', children: settings },
    { path: '/comptes', page: () => import('./accounts/AccountsPage'), title: 'Mes réseaux', tabTitle: 'Mes réseaux' },
    { path: '/comptes/groupes', page: () => import('./accounts/GroupsPage'), title: 'Mes réseaux', tabTitle: 'Groupes' },
    { path: '/accounts', redirect: '/comptes' },
    { path: '/partage', page: () => import('./sharing/PeoplePage'), title: 'Partage', tabTitle: 'Partage' },
    { path: '/invitations', redirect: '/partage' },
    { path: '/personnes', redirect: '/partage' },
    { path: '/equipe', redirect: '/partage' },
    // Liens des e-mails d'équipe communs à chapote.fr (email_service : /register).
    { path: '/register', redirect: '/partage' },
    { path: '/quoi-de-neuf', page: () => import('./news/WhatsNewPage'), title: 'Quoi de neuf' },
    { path: '/quoi-de-neuf/:id', page: () => import('./news/WhatsNewPage'), title: 'Quoi de neuf', back: '/quoi-de-neuf', backLabel: 'Toutes les nouveautés' },
    ...PLATFORM_IDS.filter(isOAuth).map(p => ({ path: `/${p}/callback`, page: callback, props: { platform: p } })),
    { path: '/drive/callback', page: () => import('./settings/DriveCallback') },
    { path: '/twitch/callback', page: () => import('./accounts/TwitchCallback') },
  ],
})
