// Props des composants de Clip Maker partagés entre écrans (types seulement).
import type { ReactNode } from 'react'
import type {
  AutoSchedule, Candidate, Clip, CostSummary, FramePlan, Job, LaunchSettings, Options, Platform9x16, Source, Style, SuggestCost,
  Word,
} from '../../../core/apps/clip/jobs/clip.ts'
import type { AutoPrefs } from '../../../core/apps/clip/jobs/clip-jobs.ts'
import type { Account } from '../../../lib/api'
import type { CreatorResult } from './parts/parts-logic'

/** Image authentifiée (vignette, poster) ; null : pas d'image. */
export type Thumb = { uri: string; headers?: Record<string, string> } | null

// Pièces communes (parts/)
export interface HeatmapProps { source: Source | null; duration: number; clips?: Clip[]; onClipPress?(id: string): void; height?: number }
export interface SourceCardProps { source: Source | null; thumb?: Thumb; fileName?: string | null; status?: ReactNode }
export interface StylePreviewProps { style: Style }
export interface CostCardProps { costs: CostSummary | null | undefined; title?: string }
/** `settings` null (pas encore lus) : clé Anthropic supposée présente. */
export interface OptionsFormProps {
  value: Options; onChange(o: Options): void; settings: LaunchSettings | null; duration: number | null
  withInstructions?: boolean; source?: Source | null; jobId?: string; onCost?(c: SuggestCost): void; disabled?: boolean
  /** Case « Programmer automatiquement » (« Clips + montage » seulement). */
  auto?: AutoScheduleState
  /** Section « Avancé » de la feuille de lancement (modèle, fichier de la vidéo), avec son résumé. */
  advanced?: { summary: string; content: ReactNode }
}
/** Case « Programmer automatiquement » : préférences du téléphone, comptes vidéo qui peuvent publier (lus quand la case
 *  est cochée), créateurs TikTok des comptes choisis. `problems` : règles de clip-jobs (texte français, à traduire) ;
 *  `creatorProblems` : comptes TikTok qui ne peuvent pas publier, déjà rédigés ; `blocked` : lancement refusé. */
export interface AutoScheduleState {
  prefs: AutoPrefs; set(p: Partial<AutoPrefs>): void; active: boolean
  accounts: Account[] | null; err: string; chosen: Account[]; creators: Readonly<Record<number, CreatorResult | undefined>>
  problems: string[]; creatorProblems: string[]; blocked: boolean
  /** Fuseau IANA du téléphone, envoyé avec la plage horaire. */
  tz: string
  payload(): AutoSchedule | null
}
export interface ClipPlayerProps {
  jobId: string; clip: Clip; autoPlay?: boolean
  /** Instant lu du MP4 (s) et lecture, environ dix fois par seconde et à chaque lecture ou pause. Lu à la création du
   *  lecteur : à donner dès son affichage. */
  onTime?(t: number, playing: boolean): void
}
/** MP4 (partager ou enregistrer dans la galerie) et HyperFrames. */
export interface ClipFileButtonsProps { jobId: string; clip: Clip; disabled?: boolean }
/** Curseur sans module natif ; `onRelease` : valeur au relâché (enregistrement). */
export interface SliderProps {
  value: number; min: number; max: number; step: number; onChange(v: number): void; onRelease?(v: number): void
  disabled?: boolean; label: string
}

/** Onglets de /clip (Nouveau, Projets, Réglages) : chacun rend son propre conteneur défilant. */
export interface TabProps { onOpenJob(id: string): void }

export interface StudioProps {
  job: Job; settings: LaunchSettings | null; onJob(j: Job): void
  /** Rendu sous le studio, dans le même défilement (fiche, sélection, coût, actions du projet). */
  footer?: ReactNode
}

// Aperçu 9:16 du studio
export type PreviewMode = 'clip' | 'source'
/** Taille de l'aperçu à l'écran et place de l'image de la vidéo dedans (points). */
export interface PreviewFrame { width: number; height: number; image: { x: number; y: number; w: number; h: number } }
export interface PreviewHandle { play(): void; pause(): void; seek(t: number): void }
/** Emplacement des sous-titres et de l'accroche, en parts de la hauteur et de la largeur. */
export interface Placement { sub_bottom: number; sub_side: number; hook_top: number }
export interface PreviewProps {
  jobId: string; clip: Clip; duration: number; ratio: number; words: Word[]; mode: PreviewMode
  placement: Placement; safe: Platform9x16[]; onTime(t: number, playing: boolean): void; onReady?(duration: number): void
  /** Images dessinées par seconde, au plus une fois par seconde. */
  onFps?(fps: number): void
  /** Couche native posée sur l'aperçu (cadres, poignées, tracés). */
  overlay?(frame: PreviewFrame): ReactNode
  /** Plan de cadrage rendu que l'image 9:16 suit ; null : image d'après les réglages ; absent : le plan du clip s'il
   *  vaut encore (`validPlan`). */
  plan?: FramePlan | null
  /** Vidéo de l'aperçu sans son, quand un autre lecteur porte le son. */
  muted?: boolean
}

// Onglets du studio
export interface StudioTabProps {
  job: Job; clip: Clip; clips: Clip[]; duration: number; ratio: number; words: Word[]; t: number
  readOnly: boolean; locked: boolean; settings: LaunchSettings | null
  update(patch: Partial<Clip>): void; setBounds(start: number, end: number): void; seek(t: number): void; select(id: string): void
  flush(): Promise<void>; onJob(j: Job): void; askAi(instructions: string): Promise<void>
  /** Geste en cours (glisser une poignée, tracer) : le studio coupe alors son défilement et le balayage entre clips. */
  setDragging(active: boolean): void
}
export type MontageTool = 'none' | 'rect' | 'lasso'
export interface MontageProps extends StudioTabProps {
  mode: PreviewMode; setMode(m: PreviewMode): void
  layer: string | null; setLayer(id: string | null): void; openAi(): void
  tool: MontageTool; setTool(t: MontageTool): void
  candidates: Candidate[]; setCandidates(c: Candidate[]): void
  note: string | null; setNote(n: string | null): void
  /** Vue « Clip créé » : la source montrée suit le MP4, rien ne s'y règle. */
  rendered: boolean
}
export interface MontageOverlayProps extends MontageProps { frame: PreviewFrame }
export interface AiSheetProps { visible: boolean; onClose(): void; onSubmit(instructions: string): Promise<void>; busy: boolean; note?: string | null }

export interface ScheduleSheetProps { visible: boolean; job: Job; clips: Clip[]; onClose(): void; onJob(j: Job): void }

export interface ProjectSheetProps { visible: boolean; job: Job; onClose(): void; onJob(j: Job): void }
