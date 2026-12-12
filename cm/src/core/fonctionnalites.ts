// FICHIER COPIÉ depuis shared/cm-core/fonctionnalites.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Ce que cm sait publier, plateforme par plateforme : SOURCE UNIQUE de la page publique /fonctionnalites et de la page
// d'administration /admin/fonctionnalites (user story 51), pour qu'elles ne se contredisent jamais. Commun au site (cm/)
// et à l'app (mobile/) : `node shared/sync.mjs` recopie ce fichier dans cm/src/core/ et mobile/src/core/.
//
// Relevé du 04/12/2026 : docs/PLATEFORMES.md (droits, durées, limites ; code couleur expliqué en tête) et
// docs/CONCURRENTS_FONCTIONS.md (comparatif). À tenir à jour avec eux, à chaque changement de droits ou de fonction.
//
// Chaque case porte :
//   - `interne` : le code couleur de docs/PLATEFORMES.md (une ou plusieurs parties : « 🟢 lecture · 🟠 réponse ») ;
//   - `aujourdhui` : ce qu'un CLIENT de cm peut faire maintenant (la page publique ne ment jamais) ;
//   - `finalisation` : ce qu'il pourra faire quand les validations en cours (Meta, TikTok, Google) seront passées et
//     les développements en cours finis (`attente` dit ce qui manque encore ; jamais de date promise).
// Les textes sont en français (clés de traduction du site : cm/src/i18n/en/fonctionnalites.ts, contrôlées par
// cm/src/fonctionnalites-i18n.test.ts). Règles de cohérence : fonctionnalites.test.ts.
import type { Platform } from './platforms.ts'

/** Accès de l'app Meta « Chapote Publisher ». « standard » : seuls les comptes qui ont un rôle sur l'app (les nôtres)
 *  publient ; un client ne peut connecter ni Instagram, ni Threads, ni Facebook. Passer à « avance » seulement quand
 *  la vérification d'entreprise ET l'App Review sont passées (le test refuse sinon toute case Meta disponible). */
export const ACCES_META: 'standard' | 'avance' = 'standard'
/** Audit « Direct Post » de TikTok : tant qu'il est en revue, les vidéos d'un client arrivent en brouillon ou en privé. */
export const AUDIT_TIKTOK: 'en_revue' | 'accepte' = 'en_revue'
/** Date du relevé (pages publiques des concurrents et consoles des plateformes). */
export const RELEVE = '2026-12-04'
/** Plateformes qui dépendent de l'app Meta. */
export const META: readonly Platform[] = ['instagram', 'threads', 'facebook']

/** Code couleur interne (docs/PLATEFORMES.md). */
export type Etat =
  | 'obtenu_fait'          // 🟢 droits obtenus, cm le fait
  | 'obtenu_a_faire'       // ⚪ droits obtenus, cm ne le fait pas encore
  | 'attente_fait'         // 🟠 droits demandés, en attente ; cm le fait déjà (prêt dès l'accord)
  | 'attente_a_faire'      // 🟡 droits demandés, en attente ; cm ne le fait pas encore
  | 'non_demande_fait'     // 🟣 droits pas demandés, cm le fait déjà
  | 'non_demande_a_faire'  // 🔵 droits pas demandés, cm ne le fait pas encore
  | 'impossible'           // ❌ impossible par l'API officielle
  | 'inexistant'           // –  n'existe pas sur la plateforme
export const ETATS: readonly Etat[] = ['obtenu_fait', 'obtenu_a_faire', 'attente_fait', 'attente_a_faire',
  'non_demande_fait', 'non_demande_a_faire', 'impossible', 'inexistant']
export const ETAT_INFO: Record<Etat, { emoji: string; droits: string; cm: string }> = {
  obtenu_fait: { emoji: '🟢', droits: 'Droits obtenus', cm: 'cm le fait' },
  obtenu_a_faire: { emoji: '⚪', droits: 'Droits obtenus', cm: 'cm ne le fait pas encore' },
  attente_fait: { emoji: '🟠', droits: 'Droits demandés, en attente', cm: 'cm le fait déjà (prêt dès l’accord)' },
  attente_a_faire: { emoji: '🟡', droits: 'Droits demandés, en attente', cm: 'cm ne le fait pas encore' },
  non_demande_fait: { emoji: '🟣', droits: 'Droits pas demandés', cm: 'cm le fait déjà' },
  non_demande_a_faire: { emoji: '🔵', droits: 'Droits pas demandés', cm: 'cm ne le fait pas encore' },
  impossible: { emoji: '❌', droits: 'Impossible par l’API officielle', cm: '' },
  inexistant: { emoji: '–', droits: 'N’existe pas sur la plateforme', cm: '' },
}
/** États où cm sait déjà le faire (droits obtenus ou non). */
export const FAIT: readonly Etat[] = ['obtenu_fait', 'attente_fait', 'non_demande_fait']

/** Ce qu'un client voit, dans une vue. Du plus favorable au moins favorable : oui, limite, bientot, non ;
 *  impossible et inexistant ne bougent pas d'une vue à l'autre. */
export type Acces = 'oui' | 'limite' | 'bientot' | 'non' | 'impossible' | 'inexistant'
export const ACCES: readonly Acces[] = ['oui', 'limite', 'bientot', 'non', 'impossible', 'inexistant']
/** Rang d'un accès (plus haut = plus favorable). */
export const RANG: Record<Acces, number> = { oui: 3, limite: 2, bientot: 1, non: 0, impossible: 0, inexistant: 0 }
/** Ce qui manque encore : une validation de plateforme, ou un développement de cm. */
export type Attente = 'meta' | 'tiktok' | 'google' | 'dev'
export const ATTENTES: readonly Attente[] = ['meta', 'tiktok', 'google', 'dev']
export interface VueClient { acces: Acces; attente?: Attente[]; note?: string }
export type Vue = 'aujourdhui' | 'finalisation'
export const VUES: readonly Vue[] = ['aujourdhui', 'finalisation']
/** Vues de la page publique : `beta` est ce que fait une personne inscrite à la bêta (`vueBeta`). */
export type VuePublique = Vue | 'beta'

