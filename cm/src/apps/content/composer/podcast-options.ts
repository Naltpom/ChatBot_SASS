// Réglages d'une cible podcast dans la Nouvelle publication, sans React (testés avec Node) : le panneau est dans
// podcast.tsx. Sans titre ni description propres, l'API reprend le titre et la légende de la publication.
import { EPISODE_PROBLEM_TEXT, EPISODE_TYPE_LABEL, EPISODE_TYPES, episodeProblems, type EpisodeType } from '../../../core/apps/content/composer/podcast.ts'

/** `explicit` vide : le réglage de l'émission. Numéros gardés en texte tels que saisis. */
export interface PodcastOpts { title: string; description: string; episode: string; season: string; type: EpisodeType; explicit: '' | 'yes' | 'no' }

type Tr = (key: string) => string
const number = (s: string): number | null => (s.trim() ? Number(s.trim()) : null)

export const podcastDefaults = (): PodcastOpts => ({ title: '', description: '', episode: '', season: '', type: 'full', explicit: '' })

/** Options de l'API (brouillon de l'assistant, cible programmée) → réglages ; une valeur absente ou d'un autre type
 *  garde celle de `b`. */
export function podcastFromApi(v: Record<string, unknown>, b: PodcastOpts): PodcastOpts {
  const s = (x: unknown) => (typeof x === 'string' ? x : undefined)
  const n = (x: unknown) => (typeof x === 'number' ? x : undefined)
  const type = s(v.episode_type)
  return { ...b, title: s(v.title) ?? b.title, description: s(v.description) ?? b.description,
    episode: n(v.episode_number)?.toString() ?? b.episode, season: n(v.season_number)?.toString() ?? b.season,
    type: type && EPISODE_TYPES.includes(type as EpisodeType) ? type as EpisodeType : b.type,
    explicit: typeof v.explicit === 'boolean' ? (v.explicit ? 'yes' : 'no') : b.explicit }
}

/** Réglages → options de l'API : titre, description, numéros et contenu explicite seulement s'ils sont remplis. */
export function podcastToApi(o: PodcastOpts): Record<string, unknown> {
  const episode = number(o.episode), season = number(o.season)
  return {
    ...(o.title.trim() ? { title: o.title.trim() } : {}), ...(o.description.trim() ? { description: o.description } : {}),
    ...(episode != null ? { episode_number: episode } : {}), ...(season != null ? { season_number: season } : {}),
    episode_type: o.type, ...(o.explicit ? { explicit: o.explicit === 'yes' } : {}) }
}

/** Problèmes bloquants (clés françaises), contrôlés sur l'épisode tel que l'API le créera (titre et légende de la
 *  publication en repli). */
export function podcastProblems(o: PodcastOpts, c: { title: string; caption: string }): string[] {
  return episodeProblems({
    title: o.title || c.title, description: o.description || c.caption || c.title,
    episode_number: number(o.episode), season_number: number(o.season), episode_type: o.type,
  }).map(p => EPISODE_PROBLEM_TEXT[p])
}

/** Récapitulatif, traduit par `tr`. */
export function podcastRecap(o: PodcastOpts, c: { title: string; caption: string }, tr: Tr): [string, string][] {
  return [
    [tr('Titre'), (o.title || c.title).trim() || '—'], [tr('Description'), (o.description || c.caption || c.title).trim() || '—'],
    ...(o.episode.trim() ? [[tr('N° d’épisode'), o.episode.trim()] as [string, string]] : []),
    ...(o.season.trim() ? [[tr('Saison'), o.season.trim()] as [string, string]] : []),
    [tr('Type d’épisode'), tr(EPISODE_TYPE_LABEL[o.type])],
    [tr('Contenu explicite'), o.explicit ? tr(o.explicit === 'yes' ? 'oui' : 'non') : tr('Comme l’émission')],
  ]
}
