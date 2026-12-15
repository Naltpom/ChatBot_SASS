import { defineApp, type PageLoader } from '../define.ts'

const chain: PageLoader = () => import('./chain/Chain')

export default defineApp({
  id: 'admin',
  superadminOnly: true,
  // Éditeur d'un élément (/admin/user-stories/12) : retour à sa liste ; rubrique : retour au tableau de bord.
  backOf: path => {
    if (!path.startsWith('/admin/')) return null
    const parts = path.replace(/\/+$/, '').split('/')
    return parts.length > 3 ? parts.slice(0, 3).join('/') : '/admin'
  },
  routes: [
    {
      path: '/admin', page: () => import('./home/AdminPage'), title: 'Administration', backLabel: 'Retour à l’administration',
      children: [
        { index: true, page: async () => ({ default: (await import('./home/AdminPage')).AdminHome }) },
        { path: 'diffusion', page: () => import('./news/Diffusion') },
        { path: 'notifications', page: () => import('./news/Notifications'), title: 'Niveaux des notifications' },
        { path: 'legal/:kind?', page: () => import('./legal/Legal'), title: 'Textes légaux', backLabel: 'Retour aux textes légaux' },
        { path: 'nouveautes/:id?', page: () => import('./news/News'), title: 'Nouveautés', backLabel: 'Retour aux nouveautés' },
        { path: 'utilisateurs', page: () => import('./users/Users'), title: 'Utilisateurs', tabTitle: 'Utilisateurs', backLabel: 'Retour aux utilisateurs' },
        { path: 'utilisateurs/attente', page: () => import('./users/Beta'), tabTitle: 'Liste d’attente' },
        { path: 'utilisateurs/:id', page: () => import('./users/UserProfile') },
        { path: 'quotas', page: () => import('./users/Quotas'), tabTitle: 'Quotas des comptes' },
        { path: 'beta', redirect: '/admin/utilisateurs/attente' },
        { path: 'user-stories/:id?', page: () => import('./stories/Stories'), title: 'User stories', backLabel: 'Retour aux user stories' },
        { path: 'rgpd', page: () => import('./users/Rgpd') },
        { path: 'fonctionnalites', page: () => import('./site/Features'), title: 'Fonctionnalités', tabTitle: 'Fonctionnalités par plateforme' },
        { path: 'vision', page: () => import('./site/Vision'), title: 'Notre vision', tabTitle: 'Notre vision' },
        { path: 'automates', page: () => import('./chain/TemplatesCatalogPage'), tabTitle: 'Catalogue des automates' },
        { path: 'chain', page: chain, tabTitle: 'Chain Maker : briques et plans' },
        { path: 'chain/plans', page: chain, props: { tab: 'plans' }, tabTitle: 'Plans de Chain Maker' },
        { path: '*', redirect: '/admin' },
      ],
    },
  ],
})
