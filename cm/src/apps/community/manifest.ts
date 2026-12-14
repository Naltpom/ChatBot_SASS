import { defineApp } from '../define.ts'

export default defineApp({
  id: 'community',
  gated: true,
  routes: [
    { path: '/commentaires', page: () => import('./inbox/CommentsPage'), title: 'Commentaires', tabTitle: 'Commentaires', backLabel: 'Retour aux commentaires' },
    { path: '/commentaires/etiquettes', page: () => import('./flags/EtiquettesPage'), title: 'Étiquettes', tabTitle: 'Étiquettes', back: '/commentaires' },
  ],
  parts: { videoComments: () => import('./inbox/VideoComments') },
})
