// Clip Maker : textes des rubriques Nouveau, Projets et Réglages passés à t() par variable, gardés hors des composants
// pour que home-texts.test.ts vérifie leur traduction.
import { agoUnit, type AgoUnit, type HomePhrase } from '../../../../core/apps/clip/jobs/clip-home.ts'
import type { SettingsSection } from '../../../../core/apps/clip/jobs/clip-settings.ts'
import type { IconName } from '../../../../ui/icons'

/** Date relative : « à l'instant », « hier », sinon le modèle de l'unité (singulier, pluriel). */
const AGO_TEXT: Record<AgoUnit, [string, string]> = {
  minute: ['il y a {n} min', 'il y a {n} min'],
  hour: ['il y a {n} h', 'il y a {n} h'],
  day: ['hier', 'il y a {n} j'],
  week: ['il y a {n} sem.', 'il y a {n} sem.'],
  month: ['il y a {n} mois', 'il y a {n} mois'],
  year: ['il y a 1 an', 'il y a {n} ans'],
}
export const JUST_NOW = 'à l’instant'

export function agoPhrase(atMs: number, nowMs: number): HomePhrase {
  const { value, unit } = agoUnit(atMs, nowMs)
  if (unit === 'minute' && value === 0) return { text: JUST_NOW, vars: {} }
  return { text: AGO_TEXT[unit][value > 1 ? 1 : 0], vars: { n: value } }
}
export const AGO_TEXTS: readonly string[] = [JUST_NOW, ...Object.values(AGO_TEXT).flat()]

export type ModelKey = 'model' | 'model_suggest' | 'model_montage' | 'model_review'
export const MODEL_TASKS: readonly { key: ModelKey; label: string; hint: string }[] = [
  { key: 'model', label: 'Sélection des meilleurs moments', hint: 'Lit toute la transcription : la qualité compte, Opus par défaut.' },
  { key: 'model_suggest', label: 'Idées de consignes et textes par plateforme', hint: 'Petites tâches (titre, description, légendes) : Haiku suffit et coûte environ 40 fois moins.' },
  { key: 'model_montage', label: 'Montage par calques', hint: 'Regarde 5 images de chaque moment et place les calques (tête, jeu, objet suivi) : Sonnet par défaut.' },
  { key: 'model_review', label: 'Réglages choisis par l’IA, relecture et miniature', hint: 'Regarde des images de la vidéo et des clips rendus : Sonnet par défaut.' },
]

export const CLIP_COUNTS: readonly [number, string][] = [[0, 'Auto'], [3, '3'], [5, '5'], [8, '8'], [12, '12']]

export const SECTION_ICON: Record<SettingsSection, IconName> = {
  key: 'shield', costs: 'chart', defaults: 'layers', placement: 'grid', whisper: 'mic',
  youtube: 'video', relay: 'link', twitch: 'video', guests: 'users', server: 'settings',
}

export const SECTION_LEAD: Partial<Record<SettingsSection, string>> = {
  defaults: 'Valeurs proposées à chaque nouveau projet ; modifiables au lancement.',
  whisper: 'Whisper écrit ce qui se dit dans la vidéo, mot à mot et minuté.',
  guests: 'Pour chaque personne à qui l’app Clip est ouverte sans être admin de CM (Administration → Utilisateurs). Les admins n’ont aucune limite.',
}