/** Une partie du code couleur d'une case (« 🟢 lecture »). */
export interface Partie { etat: Etat; texte?: string }
export interface Case {
  interne: Partie[]
  /** Durées, tailles, limites : affichées sur les deux pages. */
  note?: string
  /** Détail technique (permissions, chiffres à revérifier) : page d'administration seulement. */
  technique?: string
  ticket?: number
  aujourdhui: VueClient
  finalisation: VueClient
  /** Vue d'une personne de la bêta quand la règle de `vueBeta` ne suffit pas à la dire. */
  beta?: VueClient
}

/** Fonctions, dans l'ordre des lignes. `aide` : précision sous le nom ; `publique: false` : page d'administration seulement. */
const LIGNES = [
  { id: 'video_verticale', label: 'Vidéo verticale', aide: 'Reel, Short, TikTok', publique: true },
  { id: 'video_horizontale', label: 'Vidéo horizontale', publique: true },
  { id: 'image', label: 'Image seule', publique: true },
  { id: 'carrousel', label: 'Carrousel', aide: 'Plusieurs images ou vidéos', publique: true },
  { id: 'texte', label: 'Texte seul', publique: true },
  { id: 'texte_long', label: 'Texte long', publique: true },
  { id: 'story', label: 'Story', publique: true },
  { id: 'sticker_story', label: 'Sticker de story (lien, sondage, lieu)', publique: true },
  { id: 'sondage', label: 'Sondage', publique: true },
  { id: 'fil', label: 'Fil de posts', publique: true },
  { id: 'lien', label: 'Lien cliquable', publique: true },
  { id: 'legende', label: 'Légende', publique: true },
  { id: 'couverture', label: 'Couverture', publique: true },
  { id: 'collaborateurs', label: 'Collaborateurs', publique: true },
  { id: 'musique', label: 'Musique de la plateforme', publique: true },
  { id: 'premier_commentaire', label: 'Premier commentaire programmé', aide: 'Publié avec la publication', publique: true },
  { id: 'commentaires', label: 'Commentaires', aide: 'Lus et traités dans une seule boîte', publique: true },
  { id: 'reponse_privee', label: 'Réponse privée à un commentaire', publique: true },
  { id: 'messages', label: 'Messages privés', publique: true },
  { id: 'mot_cle', label: 'Réponse automatique par mot-clé', aide: 'Un mot dans un commentaire ou un message privé déclenche la réponse', publique: true },
  { id: 'statistiques', label: 'Statistiques', publique: true },
  { id: 'veille', label: 'Veille (comptes similaires)', publique: false },
] as const
export type Fonction = typeof LIGNES[number]['id']
export interface InfoFonction { id: Fonction; label: string; aide?: string; publique: boolean }
export const FONCTIONS: readonly InfoFonction[] = LIGNES

/** Réseaux du tableau, dans l'ordre du registre (platforms.ts). */
export const PLATEFORMES = ['tiktok', 'youtube', 'instagram', 'threads', 'facebook'] as const satisfies readonly Platform[]
/** Réseau du tableau public. */
export type Reseau = (typeof PLATEFORMES)[number]

/** Ce que la plateforme permet et où elle en est, en une ligne (cartes du haut de la page publique). */
export interface InfoPlateforme {
  /** `etiquette` : libellé de la pastille de la carte, quand il dit mieux que l'état seul (« Brouillon ou privé »). */
  aujourdhui: VueClient & { resume: string; etiquette?: string }
  finalisation: VueClient & { resume: string; etiquette?: string }
  beta?: VueClient & { resume: string; etiquette?: string }
  /** Taille de vidéo la plus grande acceptée (affichée sur les deux pages). */
  taille: string
  /** Plafond d'envois de la plateforme (administration). */
  envois: string
  /** Ce qui bloque aujourd'hui (administration). */
  blocage: string
}

// --- Aides d'écriture (les états restent écrits case par case, en clair) ----------------------------------------
const p = (etat: Etat, texte?: string): Partie => (texte ? { etat, texte } : { etat })
const v = (acces: Acces, attente?: Attente[], note?: string): VueClient =>
  ({ acces, ...(attente ? { attente } : {}), ...(note ? { note } : {}) })
const IMPOSSIBLE = { interne: [p('impossible')], aujourdhui: v('impossible'), finalisation: v('impossible') } satisfies Case
const INEXISTANT = { interne: [p('inexistant')], aujourdhui: v('inexistant'), finalisation: v('inexistant') } satisfies Case
// Meta : rien pour un client tant que l'accès n'est pas « avancé » ; prêt dès la validation.
const META_FAIT = { aujourdhui: v('bientot', ['meta']), finalisation: v('oui', ['meta']) }
// Meta + développement en cours (ticket) : ouvert quand les deux sont finis.
const META_DEV = { aujourdhui: v('bientot', ['meta', 'dev']), finalisation: v('oui', ['meta', 'dev']) }
// Pas encore prévu (droits non demandés, ou droits obtenus sans développement en cours).
const PAS_PREVU = { aujourdhui: v('non'), finalisation: v('non') }
// TikTok : cm le fait, mais l'audit Direct Post n'est pas passé : brouillon ou privé.
// Sans pronom : la note sert aux pages qui tutoient comme à celles qui vouvoient.
const TIKTOK_BETA_NOTE = 'Publication à valider dans l’app TikTok'
const TIKTOK_AUDIT = {
  aujourdhui: v('limite', ['tiktok'], 'En brouillon ou en privé jusqu’à l’audit TikTok'),
  finalisation: v('oui', ['tiktok']),
  beta: v('oui', undefined, TIKTOK_BETA_NOTE),
}
const OUI = { aujourdhui: v('oui'), finalisation: v('oui') }

