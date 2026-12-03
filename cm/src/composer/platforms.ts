// Registre des panneaux du Composer (Nouvelle publication, parcours qui planifient) : une entrée par plateforme du
// registre commun (core/platforms.ts) avec son panneau d'options, ses conditions à accepter et son panneau dans les
// parcours. Les règles (réglages de départ, options de l'API, réglages communs repris, problèmes, récapitulatif,
// limites d'image et de carrousel) sont communes au site et à l'app : core/composer.ts (composerRules) et
// core/compose-kinds.ts. Le reste du site est dans src/platforms.ts ; celui-ci n'est chargé qu'avec les pages qui
// publient (ses panneaux pèsent).
// Ajouter une plateforme : ses règles dans shared/cm-core/composer.ts, son module (composer/<id>.tsx, sur le modèle
// des autres) et une entrée ici.
import type { Platform } from '../core/platforms.ts'
import type { Opts as CoreOpts } from '../core/composer.ts'
import type { ComposerUi } from './parts'
import { facebookUi } from './facebook'
import { instagramUi, type TrialVersion } from './instagram'
import { threadsUi } from './threads'
import { tiktokUi } from './tiktok'
import { youtubeUi } from './youtube'

/** Réglages de l'écran d'un compte, toutes plateformes (versions d'essai Instagram : fichiers du navigateur). */
export type Opts = CoreOpts<TrialVersion>

const REGISTRY: { [P in Platform]: ComposerUi<any> } = {   // eslint-disable-line @typescript-eslint/no-explicit-any
  tiktok: tiktokUi,
  youtube: youtubeUi,
  instagram: instagramUi,
  threads: threadsUi,
  facebook: facebookUi,
}
/** Panneaux du Composer (les réglages sont typés par plateforme dans chaque module ; ici, Opts). */
export const COMPOSER_UI = REGISTRY as Record<Platform, ComposerUi<Opts>>
