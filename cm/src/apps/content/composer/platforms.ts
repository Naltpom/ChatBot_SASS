// Registre du Composer (Nouvelle publication, parcours qui planifient) : une entrée par plateforme du registre commun
// (core/socle/platforms.ts) avec ses réglages (défauts, lecture et écriture des options de l'API, réglages communs repris),
// ses problèmes bloquants, son récapitulatif, ses limites d'image et de carrousel, son panneau d'options, ses
// conditions à accepter et sa place dans les parcours. Le reste du site est dans src/platforms.ts ; celui-ci n'est
// chargé qu'avec les pages qui publient (ses panneaux pèsent).
// Ajouter une plateforme : son module (composer/<id>.tsx, sur le modèle des autres) et une entrée ici.
import type { Config } from '../../../lib/api'
import type { MediaLimits } from './compose-kinds'
import { PLATFORM_IDS, type Platform } from '../../../core/socle/platforms.ts'
import type { ComposerDef } from './parts'
import { facebookComposer, type FacebookOpts } from './facebook'
import { instagramComposer, type InstaOpts } from './instagram'
import { linkedinComposer, type LinkedInOpts } from './linkedin'
import { podcastComposer, type PodcastOpts } from './podcast'
import { threadsComposer, type ThreadsOpts } from './threads'
import { tiktokComposer, type TikTokOpts } from './tiktok'
import { youtubeComposer, type YouTubeOpts } from './youtube'

/** Réglages de l'écran d'un compte, toutes plateformes. */
export type Opts = TikTokOpts | YouTubeOpts | InstaOpts | ThreadsOpts | FacebookOpts | PodcastOpts | LinkedInOpts

type OptsOf = { tiktok: TikTokOpts; youtube: YouTubeOpts; instagram: InstaOpts; threads: ThreadsOpts; facebook: FacebookOpts; podcast: PodcastOpts
  linkedin: LinkedInOpts }

const REGISTRY: { [P in Platform]: ComposerDef<OptsOf[P]> } = {
  tiktok: tiktokComposer,
  youtube: youtubeComposer,
  instagram: instagramComposer,
  threads: threadsComposer,
  facebook: facebookComposer,
  podcast: podcastComposer,
  linkedin: linkedinComposer,
}
/** Entrées du Composer (les réglages sont typés par plateforme dans chaque module ; ici, Opts). */
export const COMPOSER = REGISTRY as Record<Platform, ComposerDef<Opts>>

/** Limites des natures image et carrousel : la plus large des plateformes qui les imposent. */
export function mediaLimits(config: Config | null): MediaLimits {
  const most = (f: keyof MediaLimits) => Math.max(0, ...PLATFORM_IDS.map(p => COMPOSER[p].limits?.(config)[f] ?? 0))
  return { imageMax: most('imageMax'), carouselMax: most('carouselMax'), carouselImageMax: most('carouselImageMax') }
}
