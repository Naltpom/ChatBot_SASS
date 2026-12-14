import { defineApp, type PageLoader } from '../define.ts'

const chain: PageLoader = () => import('../../pages/admin/Chain')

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
      path: '/admin', page: () => import('../../pages/admin/Admin'), title: 'Administration', backLabel: 'Retour à l’administration',
      children: [
        { index: true, page: async () => ({ default: (await import('../../pages/admin/Admin')).AdminHome }) },
        { path: 'diffusion', page: () => import('../../pages/admin/Diffusion') },
        { path: 'notifications', page: () => import('../../pages/admin/Notifications'), title: 'Niveaux des notifications' },
        { path: 'legal/:kind?', page: () => import('../../pages/admin/Legal'), title: 'Textes légaux', backLabel: 'Retour aux textes légaux' },
        { path: 'nouveautes/:id?', page: () => import('../../pages/admin/News'), title: 'Nouveautés', backLabel: 'Retour aux nouveautés' },
        { path: 'utilisateurs', page: () => import('../../pages/admin/Users'), title: 'Utilisateurs', tabTitle: 'Utilisateurs', backLabel: 'Retour aux utilisateurs' },
        { path: 'utilisateurs/attente', page: () => import('../../pages/admin/Beta'), tabTitle: 'Liste d’attente' },
        { path: 'utilisateurs/:id', page: () => import('../../pages/admin/UserProfile') },
        { path: 'quotas', page: () => import('../../pages/admin/Quotas'), tabTitle: 'Quotas des comptes' },
        { path: 'beta', redirect: '/admin/utilisateurs/attente' },
        { path: 'user-stories/:id?', page: () => import('../../pages/admin/Stories'), title: 'User stories', backLabel: 'Retour aux user stories' },
        { path: 'rgpd', page: () => import('../../pages/admin/Rgpd') },
        { path: 'fonctionnalites', page: () => import('../../pages/admin/Features'), title: 'Fonctionnalités', tabTitle: 'Fonctionnalités par plateforme' },
        { path: 'vision', page: () => import('../../pages/admin/Vision'), title: 'Notre vision', tabTitle: 'Notre vision' },
        { path: 'automates', page: () => import('../../pages/chain/TemplatesCatalogPage'), tabTitle: 'Catalogue des automates' },
        { path: 'chain', page: chain, tabTitle: 'Chain Maker : briques et plans' },
        { path: 'chain/plans', page: chain, props: { tab: 'plans' }, tabTitle: 'Plans de Chain Maker' },
        { path: '*', redirect: '/admin' },
      ],
    },
  ],
})
