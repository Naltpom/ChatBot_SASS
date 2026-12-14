// Clip Maker : textes des rubriques et des réglages passés à t() par variable, gardés hors des composants pour que
// clip-i18n.test.ts vérifie leur traduction.
import type { ClipTab } from '../../../core/apps/clip/jobs/clip-access.ts'

export const TAB_TITLE: Record<ClipTab, string> = { nouveau: 'Clip Maker', projets: 'Projets', reglages: 'Réglages de Clip Maker' }
export const TAB_LEAD: Record<ClipTab, string> = {
  nouveau: 'Une vidéo longue devient des clips verticaux sous-titrés : l’IA choisit les meilleurs moments.',
  projets: 'Vos vidéos en cours de découpage et leurs clips.',
  reglages: 'Intelligence artificielle, découpage, sources et accès, pour tout Clip Maker.',
}

export type ModelKey = 'model' | 'model_suggest' | 'model_montage' | 'model_review'
export const MODEL_TASKS: readonly { key: ModelKey; label: string; hint: string }[] = [
  { key: 'model', label: 'Sélection des meilleurs moments', hint: 'Lit toute la transcription : la qualité compte, Opus par défaut.' },
  { key: 'model_suggest', label: 'Idées de consignes et textes par plateforme', hint: 'Petites tâches (titre, description, légendes) : Haiku suffit et coûte environ 40 fois moins.' },
  { key: 'model_montage', label: 'Montage par calques', hint: 'Regarde 5 images de chaque moment et place les calques (tête, jeu, objet suivi) : Sonnet par défaut.' },
  { key: 'model_review', label: 'Réglages choisis par l’IA, relecture et miniature', hint: 'Regarde des images de la vidéo et des clips rendus : Sonnet par défaut.' },
]

export const CLIP_COUNTS: [number, string][] = [[0, 'Auto'], [3, '3'], [5, '5'], [8, '8'], [12, '12']]