export const CASES: Record<Fonction, Record<Reseau, Case>> = {
  video_verticale: {
    tiktok: { interne: [p('attente_fait')], note: '3 s → plafond du compte (souvent 3 min, 10 min au plus)',
      technique: 'Public bloqué par l’audit Direct Post', ...TIKTOK_AUDIT },
    youtube: { interne: [p('obtenu_fait')], note: 'Short jusqu’à 3 min', ...OUI },
    instagram: { interne: [p('obtenu_fait')], note: 'Reel de 3 s à 15 min (au-delà de 90 s, absent de l’onglet Reels)', ...META_FAIT },
    threads: { interne: [p('obtenu_fait')], note: 'Jusqu’à 5 min', ...META_FAIT },
    facebook: { interne: [p('obtenu_fait')], note: 'Reel de 3 à 90 s', ...META_FAIT },
  },
  video_horizontale: {
    tiktok: { interne: [p('attente_fait')], note: 'Mêmes durées', ...TIKTOK_AUDIT },
    youtube: { interne: [p('obtenu_fait')], note: 'Jusqu’à 15 min (12 h si la chaîne est vérifiée)', ...OUI },
    instagram: { interne: [p('obtenu_fait')], note: 'Publiée en Reel, avec des bandes noires', ...META_FAIT },
    threads: { interne: [p('obtenu_fait')], note: 'Jusqu’à 5 min', ...META_FAIT },
    facebook: { interne: [p('obtenu_fait')], note: 'Vidéo classique', technique: 'Durée ≤ 4 h* (à revérifier)', ...META_FAIT },
  },
  image: {
    tiktok: { interne: [p('attente_a_faire')], note: 'JPEG ou WebP, 20 Mo (en carrousel)', ticket: 48,
      technique: 'Prévu avec le carrousel photo, après l’audit TikTok', ...PAS_PREVU },
    youtube: IMPOSSIBLE,
    instagram: { interne: [p('obtenu_fait')], note: 'JPEG, 8 Mo, format 4:5 à 1,91:1', ticket: 48, ...META_FAIT },
    threads: { interne: [p('obtenu_fait')], note: 'JPEG ou PNG, 8 Mo', ...META_FAIT },
    facebook: { interne: [p('obtenu_fait')], ...META_FAIT },
  },
  carrousel: {
    tiktok: { interne: [p('attente_a_faire')], note: 'Photos', technique: '2 à 35* photos', ticket: 48, ...PAS_PREVU },
    youtube: INEXISTANT,
    instagram: { interne: [p('obtenu_fait')], note: '2 à 10 éléments, une seule publication', ticket: 48, ...META_FAIT },
    threads: { interne: [p('obtenu_fait')], note: '2 à 20 éléments', ...META_FAIT },
    facebook: { interne: [p('obtenu_fait')], note: 'Plusieurs photos', ticket: 48, ...META_FAIT },
  },
  texte: {
    tiktok: INEXISTANT,
    youtube: { interne: [p('impossible')], note: 'Posts Communauté sans API', aujourdhui: v('impossible'), finalisation: v('impossible') },
    instagram: INEXISTANT,
    threads: { interne: [p('obtenu_fait')], note: '500 caractères', ...META_FAIT },
    facebook: { interne: [p('obtenu_fait')], ...META_FAIT },
  },
  texte_long: {
    tiktok: INEXISTANT,
    youtube: INEXISTANT,
    instagram: INEXISTANT,
    threads: { interne: [p('obtenu_fait')], note: '10 000 caractères sous un texte de 500, sans lien joint', ticket: 49, ...META_FAIT },
    facebook: { interne: [p('obtenu_fait')], ...META_FAIT },
  },
  story: {
    tiktok: IMPOSSIBLE,
    youtube: INEXISTANT,
    instagram: { interne: [p('obtenu_fait')], note: 'Photo, ou vidéo de 3 à 60 s (100 Mo)', ticket: 48, ...META_FAIT },
    threads: { interne: [p('obtenu_fait')], note: 'Partage du post en story Instagram',
      technique: 'threads_share_to_instagram', ...META_FAIT },
    facebook: { interne: [p('obtenu_fait')], note: 'Photo, ou vidéo jusqu’à 60 s', ticket: 48, ...META_FAIT },
  },
  sticker_story: {
    tiktok: INEXISTANT,
    youtube: INEXISTANT,
    instagram: IMPOSSIBLE,
    threads: INEXISTANT,
    facebook: IMPOSSIBLE,
  },
  sondage: {
    tiktok: IMPOSSIBLE,
    youtube: IMPOSSIBLE,
    instagram: IMPOSSIBLE,
    threads: { interne: [p('obtenu_fait')], note: 'Question de 500 caractères, 2 à 4 choix de 25 caractères', ticket: 49, ...META_FAIT },
    facebook: IMPOSSIBLE,
  },
  fil: {
    tiktok: INEXISTANT,
    youtube: INEXISTANT,
    instagram: INEXISTANT,
    threads: { interne: [p('obtenu_fait')], note: '1er post et 1 à 10 suites de 500 caractères', ticket: 49, ...META_FAIT },
    facebook: INEXISTANT,
  },
  lien: {
    tiktok: { interne: [p('impossible')], note: 'Dans la bio seulement', aujourdhui: v('impossible'), finalisation: v('impossible') },
    youtube: { interne: [p('obtenu_a_faire', 'vidéos longues'), p('impossible', 'Shorts')],
      note: 'Possible dans les vidéos longues, pas dans les Shorts', ...PAS_PREVU },
    instagram: { interne: [p('impossible')], note: 'Dans la bio seulement', aujourdhui: v('impossible'), finalisation: v('impossible') },
    threads: { interne: [p('obtenu_a_faire')], note: 'Aperçu du lien, 5 liens au plus', ...PAS_PREVU },
    facebook: { interne: [p('obtenu_a_faire')], note: 'Post avec lien', ...PAS_PREVU },
  },
  legende: {
    tiktok: { interne: [p('attente_fait')], note: '2 200 caractères', technique: 'Règle maison des routines : 5 hashtags au plus', ...TIKTOK_AUDIT },
    youtube: { interne: [p('obtenu_fait')], note: 'Titre de 100 caractères, description de 5 000', ...OUI },
    instagram: { interne: [p('obtenu_fait')], note: '2 200 caractères, 30 hashtags', ...META_FAIT },
    threads: { interne: [p('obtenu_fait')], note: '500 caractères, 1 sujet', ...META_FAIT },
    facebook: { interne: [p('obtenu_fait')], ...META_FAIT },
  },
  couverture: {
    tiktok: { interne: [p('attente_fait')], note: 'Une image de la vidéo, au choix', ...TIKTOK_AUDIT },
    youtube: { interne: [p('obtenu_a_faire')], note: 'Vidéos longues', ...PAS_PREVU },
    instagram: { interne: [p('obtenu_fait')], ...META_FAIT },
    threads: IMPOSSIBLE,
    facebook: { interne: [p('obtenu_a_faire')], ...PAS_PREVU },
  },
  collaborateurs: {
    tiktok: IMPOSSIBLE,
    youtube: IMPOSSIBLE,
    instagram: { interne: [p('obtenu_fait')], ...META_FAIT },
    threads: IMPOSSIBLE,
    facebook: IMPOSSIBLE,
  },
  musique: {
    tiktok: IMPOSSIBLE,
    youtube: IMPOSSIBLE,
    instagram: IMPOSSIBLE,
    threads: IMPOSSIBLE,
    facebook: IMPOSSIBLE,
  },
  // Pas encore dans le tableau de docs/PLATEFORMES.md : déduit de la ligne « Commentaires » (droits de commenter) et
  // du ticket 56 (la routine sait déjà commenter, pas l'interface).
  premier_commentaire: {
    tiktok: IMPOSSIBLE,
    youtube: { interne: [p('obtenu_fait')], technique: 'Écrire un commentaire : youtube.force-ssl', ...OUI },
    instagram: { interne: [p('obtenu_a_faire')], ticket: 56, technique: 'La routine sait commenter, pas l’interface', ...META_DEV },
    threads: { interne: [p('obtenu_a_faire')], ticket: 56, ...META_DEV },
    facebook: { interne: [p('obtenu_a_faire')], ticket: 56, ...META_DEV },
  },
  commentaires: {
    tiktok: IMPOSSIBLE,
    youtube: { interne: [p('obtenu_fait')], technique: 'Lecture et réponse : youtube.force-ssl', ...OUI },
    instagram: { interne: [p('obtenu_fait')], ...META_FAIT },
    threads: { interne: [p('obtenu_fait')], ...META_FAIT },
    facebook: { interne: [p('obtenu_fait')], ...META_FAIT },
  },
  reponse_privee: {
    tiktok: IMPOSSIBLE,
    youtube: IMPOSSIBLE,
    instagram: { interne: [p('obtenu_fait')], ...META_FAIT },
    threads: IMPOSSIBLE,
    facebook: { interne: [p('obtenu_fait')], ...META_FAIT },
  },
  messages: {
    tiktok: IMPOSSIBLE,
    youtube: IMPOSSIBLE,
    instagram: { interne: [p('obtenu_fait')], note: 'Dans les 24 h qui suivent le message de la personne', ...META_FAIT },
    threads: IMPOSSIBLE,
    facebook: { interne: [p('obtenu_fait')], ...META_FAIT },
  },
  mot_cle: {
    tiktok: IMPOSSIBLE,
    youtube: { interne: [p('obtenu_fait')], note: 'Commentaire → réponse publique',
      technique: 'Plafond par jour pour tout cm : YOUTUBE_KEYWORD_DAILY_REPLIES (50 par défaut, 50 unités de quota par réponse)', ...OUI },
    instagram: { interne: [p('obtenu_fait')], note: 'Commentaire → message privé ; message privé reçu → message privé', ...META_FAIT },
    threads: { interne: [p('obtenu_fait')], note: 'Commentaire → réponse publique', ...META_FAIT },
    facebook: { interne: [p('obtenu_fait')], note: 'Commentaire → message privé ; message privé reçu → message privé', ...META_FAIT },
  },
  statistiques: {
    tiktok: { interne: [p('attente_fait')], technique: 'En revue (relevé en échec, normal)',
      aujourdhui: v('bientot', ['tiktok'], 'Après la revue TikTok'), finalisation: v('oui', ['tiktok']) },
    youtube: { interne: [p('obtenu_fait', 'publiques'), p('non_demande_a_faire', 'Analytics')], note: 'Chiffres publics : vues, j’aime, commentaires, abonnés',
      technique: 'Analytics : yt-analytics.readonly jamais déclaré', ...OUI },
    instagram: { interne: [p('obtenu_fait')], ...META_FAIT },
    threads: { interne: [p('obtenu_fait')], ...META_FAIT },
    facebook: { interne: [p('obtenu_fait')], ...META_FAIT },
  },
  veille: {
    tiktok: { interne: [p('impossible')], technique: 'Research API réservée', aujourdhui: v('impossible'), finalisation: v('impossible') },
    youtube: { interne: [p('obtenu_a_faire')], note: 'Recherche publique, 100 requêtes par jour', ...PAS_PREVU },
    instagram: { interne: [p('non_demande_a_faire')],
      technique: 'Business Discovery : instagram_manage_insights + pages_read_engagement (voie Facebook Login)', ...PAS_PREVU },
    threads: { interne: [p('non_demande_a_faire')], technique: 'threads_keyword_search, threads_profile_discovery', ...PAS_PREVU },
    facebook: IMPOSSIBLE,
  },
}

