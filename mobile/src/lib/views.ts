// Nom des chiffres selon la plateforme (registre) : vues ou écoutes, vidéos ou épisodes (testé avec Node).
import { isPlatform, platformDef, type StatMetric } from './platforms.ts'

const VIEWS_TITLE: Record<string, string> = { vues: 'Vues', 'écoutes': 'Écoutes' }
const VIEWS_COUNT: Record<string, string> = { vues: '{n} vues', 'écoutes': '{n} écoutes' }
/** Clés i18n rendues par viewsWord, viewsTitle, viewsCount et postsKey (passées à t() par variable). */
export const VIEWS_KEYS = [...Object.keys(VIEWS_TITLE), ...Object.values(VIEWS_TITLE), ...Object.values(VIEWS_COUNT),
  '{n} épisodes', '{n} épisode', '{n} vidéos', '{n} vidéo']

/** Nom court du chiffre des vues (« écoutes » pour un podcast), clé i18n. */
export const viewsWord = (p: string): string => (isPlatform(p) && platformDef(p).metricShort?.views) || 'vues'
/** Titre de ce chiffre (tuile, colonne), clé i18n. */
export const viewsTitle = (p: string) => VIEWS_TITLE[viewsWord(p)] ?? 'Vues'
/** « {n} vues » ou « {n} écoutes », clé i18n. */
export const viewsCount = (p: string) => VIEWS_COUNT[viewsWord(p)] ?? '{n} vues'
/** Publications comptées en épisodes (plateforme qui accepte un son : podcast) plutôt qu'en vidéos ; clé i18n. */
export const postsKey = (p: string, n: number) => (isPlatform(p) && platformDef(p).kinds.includes('audio')
  ? (n > 1 ? '{n} épisodes' : '{n} épisode') : (n > 1 ? '{n} vidéos' : '{n} vidéo'))
/** La plateforme fournit-elle ce chiffre ? Plateforme inconnue : oui (rien n'est caché faute de registre). */
export const providesMetric = (p: string, m: StatMetric) => !isPlatform(p) || platformDef(p).metrics.includes(m)
