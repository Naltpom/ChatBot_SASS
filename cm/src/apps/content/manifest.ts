import { defineApp } from '../define.ts'

/** Lien vers une émission de podcast (/podcasts/<id>) : sa fiche dans Mes réseaux ; id illisible : Mes réseaux. */
export function podcastShowPath(id: string | undefined): string {
  return id && /^\d{1,10}$/.test(id) ? `/comptes?compte=podcast:${id}` : '/comptes'
}

export default defineApp({
  id: 'content',
  gated: true,
  routes: [
    { path: '/planning', page: () => import('../../pages/Planning'), title: 'Planning', tabTitle: 'Planning', backLabel: 'Retour au planning' },
    { path: '/nouvelle', page: () => import('../../pages/Composer'), title: 'Nouvelle publication', tabTitle: 'Nouvelle publication', back: '/planning' },
    { path: '/brouillon/:id', page: async () => ({ default: (await import('../../pages/DraftLink')).OpenDraft }), title: 'Programmation' },
    { path: '/brouillon/:id/lancer', page: async () => ({ default: (await import('../../pages/DraftLink')).LaunchDraft }) },
    { path: '/stats', page: () => import('../../pages/Stats'), title: 'Stats', tabTitle: 'Statistiques' },
    { path: '/videos', page: () => import('../../pages/Videos'), title: 'Stats', tabTitle: 'Vidéos' },
    { path: '/videos/:id', page: () => import('../../pages/VideoSheet') },
    { path: '/brouillons', page: () => import('../../pages/Drafts'), title: 'Brouillons', tabTitle: 'Brouillons' },
    { path: '/bibliotheque', page: () => import('../../pages/Library'), title: 'Bibliothèque', tabTitle: 'Bibliothèque', open: true },
    { path: '/a-valider', redirect: '/brouillons', title: 'Brouillons', tabTitle: 'Brouillons', open: true },
    { path: '/podcasts', redirect: '/comptes', open: true },
    { path: '/podcasts/:id', redirect: (_, p) => podcastShowPath(p.id), open: true },
    { path: '/stats/podcasts', redirect: '/stats', open: true },
  ],
})
