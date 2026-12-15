// FICHIER COPIÉ depuis shared/cm-core/apps/clip/editor/clip-frame-plan.cases.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Cas de référence des plans de cadrage rendus, pour les tests seulement (shared, page de l'aperçu de l'app).
import type { Clip, Composition, FramePlan } from '../jobs/clip.ts'
import { frameSettings } from './clip-frame-plan.ts'

const clipBase = (id: string, patch: Partial<Clip>): Clip => ({
  id, start: 10, end: 40, title: 'Moment', hook: 'Regardez bien', reason: '', score: 80, caption: '', hashtags: [],
  status: 'done', style: 'karaoke', ...patch,
})

const tracked: Composition = {
  template: 'facecam_haut', background: { type: 'blur', color: '#000000' },
  layers: [
    { id: 'l1', name: 'Jeu', src: { x: 0.2363, y: 0, w: 0.5273, h: 1 }, dst: { x: 0, y: 0.4, w: 1, h: 0.6 }, shape: 'rect',
      border: false, border_color: '#ffffff', track: null, start: null, end: null, enter: 'cut', exit: 'cut' },
    { id: 'l2', name: 'Tête', src: { x: 0.7, y: 0.05, w: 0.25, h: 0.316 }, dst: { x: 0, y: 0, w: 1, h: 0.4 }, shape: 'round',
      border: true, border_color: '#ffcc00', start: null, end: null, enter: 'cut', exit: 'cut', zoom: 1.4, follow_size: true,
      track: { t: 12, points: [[10, 0.82, 0.2, 0.1, 0.18], [14, 0.78, 0.22, 0.14, 0.24], [18, 0.8, 0.25, 0.08, 0.15]] } },
  ],
}

const derushed: Partial<Clip> = {
  start: 10, end: 30, derush: { rhythm: 'normal' },
  cuts: [
    { start: 12.5, end: 13, kind: 'silence', reason: '', active: true },
    { start: 15, end: 15.4, kind: 'filler', reason: '', active: false },
    { start: 20.01, end: 21.23, kind: 'false_start', reason: '', active: true },
    { start: 29.5, end: 31, kind: 'silence', reason: '', active: true },
  ],
}

export interface FramePlanCase { name: string; clip: Clip; plan: FramePlan; at: number[]; vw: number; vh: number }

/** Clip rendu avec son plan (réglages du plan = ceux du clip), source 16:9 de 1920×1080. */
function planCase(name: string, clip: Clip, plan: Omit<FramePlan, 'settings' | 'source'>, at: number[]): FramePlanCase {
  const full: FramePlan = { source: { w: 1920, h: 1080 }, ...plan, settings: frameSettings(clip) }
  return { name, clip: { ...clip, frame_plan: full }, plan: full, at, vw: 1920, vh: 1080 }
}

/** Plans rendus et instants de la source où comparer l'image : avant, pile et après chaque changement de plan. */
export const FRAME_PLAN_CASES: FramePlanCase[] = [
  planCase('Visage en 3 plans', clipBase('p1', { layout: 'auto' }), { kind: 'crop', shots: [[0, 0.3], [4.5, 0.62], [12, 0.45]] },
    [9, 10, 14.49, 14.5, 14.51, 21.99, 22, 22.01, 39.99]),
  planCase('Fixe d’un seul plan', clipBase('p2', { layout: 'fixed', crop_x: 0.3 }), { kind: 'crop', shots: [[0, 0.3]] }, [10, 25]),
  planCase('Flou : vidéo entière', clipBase('p3', { layout: 'blur' }), { kind: 'whole' }, [10, 20]),
  planCase('Calques avec suivi de taille', clipBase('p4', { layout: 'compose', composition: tracked }), { kind: 'compose' },
    [10, 12, 15, 18]),
  planCase('Calques rendus à taille fixe', clipBase('p5', { layout: 'compose', composition: tracked }),
    { kind: 'compose', fixed_size: true }, [10, 12, 15, 18]),
  planCase('Qui parle dérushé', clipBase('p6', { layout: 'speaker', ...derushed }),
    { kind: 'crop', shots: [[0, 0.4], [6, 0.6]], kept: [[10, 12.52], [13, 20.04], [21.2, 29.52]] }, [10, 15.99, 16, 16.01, 29.5]),
]
