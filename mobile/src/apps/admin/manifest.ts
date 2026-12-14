import { defineApp } from '../define.ts'

export default defineApp({
  id: 'admin',
  tabs: [],
  screens: [
    { name: 'admin/index', options: { title: 'Administration' } },
    { name: 'admin/stories', options: { title: 'User stories' } },
    { name: 'admin/story/[id]', options: { title: 'User story' } },
    { name: 'admin/news', options: { title: 'Nouveautés' } },
    { name: 'admin/users', options: { title: 'Utilisateurs' } },
    { name: 'admin/diffusion', options: { title: 'Diffusion par plateforme' } },
    { name: 'admin/notifications', options: { title: 'Niveaux des notifications' } },
    { name: 'admin/legal', options: { title: 'Textes légaux' } },
    { name: 'admin/rgpd', options: { title: 'RGPD' } },
  ],
})
