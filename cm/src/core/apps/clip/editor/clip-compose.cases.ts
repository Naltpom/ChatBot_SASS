// FICHIER COPIÉ depuis shared/cm-core/apps/clip/editor/clip-compose.cases.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Cas de référence de l'aperçu d'un clip, pour les tests seulement (site, app, page de l'aperçu).
import type { Clip } from '../jobs/clip.ts'

const clipBase = (id: string, patch: Partial<Clip>): Clip => ({
  id, start: 10, end: 40, title: 'Moment', hook: 'Regardez bien', reason: '', score: 80, caption: '', hashtags: [],
  status: 'draft', style: 'karaoke', ...patch,
})

/** Cas de référence de l'aperçu (même image attendue sur le site et dans l'app), source 16:9 de 1920×1080. */
export const FRAME_CASES: { name: string; clip: Clip; abs: number; vw: number; vh: number }[] = [
  { name: 'Visage centré', clip: clipBase('c1', { layout: 'auto' }), abs: 12, vw: 1920, vh: 1080 },
  { name: 'Fixe à crop_x 0,3', clip: clipBase('c2', { layout: 'fixed', crop_x: 0.3 }), abs: 12, vw: 1920, vh: 1080 },
  { name: 'Flou sur source horizontale', clip: clipBase('c3', { layout: 'blur' }), abs: 12, vw: 1920, vh: 1080 },
  {
    name: 'Calques facecam_haut avec suivi', abs: 15, vw: 1920, vh: 1080,
    clip: clipBase('c4', { layout: 'compose', composition: {
      template: 'facecam_haut', background: { type: 'color', color: '#000000' },
      layers: [
        { id: 'l1', name: 'Jeu', src: { x: 0.2363, y: 0, w: 0.5273, h: 1 }, dst: { x: 0, y: 0.4, w: 1, h: 0.6 }, shape: 'rect',
          border: false, border_color: '#ffffff', track: null, start: null, end: null, enter: 'cut', exit: 'cut' },
        { id: 'l2', name: 'Tête', src: { x: 0.7, y: 0.05, w: 0.25, h: 0.316 }, dst: { x: 0, y: 0, w: 1, h: 0.4 }, shape: 'rect',
          border: false, border_color: '#ffffff', start: null, end: null, enter: 'cut', exit: 'cut',
          track: { t: 12, points: [[10, 0.82, 0.2], [14, 0.78, 0.22], [18, 0.8, 0.25]] } },
      ],
    } }),
  },
  {
    name: 'Main levée avec bordure et rebond', abs: 12.1, vw: 1920, vh: 1080,
    clip: clipBase('c5', { layout: 'compose', composition: {
      template: 'custom', background: { type: 'blur', color: '#000000' },
      layers: [
        { id: 'l1', name: 'Détourage 1', src: { x: 0.4, y: 0.3, w: 0.2, h: 0.35 }, dst: { x: 0.2, y: 0.3, w: 0.6, h: 0.37 },
          shape: 'free', path: [[0.5, 0], [0.95, 0.2], [1, 0.7], [0.6, 1], [0.1, 0.85], [0, 0.3]],
          border: true, border_color: '#ffcc00', track: null, start: 2, end: 20, enter: 'pop', exit: 'fade' },
      ],
    } }),
  },
]