export const INFO_PLATEFORMES: Record<Reseau, InfoPlateforme> = {
  tiktok: {
    aujourdhui: { ...v('limite', ['tiktok']), etiquette: 'Brouillon ou privé', resume: 'Vos vidéos partent, mais en brouillon (à terminer dans l’app TikTok) ou en privé tant que l’audit de TikTok n’est pas passé. Réponse annoncée par TikTok entre le 15 et le 29 décembre 2026.' },
    finalisation: { ...v('oui', ['tiktok']), resume: 'Publication publique directe, à l’heure choisie, une fois l’audit de TikTok passé.' },
    beta: { ...v('oui', undefined, TIKTOK_BETA_NOTE), resume: 'Disponible : vos vidéos arrivent dans votre app TikTok, en brouillon ou publiées en privé, et vous validez la publication.' },
    taille: '4 Go',
    envois: '≈ 15 / jour par compte ; sans audit : 5 comptes / 24 h, en privé',
    blocage: 'Audit Direct Post en revue',
  },
  youtube: {
    aujourdhui: { ...v('oui'), resume: 'Disponible : Shorts et vidéos publiés à l’heure choisie (audit de Google accepté le 1er décembre 2026).' },
    finalisation: { ...v('oui'), resume: 'Disponible : Shorts et vidéos publiés à l’heure choisie.' },
    taille: '256 Go',
    envois: '100 envois / jour pour tout le projet (cm : youtube_daily_posts)',
    blocage: 'Aucun',
  },
  instagram: {
    aujourdhui: { ...v('bientot', ['meta']), etiquette: 'Validation Meta en cours', resume: 'Bientôt : la validation de Meta est en cours. D’ici là, un client ne peut pas encore connecter son compte Instagram.' },
    finalisation: { ...v('oui', ['meta']), resume: 'Ce que cm fait déjà pour ses propres comptes, plus ce qui est en développement, ouvert à tous une fois la validation de Meta passée.' },
    beta: { ...v('oui'), resume: 'Disponible : vos publications partent à l’heure choisie. Le détail, fonction par fonction, est dans le tableau.' },
    taille: '300 Mo',
    envois: '100 / 24 h par compte',
    blocage: 'Clients : accès avancé de Meta (vérification d’entreprise refusée le 02/12, App Review non soumise)',
  },
  threads: {
    aujourdhui: { ...v('bientot', ['meta']), etiquette: 'Validation Meta en cours', resume: 'Bientôt : la validation de Meta est en cours. D’ici là, un client ne peut pas encore connecter son profil Threads.' },
    finalisation: { ...v('oui', ['meta']), resume: 'Ce que cm fait déjà pour ses propres comptes, plus ce qui est en développement, ouvert à tous une fois la validation de Meta passée.' },
    beta: { ...v('oui'), resume: 'Disponible : vos publications partent à l’heure choisie. Le détail, fonction par fonction, est dans le tableau.' },
    taille: '1 Go',
    envois: '250 / 24 h par profil',
    blocage: 'Clients : accès avancé de Meta (vérification d’entreprise refusée le 02/12, App Review non soumise)',
  },
  facebook: {
    aujourdhui: { ...v('bientot', ['meta']), etiquette: 'Validation Meta en cours', resume: 'Bientôt : la validation de Meta est en cours. D’ici là, un client ne peut pas encore connecter sa Page Facebook.' },
    finalisation: { ...v('oui', ['meta']), resume: 'Ce que cm fait déjà pour ses propres comptes, plus ce qui est en développement, ouvert à tous une fois la validation de Meta passée.' },
    beta: { ...v('oui'), resume: 'Disponible : vos publications partent à l’heure choisie. Le détail, fonction par fonction, est dans le tableau.' },
    taille: '1 Go',
    envois: '30 Reels / 24 h par Page',
    blocage: 'Clients : accès avancé de Meta (vérification d’entreprise refusée le 02/12, App Review non soumise)',
  },
}

