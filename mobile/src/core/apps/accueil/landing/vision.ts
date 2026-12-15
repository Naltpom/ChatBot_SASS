// FICHIER COPIÉ depuis shared/cm-core/apps/accueil/landing/vision.ts : ne le modifiez pas ici (node shared/sync.mjs).
// « Notre vision » (user story 62) : la feuille de route des réseaux que Chapote CM va ajouter, par ordre de priorité.
// Ne modifiez que shared/cm-core/ : `node shared/sync.mjs` recopie ce fichier dans cm/src/core/ et mobile/src/core/.
// Les données vivent en base (API : GET /api/cm/vision, administration /api/cm/admin/vision, api/src/cm/apps/admin/vision/service.py).
// Ce module donne leurs types, les libellés des états, le déplacement d'une ligne (administration) et le CONTENU DE
// REPLI de la page publique /vision : les lignes publiques de départ, affichées au pré-rendu du build (qui ne peut
// pas appeler l'API) et tant que l'API n'a pas répondu. Elles doivent rester identiques aux lignes publiques laissées
// par les migrations de la table cm_vision_entries (api/tests/cm/apps/admin/vision/test_cm_vision.py le vérifie).
// Les textes des lignes sont des données (français et anglais) : jamais passés à la fonction de traduction.

/** États d'un réseau : idée → prévu → en cours → fait, ou écarté. */
export type VisionStatut = 'idea' | 'planned' | 'in_progress' | 'done' | 'dropped'
export const VISION_STATUTS: readonly VisionStatut[] = ['idea', 'planned', 'in_progress', 'done', 'dropped']
/** Libellés français des états (passés à t() par les pages : traductions dans cm/src/lib/i18n/en/vision.ts). */
export const VISION_STATUT_LABEL: Record<VisionStatut, string> = {
  idea: 'Idée', planned: 'Prévu', in_progress: 'En cours', done: 'Fait', dropped: 'Écarté',
}

/** Textes publics d'une ligne, en français ; `<champ>_en` : en anglais (vide : le français). */
export const VISION_TEXTES = ['network', 'detail', 'audience', 'competitors', 'api_access'] as const
export type VisionTexte = typeof VISION_TEXTES[number]
type TextesVision = { [K in VisionTexte]: K extends 'network' ? string : string | null } & { [K in `${VisionTexte}_en`]: string | null }

/** Une ligne telle que la lit tout le monde (GET /api/cm/vision) : rang parmi les lignes publiques, sans champ interne. */
export type LigneVision = TextesVision & { id: number; rank: number; status: VisionStatut; updated_at: string | null }
export interface VisionPublique { entries: LigneVision[]; updated_at: string | null }

/** Une ligne dans l'administration (GET /api/cm/admin/vision) : rang dans la liste complète et champs internes. */
export type LigneVisionAdmin = Omit<LigneVision, 'rank'> & {
  position: number; effort: string | null; story_ref: number | null; note: string | null; public: boolean
  created_at: string | null; updated_by: { name: string | null; via: 'human' | 'service' | null } | null
}

/** Texte d'une ligne dans la langue de la page (anglais vide : le français). */
export function texteVision(l: TextesVision, champ: VisionTexte, lang: 'fr' | 'en'): string | null {
  const en = lang === 'en' ? l[`${champ}_en`] : null
  return (en && en.trim()) || l[champ] || null
}

/** Nouvel ordre des ids après le déplacement d'une ligne (`delta` : -1 monter, +1 descendre ; `vers` : index visé).
 *  Rend null si rien ne bouge (bord de la liste, id inconnu). */
export function deplacer(ids: readonly number[], id: number, cible: { delta: number } | { vers: number }): number[] | null {
  const de = ids.indexOf(id)
  if (de < 0) return null
  const a = 'delta' in cible ? de + cible.delta : cible.vers
  if (a < 0 || a >= ids.length || a === de) return null
  const out = ids.filter(x => x !== id)
  out.splice(a, 0, id)
  return out
}

/** Date de mise à jour affichée avec le contenu de repli. */
export const VISION_DEPART_DATE = '2026-12-11'

/** Lignes publiques de départ (contenu de repli de /vision). Le bloc entre les deux marqueurs est du JSON, une ligne
 *  par réseau, lu tel quel par api/tests/cm/apps/admin/vision/test_cm_vision.py. */
