import { APPS } from '../../core/socle/apps.ts'
import { defineApp, type Where } from '../define.ts'

const CLIP_ROOT = APPS.clip.siteHome
const PROJECTS = `${CLIP_ROOT}?onglet=projets`

/** Adresse /admin/proto-cut[/<id>] (notifications, favoris) : la même page de Clip Maker, requête et ancre gardées. */
export function clipMakerPath(path: string, search = '', hash = ''): string {
  return `${path.replace(/^\/admin\/proto-cut(?=\/|$)/, CLIP_ROOT)}${search}${hash}`
}
const toClipMaker = ({ pathname, search, hash }: Where) => clipMakerPath(pathname, search, hash)

export default defineApp({
  id: 'clip',
  gated: true,
  frame: () => import('../../clip/ClipFrame'),
  backLabels: { [PROJECTS]: 'Retour aux projets' },
  routes: [
    // Clip Maker est une app : sa racine n'a pas de retour, un projet revient à la liste des projets.
    { path: CLIP_ROOT, page: () => import('../../clip/ClipMaker'), title: 'Clip Maker', tabTitle: 'Clip Maker' },
    { path: `${CLIP_ROOT}/:id`, page: () => import('../../clip/ClipMakerJob'), back: PROJECTS },
    { path: '/admin/proto-cut', redirect: toClipMaker, open: true },
    { path: '/admin/proto-cut/:id', redirect: toClipMaker, open: true },
  ],
})