/** Fonctions de cm qui ne dépendent pas d'une plateforme (pas de code couleur : aucun droit à demander). */
export interface Transverse { id: string; label: string; note?: string; ticket?: number; aujourdhui: VueClient; finalisation: VueClient }
export const TRANSVERSES: readonly Transverse[] = [
  { id: 'multi_comptes', label: 'Plusieurs comptes par réseau, une vidéo envoyée une fois', ...OUI },
  { id: 'planning', label: 'Planning de la semaine, avec le statut de chaque publication', ...OUI },
  { id: 'stockage', label: 'Stockage des fichiers de vos publications inclus, hébergé en France (OVHcloud)', ...OUI },
  { id: 'archivage', label: 'Archivage automatique de chaque vidéo publiée dans votre Google Drive',
    note: 'Seulement pour les comptes qui ont déjà relié un Google Drive', aujourdhui: v('limite'), finalisation: v('limite') },
  { id: 'equipe', label: 'Groupes de comptes et partage en équipe (administrateur, éditeur, lecteur)', ...OUI },
  { id: 'lien_bio', label: 'Lien en bio et liens suivis', ticket: 52,
    aujourdhui: v('bientot', ['dev']), finalisation: v('oui', ['dev']) },
  // Podcasts : un flux RSS par émission servi par cm, inscrit une fois sur chaque plateforme.
  { id: 'podcasts', label: 'Podcasts : un flux RSS pour Spotify, Apple Podcasts, Deezer, Amazon Music et YouTube Music', ticket: 57, ...OUI },
  { id: 'assistant', label: 'Assistant IA relié à vos comptes (MCP)', note: 'Développé, pas encore ouvert', ...PAS_PREVU },
]

/** Libellés publics d'une attente. */
export const ATTENTE_LABEL: Record<Attente, string> = {
  meta: 'Validation Meta en cours',
  tiktok: 'Audit TikTok en cours',
  google: 'Revue Google en cours',
  dev: 'En développement',
}
/** Libellés publics d'un accès (vue « Aujourd'hui » et vue « En cours de finalisation »). */
export const ACCES_LABEL: Record<Acces, string> = {
  oui: 'Disponible',
  limite: 'Disponible, avec une limite',
  bientot: 'Bientôt',
  non: 'Pas encore proposé',
  impossible: 'Impossible par l’API',
  inexistant: 'N’existe pas sur ce réseau',
}

/** État affiché sur la page publique (libellés de la maquette) : une validation de plateforme attendue passe avant
 *  le développement dans la vue « Aujourd'hui » ; une fonction qui demande encore du développement reste « En
 *  développement » dans la vue « En cours de finalisation ». */
export type Affichage = 'disponible' | 'en_partie' | 'validation' | 'developpement' | 'pas_prevu' | 'impossible' | 'inexistant'
export const AFFICHAGES: readonly Affichage[] = ['disponible', 'en_partie', 'validation', 'developpement', 'pas_prevu', 'impossible', 'inexistant']
export const AFFICHAGE_LABEL: Record<Affichage, string> = {
  disponible: 'Disponible',
  en_partie: 'En partie',
  validation: 'Validation en cours',
  developpement: 'En développement',
  pas_prevu: 'Pas encore prévu',
  impossible: 'Impossible chez le réseau',
  inexistant: 'N’existe pas',
}
const VALIDATIONS: readonly Attente[] = ['meta', 'tiktok', 'google']
export function affichage(x: VueClient): Affichage {
  const dev = !!x.attente?.includes('dev')
  switch (x.acces) {
    case 'oui': return dev ? 'developpement' : 'disponible'
    case 'limite': return dev ? 'developpement' : 'en_partie'
    case 'bientot': return x.attente?.some(a => VALIDATIONS.includes(a)) ? 'validation' : 'developpement'
    case 'non': return 'pas_prevu'
    default: return x.acces
  }
}
/** Validations attendues, en clair (« Validation Meta en cours »). */
export const validationsDe = (x: VueClient): string[] => (x.attente || []).filter(a => a !== 'dev').map(a => ATTENTE_LABEL[a])