export const VISION_DEPART: readonly LigneVision[] = [
  // VISION_DEPART:debut
  {"id": -1, "rank": 1, "status": "done", "network": "Podcasts", "network_en": "Podcasts", "detail": "Spotify, Apple Podcasts, Deezer, Amazon Music et YouTube Music : un seul flux RSS pour tous", "detail_en": "Spotify, Apple Podcasts, Deezer, Amazon Music and YouTube Music: one RSS feed for all", "audience": "Spotify : environ 700 millions d’auditeurs", "audience_en": "Spotify: about 700 million listeners", "competitors": "Repurpose.io seulement (par Libsyn ou Captivate)", "competitors_en": "Only Repurpose.io (through Libsyn or Captivate)", "api_access": "Aucun audit : un flux RSS hébergé par Chapote CM, inscrit une fois à la main sur chaque plateforme", "api_access_en": "No review: an RSS feed hosted by Chapote CM, submitted once by hand to each platform", "updated_at": null},
  {"id": -2, "rank": 2, "status": "planned", "network": "Pinterest", "network_en": "Pinterest", "detail": null, "detail_en": null, "audience": "Environ 550 millions d’utilisateurs", "audience_en": "About 550 million users", "competitors": "9 outils sur 11", "competitors_en": "9 tools out of 11", "api_access": "API v5 gratuite, application à faire valider par Pinterest", "api_access_en": "Free API v5, app to be approved by Pinterest", "updated_at": null},
  {"id": -3, "rank": 3, "status": "done", "network": "LinkedIn", "network_en": "LinkedIn", "detail": "Pages et profils", "detail_en": "Pages and profiles", "audience": "Environ 1 milliard de membres", "audience_en": "About 1 billion members", "competitors": "11 outils sur 11", "competitors_en": "11 tools out of 11", "api_access": "API gratuite, mais l’accès « Community Management » s’obtient sur dossier", "api_access_en": "Free API, but “Community Management” access is granted on application", "updated_at": null},
  {"id": -4, "rank": 4, "status": "idea", "network": "X", "network_en": "X", "detail": null, "detail_en": null, "audience": "Environ 550 millions d’utilisateurs", "audience_en": "About 550 million users", "competitors": "9 outils sur 11, souvent en option payante", "competitors_en": "9 tools out of 11, often as a paid add-on", "api_access": "API payante dès qu’on publie", "api_access_en": "Paid API as soon as you post", "updated_at": null},
  {"id": -5, "rank": 5, "status": "idea", "network": "Snapchat", "network_en": "Snapchat", "detail": "Spotlight et Stories", "detail_en": "Spotlight and Stories", "audience": "Environ 900 millions d’utilisateurs", "audience_en": "About 900 million users", "competitors": "Later, Vista Social et Repurpose.io", "competitors_en": "Later, Vista Social and Repurpose.io", "api_access": "API de publication réservée aux partenaires de Snap", "api_access_en": "Publishing API reserved for Snap partners", "updated_at": null},
  {"id": -6, "rank": 6, "status": "planned", "network": "Telegram", "network_en": "Telegram", "detail": "Chaînes", "detail_en": "Channels", "audience": "Environ 1 milliard d’utilisateurs", "audience_en": "About 1 billion users", "competitors": "Publer", "competitors_en": "Publer", "api_access": "Bot API gratuite : le bot de Chapote CM devient administrateur de la chaîne", "api_access_en": "Free Bot API: the Chapote CM bot becomes an admin of the channel", "updated_at": null},
  {"id": -7, "rank": 7, "status": "planned", "network": "Discord", "network_en": "Discord", "detail": "Salons d’annonces", "detail_en": "Announcement channels", "audience": "Environ 200 millions d’utilisateurs", "audience_en": "About 200 million users", "competitors": "Aucun des 11 outils", "competitors_en": "None of the 11 tools", "api_access": "Webhook de salon collé par l’utilisateur, ou bot Chapote CM ajouté au serveur (OAuth2)", "api_access_en": "Channel webhook pasted by the user, or a Chapote CM bot added to the server (OAuth2)", "updated_at": null},
  {"id": -8, "rank": 8, "status": "idea", "network": "Google Business Profile", "network_en": "Google Business Profile", "detail": "Fiche Google Maps", "detail_en": "Google Maps listing", "audience": "Commerces et lieux", "audience_en": "Shops and venues", "competitors": "6 outils sur 11", "competitors_en": "6 tools out of 11", "api_access": "Accès à demander à Google", "api_access_en": "Access to request from Google", "updated_at": null},
  {"id": -9, "rank": 9, "status": "planned", "network": "Bluesky", "network_en": "Bluesky", "detail": null, "detail_en": null, "audience": "Environ 40 millions d’utilisateurs", "audience_en": "About 40 million users", "competitors": "6 outils sur 11", "competitors_en": "6 tools out of 11", "api_access": "Protocole AT ouvert et gratuit", "api_access_en": "Open and free AT Protocol", "updated_at": null},
  {"id": -10, "rank": 10, "status": "idea", "network": "Webhooks sortants", "network_en": "Outgoing webhooks", "detail": "Zapier, Make, n8n, Slack… : pour relier tout le reste", "detail_en": "Zapier, Make, n8n, Slack…: to connect everything else", "audience": null, "audience_en": null, "competitors": "Metricool, Buffer et Publer (par leur API)", "competitors_en": "Metricool, Buffer and Publer (through their API)", "api_access": "À construire par Chapote CM", "api_access_en": "To be built by Chapote CM", "updated_at": null},
  {"id": -11, "rank": 11, "status": "idea", "network": "Mastodon, Tumblr, WordPress, Substack Notes, LINE", "network_en": "Mastodon, Tumblr, WordPress, Substack Notes, LINE", "detail": "LINE : compte officiel", "detail_en": "LINE: official account", "audience": "Plus petites audiences", "audience_en": "Smaller audiences", "competitors": "1 à 2 outils chacun", "competitors_en": "1 to 2 tools each", "api_access": "API ouvertes (Substack : pas d’API publique)", "api_access_en": "Open APIs (Substack: no public API)", "updated_at": null},
  // VISION_DEPART:fin
]

/** Contenu de repli complet, au format de la réponse de l'API. */
export const visionDepart = (): VisionPublique => ({ entries: [...VISION_DEPART], updated_at: `${VISION_DEPART_DATE}T12:00:00Z` })
