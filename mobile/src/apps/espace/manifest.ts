import { defineApp } from '../define.ts'

export default defineApp({
  id: 'espace',
  tabs: [{ name: 'assistant', hideable: true }],
  screens: [
    { name: 'accounts', options: { title: 'Mes réseaux' } },
    { name: 'people', options: { title: 'Partage' } },
    { name: 'settings/index', options: { title: 'Réglages' } },
    { name: 'settings/preferences', options: { title: 'Préférences' } },
    { name: 'settings/notifications', options: { title: 'Notifications' } },
    { name: 'settings/security', options: { title: 'Sécurité et connexion' } },
    { name: 'settings/help', options: { title: 'Aide et avis' } },
    { name: 'settings/apps', options: { title: 'Apps' } },
    { name: 'settings/ai', options: { title: 'IA & MCP' } },
    { name: 'settings/widgets', options: { title: 'Widgets' } },
    { name: 'activity', options: { title: 'Activité' } },
    { name: 'account', options: { title: 'Mon compte' } },
    { name: 'whats-new', options: { title: 'Quoi de neuf' } },
    { name: 'news/[id]', options: { title: 'Quoi de neuf' } },
  ],
})