// --- Dates de revue (administration) -------------------------------------------------------------------------------
export interface Revue { plateforme: 'TikTok' | 'Google' | 'Meta'; element: string; etat: string; source: string; ok: boolean }
export const REVUES: readonly Revue[] = [
  { plateforme: 'TikTok', element: 'user.info.basic, video.upload, video.publish', etat: 'Live depuis le 16/11/2026', source: 'console + mail du 16/11', ok: true },
  { plateforme: 'TikTok', element: 'Publication directe (Direct Post)', etat: 'En revue, 2ᵉ dépôt du 01/12 ; réponse annoncée par TikTok entre le 15 et le 29/12', source: 'mail du 01/12 + console', ok: false },
  { plateforme: 'TikTok', element: 'user.info.profile, user.info.stats, video.list', etat: 'En revue depuis le 01/12 (aucune date donnée ; estimation 7-12/12 d’après les revues précédentes)', source: 'historique de la console', ok: false },
  { plateforme: 'Google', element: 'Audit de conformité YouTube API Services', etat: 'Accepté le 01/12/2026 (100 envois/jour, plus de vidéos forcées en privé)', source: 'mail du 01/12', ok: true },
  { plateforme: 'Google', element: 'youtube.upload, youtube.readonly', etat: 'Validés le 26/11', source: 'console', ok: true },
  { plateforme: 'Google', element: 'youtube.force-ssl', etat: 'En revue (relance de Google le 03/12)', source: 'mails', ok: false },
  { plateforme: 'Meta', element: 'Vérification d’entreprise', etat: 'Refusée le 02/12', source: 'console', ok: false },
  { plateforme: 'Meta', element: 'App Review (23 permissions)', etat: 'Brouillon, non soumis', source: 'console', ok: false },
]

// --- Comparatif (docs/CONCURRENTS_FONCTIONS.md, relevé du 04/12/2026) ---------------------------------------------
// Seulement des faits prouvés par une page publique, avec le lien. « Inconnu » n'est jamais « non » : on ne dit que
// ce qui est prouvé chez les autres. Le statut de cm dans chaque vue vient des cases ci-dessus (`cm`), jamais d'un
// texte à part : un avantage sur Instagram, Threads ou Facebook n'apparaît qu'en vue « En cours de finalisation ».
export type RefCase = { plateforme: Reseau; fonction: Fonction } | { transverse: string }
export interface Source { nom: string; url: string }
export interface Comparaison {
  id: string
  /** avance : cm le fait, peu d'outils le prouvent ; retard : la plupart le font, pas encore cm ; socle : tous le font. */
  sens: 'avance' | 'retard' | 'socle'
  titre: string
  /** Ce qui est prouvé chez les 11 outils relevés. */
  preuve: string
  /** Avantages : nombre d'outils sur les 11 qui le prouvent (gratuit ou payant). */
  outils?: number
  cm: RefCase[]
  sources: Source[]
}
const S = {
  MC1: { nom: 'Metricool, tarifs', url: 'https://metricool.com/pricing/' },
  MC2: { nom: 'Metricool, options par réseau', url: 'https://help.metricool.com/fr/options-de-planification-et-de-publication-par-reseau-social-cwmb3' },
  MC3: { nom: 'Metricool, Threads', url: 'https://help.metricool.com/fr/programmer-et-publier-sur-threads-pj8pq' },
  MC4: { nom: 'Metricool, Flows', url: 'https://metricool.com/flows/' },
  BU1: { nom: 'Buffer, tarifs', url: 'https://buffer.com/pricing' },
  BU2: { nom: 'Buffer, Threads', url: 'https://support.buffer.com/articles/using-threads-with-buffer-HN9ZUFnVZv' },
  BU4: { nom: 'Buffer, TikTok', url: 'https://support.buffer.com/articles/using-tiktok-with-buffer-oGEroY9Of2' },
  BU5: { nom: 'Buffer, Facebook', url: 'https://support.buffer.com/articles/using-facebook-with-buffer-jY1AM9fz2G' },
  BU9: { nom: 'Buffer, Instagram', url: 'https://buffer.com/instagram-scheduling' },
  BU10: { nom: 'Buffer, réseaux pris en charge', url: 'https://support.buffer.com/article/567-supported-channels' },
  HO1: { nom: 'Hootsuite, forfaits', url: 'https://www.hootsuite.com/plans' },
  PL1: { nom: 'Planable, tarifs', url: 'https://planable.io/fr/tarifs/' },
  AG1: { nom: 'Agorapulse, publication par réseau', url: 'https://support.agorapulse.com/en/articles/10520824-publishing-by-social-network-explained' },
  AG2: { nom: 'Agorapulse, tarifs', url: 'https://www.agorapulse.com/pricing/' },
  SW1: { nom: 'Swello, tarifs', url: 'https://swello.com/fr/tarifs' },
  IC1: { nom: 'Iconosquare, tarifs', url: 'https://www.iconosquare.com/plans-and-pricing' },
  IC2: { nom: 'Iconosquare, publication', url: 'https://iconosquare.com/features/publishing' },
  PU1: { nom: 'Publer, forfaits', url: 'https://publer.com/fr/plans' },
  PU2: { nom: 'Publer, types de posts', url: 'https://publer.com/help/en/article/what-post-types-are-supported-and-their-limitations-1687rte/' },
  PU3: { nom: 'Publer, Threads vers story Instagram', url: 'https://publer.com/help/en/article/how-to-cross-share-threads-posts-to-instagram-stories-19cupme/' },
  VS1: { nom: 'Vista Social, tarifs', url: 'https://vistasocial.com/pricing/' },
  VS5: { nom: 'Vista Social, messages automatiques', url: 'https://vistasocial.com/dm-automations' },
  RP1: { nom: 'Repurpose.io, tarifs', url: 'https://repurpose.io/pricing/' },
  RP2: { nom: 'Repurpose.io, réseaux et médias', url: 'https://support.repurpose.io/en/article/supported-platforms-roles-and-media-types-j22278/' },
} satisfies Record<string, Source>

/** Les 11 outils relevés le 04/12/2026. */
export const CONCURRENTS = ['Metricool', 'Buffer', 'Later', 'Hootsuite', 'Planable', 'Agorapulse', 'Swello', 'Iconosquare',
  'Publer', 'Vista Social', 'Repurpose.io'] as const

export const COMPARATIF: readonly Comparaison[] = [
  { id: 'archivage', sens: 'avance', outils: 1, titre: 'Archivage automatique de chaque vidéo publiée dans Google Drive, pour les comptes qui en ont déjà relié un',
    preuve: 'Prouvé chez 1 seul des 11 outils relevés : Repurpose.io. Chez Metricool, Buffer, Publer et Vista Social, Google Drive est cité pour importer des fichiers.',
    cm: [{ transverse: 'archivage' }], sources: [S.RP1, S.RP2, S.MC1, S.BU1, S.PU1, S.VS1] },
  { id: 'threads_story', sens: 'avance', outils: 1, titre: 'Partage d’un post Threads en story Instagram',
    preuve: 'Prouvé chez 1 seul des 11 outils relevés : Publer.',
    cm: [{ plateforme: 'threads', fonction: 'story' }], sources: [S.PU3] },
  { id: 'sondage_threads', sens: 'avance', outils: 0, titre: 'Sondage Threads',
    preuve: 'Aucun des 11 outils relevés ne le prouve sur une page publique.',
    cm: [{ plateforme: 'threads', fonction: 'sondage' }], sources: [S.PU2, S.MC3, S.BU2] },
  { id: 'mot_cle', sens: 'avance', outils: 2, titre: 'Réponse automatique par mot-clé, en message privé ou en réponse publique',
    preuve: 'Prouvé chez 2 des 11 outils relevés, dans une offre payante : Metricool (module Flows) et Vista Social (dès 80 $/mois). Hootsuite annonce des réponses automatiques (dès 199 €/mois) sans préciser le mot-clé.',
    cm: [{ plateforme: 'youtube', fonction: 'mot_cle' }, { plateforme: 'instagram', fonction: 'mot_cle' }, { plateforme: 'threads', fonction: 'mot_cle' }, { plateforme: 'facebook', fonction: 'mot_cle' }],
    sources: [S.MC4, S.VS5, S.HO1] },

  { id: 'meta_clients', sens: 'retard', titre: 'Publier sur Instagram, Threads ou Facebook',
    preuve: 'Les 11 outils relevés publient sur au moins un de ces réseaux.',
    cm: [{ plateforme: 'instagram', fonction: 'video_verticale' }, { plateforme: 'threads', fonction: 'video_verticale' }, { plateforme: 'facebook', fonction: 'video_verticale' }],
    sources: [S.MC2, S.BU9, S.PU2] },
  { id: 'instagram_photo', sens: 'retard', titre: 'Photo, carrousel et story Instagram',
    preuve: 'Prouvé chez 8 à 10 des 11 outils relevés, selon le format.',
    cm: [{ plateforme: 'instagram', fonction: 'image' }, { plateforme: 'instagram', fonction: 'carrousel' }, { plateforme: 'instagram', fonction: 'story' }],
    sources: [S.MC2, S.BU9, S.IC2, S.PU2, S.RP2] },
  { id: 'carrousel_tiktok', sens: 'retard', titre: 'Carrousel photo TikTok',
    preuve: 'Prouvé chez 7 des 11 outils relevés : Metricool (jusqu’à 35 images), Buffer, Iconosquare, Publer, Repurpose.io ; dans une offre payante chez Later et Vista Social.',
    cm: [{ plateforme: 'tiktok', fonction: 'carrousel' }], sources: [S.MC2, S.BU4, S.PU2, S.RP2] },
  { id: 'story_facebook', sens: 'retard', titre: 'Story Facebook',
    preuve: 'Prouvé chez 6 des 11 outils relevés : Metricool, Buffer, Publer, Repurpose.io ; dans une offre payante chez Hootsuite et Agorapulse.',
    cm: [{ plateforme: 'facebook', fonction: 'story' }], sources: [S.MC2, S.BU5, S.PU2, S.RP2, S.AG1] },
  { id: 'fil_threads', sens: 'retard', titre: 'Fil Threads (plusieurs posts à la suite)',
    preuve: 'Prouvé chez 3 des 11 outils relevés : Metricool (jusqu’à 80 posts), Buffer (jusqu’à 25), Publer (offre payante).',
    cm: [{ plateforme: 'threads', fonction: 'fil' }], sources: [S.MC3, S.BU2, S.PU2] },
  { id: 'premier_commentaire', sens: 'retard', titre: 'Premier commentaire programmé',
    preuve: 'Prouvé sur Instagram chez 9 des 11 outils relevés, souvent dans une offre payante.',
    cm: [{ plateforme: 'youtube', fonction: 'premier_commentaire' }, { plateforme: 'instagram', fonction: 'premier_commentaire' }, { plateforme: 'facebook', fonction: 'premier_commentaire' }, { plateforme: 'threads', fonction: 'premier_commentaire' }],
    sources: [S.MC2, S.BU1, S.PU1, S.AG1] },
  { id: 'lien_bio', sens: 'retard', titre: 'Lien en bio',
    preuve: 'Inclus chez Buffer, Publer et Repurpose.io ; dans une offre payante chez Metricool, Later, Hootsuite, Agorapulse et Vista Social.',
    cm: [{ transverse: 'lien_bio' }], sources: [S.BU10, S.PU1, S.RP1, S.MC1, S.HO1] },
  { id: 'assistant', sens: 'retard', titre: 'Assistant IA ou connexion MCP',
    preuve: 'Inclus chez Metricool et Buffer ; dans une offre payante chez Hootsuite, Planable, Iconosquare, Publer et Vista Social.',
    cm: [{ transverse: 'assistant' }], sources: [S.MC1, S.BU1, S.HO1, S.IC1, S.PU1] },

  { id: 'socle', sens: 'socle', titre: 'Programmer des vidéos TikTok, lire les statistiques Instagram, TikTok et Facebook',
    preuve: 'Prouvé chez les 11 outils relevés : le minimum attendu.',
    cm: [{ plateforme: 'tiktok', fonction: 'video_verticale' }, { plateforme: 'tiktok', fonction: 'statistiques' },
      { plateforme: 'instagram', fonction: 'statistiques' }, { plateforme: 'facebook', fonction: 'statistiques' }],
    sources: [S.MC1, S.BU10, S.IC1, S.RP1] },
]

// --- Lecture ------------------------------------------------------------------------------------------------------
/** La case d'une plateforme pour une fonction. */
export const caseDe = (f: Fonction, pl: Reseau): Case => CASES[f][pl]
/** Une fonction de cm hors plateforme. */
export const transverse = (id: string): Transverse | undefined => TRANSVERSES.find(x => x.id === id)

/** Ce que fait une personne de la bêta. Ajoutée à la main comme testeuse de l'app Meta, elle a sur Instagram, Threads
 *  et Facebook ce que l'app fait déjà : la vue « finalisation » sans l'attente de Meta (un développement en cours le
 *  reste). Ailleurs, la vue « Aujourd'hui ». `beta`, s'il est écrit, passe avant cette règle. */
export function vueBeta<X extends VueClient>(x: { aujourdhui: X; finalisation: X; beta?: X }, pl?: Platform): X {
  if (x.beta) return x.beta
  if (!pl || !META.includes(pl)) return x.aujourdhui
  const { attente, ...reste } = x.finalisation
  const sansMeta = (attente || []).filter(a => a !== 'meta')
  return (sansMeta.length ? { ...reste, attente: sansMeta } : reste) as X
}

/** Vue d'une case, d'une fonction hors plateforme ou d'une carte de réseau dans une vue de la page publique. */
export function vueSelon<X extends VueClient>(x: { aujourdhui: X; finalisation: X; beta?: X }, vue: VuePublique, pl?: Platform): X {
  return vue === 'beta' ? vueBeta(x, pl) : x[vue]
}

/** Vue client d'une référence du comparatif. */
export function vueDe(ref: RefCase, vue: VuePublique): VueClient | undefined {
  if ('transverse' in ref) { const x = transverse(ref.transverse); return x && vueSelon(x, vue) }
  const c = CASES[ref.fonction]?.[ref.plateforme]
  return c && vueSelon(c, vue, ref.plateforme)
}

/** État de cm pour une ligne du comparatif dans une vue : la moins favorable de ses cases (une ligne « Photo, carrousel
 *  et story » n'est disponible que si les trois le sont), avec toutes leurs attentes. */
export function statutCm(c: Comparaison, vue: VuePublique): VueClient {
  const vs = c.cm.map(r => vueDe(r, vue)).filter((x): x is VueClient => !!x)
  if (!vs.length) return { acces: 'non' }
  const pire = vs.reduce((a, b) => (RANG[b.acces] < RANG[a.acces] ? b : a))
  const attente = ATTENTES.filter(a => vs.some(x => x.attente?.includes(a)))
  return { acces: pire.acces, ...(attente.length ? { attente } : {}) }
}

/** Lignes du comparatif à montrer dans une vue : un avantage seulement si cm le propose vraiment dans cette vue
 *  (disponible, ou disponible avec une limite) ; un retard ou le socle tant que cm ne l'a pas entièrement (il sort
 *  de la vue « En cours de finalisation » s'il n'attend plus qu'une validation ; en développement, il reste). */
export function comparatif(vue: VuePublique): Comparaison[] {
  return COMPARATIF.filter(c => c.sens === 'avance'
    ? RANG[statutCm(c, vue).acces] >= RANG.limite
    : affichage(statutCm(c, vue)) !== 'disponible')
}

/** Lignes publiques à montrer : on cache celles où la fonction n'existe nulle part. */
export const fonctionsPubliques = () => FONCTIONS.filter(f => f.publique && PLATEFORMES.some(pl => CASES[f.id][pl].interne.some(x => x.etat !== 'inexistant')))

/** Nombre de cases par état interne (tuile de l'administration). */
export function compteEtats(): Record<Etat, number> {
  const n = Object.fromEntries(ETATS.map(e => [e, 0])) as Record<Etat, number>
  for (const f of FONCTIONS) for (const pl of PLATEFORMES) for (const x of CASES[f.id][pl].interne) n[x.etat]++
  return n
}

/** Tous les textes affichés (contrôle des traductions du site). */
export function textes(): string[] {
  const out = new Set<string>()
  const add = (s?: string) => { if (s) out.add(s) }
  for (const f of FONCTIONS) { add(f.label); add(f.aide) }
  for (const f of FONCTIONS) for (const pl of PLATEFORMES) {
    const c = CASES[f.id][pl]
    add(c.note); add(c.technique); add(c.aujourdhui.note); add(c.finalisation.note); add(c.beta?.note)
    for (const x of c.interne) add(x.texte)
  }
  for (const pl of PLATEFORMES) {
    const i = INFO_PLATEFORMES[pl]
    add(i.aujourdhui.etiquette); add(i.finalisation.etiquette)
    add(i.aujourdhui.resume); add(i.finalisation.resume); add(i.aujourdhui.note); add(i.finalisation.note)
    add(i.beta?.etiquette); add(i.beta?.resume); add(i.beta?.note)
    add(i.blocage); add(i.envois); add(i.taille)
  }
  for (const x of TRANSVERSES) { add(x.label); add(x.note); add(x.aujourdhui.note); add(x.finalisation.note) }
  for (const e of ETATS) { add(ETAT_INFO[e].droits); add(ETAT_INFO[e].cm) }
  for (const a of ATTENTES) add(ATTENTE_LABEL[a])
  for (const a of ACCES) add(ACCES_LABEL[a])
  for (const a of AFFICHAGES) add(AFFICHAGE_LABEL[a])
  for (const r of REVUES) { add(r.element); add(r.etat); add(r.source) }
  for (const c of COMPARATIF) { add(c.titre); add(c.preuve); for (const s of c.sources) add(s.nom) }
  return [...out]
}
