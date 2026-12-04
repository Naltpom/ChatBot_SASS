// FICHIER COPIÉ depuis shared/cm-core/podcast.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Podcasts par flux RSS (user story 57 ; docs/CM_ROUTINES.md §13) : règles communes au site (cm/) et à l'app (mobile/).
// Ne modifiez que shared/cm-core/ : `node shared/sync.mjs` recopie ce fichier dans cm/src/core/ et mobile/src/core/.
// Sans interface : types renvoyés par /api/cm/podcasts, catégories officielles d'Apple Podcasts (mêmes que le serveur :
// api/src/services/cm_podcast.py, comparées par api/tests/test_cm_podcast.py), plateformes où inscrire le flux (liens
// et étapes), contrôles d'une émission et d'un épisode (mêmes règles que le serveur), libellés. Les textes rendus sont
// des clés françaises, traduites par l'appelant (t()).

export type ShowType = 'episodic' | 'serial'
export type EpisodeType = 'full' | 'trailer' | 'bonus'
export type EpisodeState = 'draft' | 'scheduled' | 'published' | 'receiving' | 'processing' | 'error' | 'deleted'
export type DirectoryId = 'spotify' | 'apple' | 'deezer' | 'amazon' | 'youtube' | 'podcastindex'
/** [catégorie, sous-catégorie ou null], noms officiels d'Apple (en anglais dans le flux). */
export type Category = [string, string | null]

export interface PodcastShow {
  id: number
  org_id: number | null
  slug: string
  guid: string
  feed_url: string
  title: string
  subtitle: string | null
  description: string
  author: string
  owner_name: string | null
  owner_email: string
  language: string
  categories: Category[]
  explicit: boolean
  show_type: ShowType
  website: string | null
  copyright: string | null
  locked: boolean
  image_url: string | null
  image_size: number | null
  listings: Partial<Record<DirectoryId, string>>
  created_at: string | null
  updated_at: string | null
  episodes_count?: number
  episodes?: PodcastEpisode[]
  published?: number
  scheduled?: number
  can_edit?: boolean
}

export interface PodcastEpisode {
  id: number
  show_id: number
  guid: string
  ref: string | null
  title: string
  description: string
  description_html: string | null
  publish_at: string | null
  episode_number: number | null
  season_number: number | null
  episode_type: EpisodeType
  explicit: boolean | null
  state: EpisodeState
  audio_state: 'receiving' | 'processing' | 'ready' | 'error'
  audio_error: string | null
  audio_mime: string | null
  audio_size: number | null
  duration_sec: number | null
  source: { kind: 'upload' | 'asset' | 'post'; id?: number; file_name?: string | null } | null
  image_url: string | null
  transcript_url: string | null
  audio_url: string | null
  in_feed: boolean
  created_at: string | null
  updated_at: string | null
  upload?: { part_size: number; part_count: number; received_bytes: number; size: number }
  stale?: boolean
}

export interface PodcastStats {
  days?: number
  by_day: { day: string; downloads: number }[]
  clients: Record<string, number>
  total: number
  period: number
  episodes: { id: number; title: string; publish_at: string | null; total: number; last_7d: number; period: number }[]
}

// Limites (mêmes que api/src/services/cm_podcast.py).
export const TITLE_MAX = 255
export const SUBTITLE_MAX = 255
export const AUTHOR_MAX = 255
export const DESCRIPTION_MAX = 4000
export const CATEGORIES_MAX = 3
export const IMAGE_MIN = 1400
export const IMAGE_MAX = 3000
export const IMAGE_MAX_BYTES = 8 * 1024 * 1024
export const TRANSCRIPT_MAX_BYTES = 2 * 1024 * 1024
export const SLUG_RE = /^[a-z0-9](?:[a-z0-9-]{1,58}[a-z0-9])$/
export const LANG_RE = /^[a-z]{2,3}(?:-[A-Za-z]{2,4})?$/
export const EMAIL_RE = /^[^@\s<>"]+@[^@\s<>"]+\.[A-Za-z]{2,}$/
export const SHOW_TYPES: ShowType[] = ['episodic', 'serial']
export const EPISODE_TYPES: EpisodeType[] = ['full', 'trailer', 'bonus']
export const AUDIO_EXTENSIONS = ['mp3', 'm4a']
export const TRANSCRIPT_FORMATS = ['vtt', 'srt', 'txt', 'json']

// Catégories officielles d'Apple Podcasts (une ligne JSON par catégorie entre les marqueurs : lues par le test du
// serveur, qui les compare à APPLE_CATEGORIES de api/src/services/cm_podcast.py).
// APPLE_CATEGORIES:debut
const CATEGORY_ROWS: [string, string[]][] = [
  ["Arts", ["Books", "Design", "Fashion & Beauty", "Food", "Performing Arts", "Visual Arts"]],
  ["Business", ["Careers", "Entrepreneurship", "Investing", "Management", "Marketing", "Non-Profit"]],
  ["Comedy", ["Comedy Interviews", "Improv", "Stand-Up"]],
  ["Education", ["Courses", "How To", "Language Learning", "Self-Improvement"]],
  ["Fiction", ["Comedy Fiction", "Drama", "Science Fiction"]],
  ["Government", []],
  ["History", []],
  ["Health & Fitness", ["Alternative Health", "Fitness", "Medicine", "Mental Health", "Nutrition", "Sexuality"]],
  ["Kids & Family", ["Education for Kids", "Parenting", "Pets & Animals", "Stories for Kids"]],
  ["Leisure", ["Animation & Manga", "Automotive", "Aviation", "Crafts", "Games", "Hobbies", "Home & Garden", "Video Games"]],
  ["Music", ["Music Commentary", "Music History", "Music Interviews"]],
  ["News", ["Business News", "Daily News", "Entertainment News", "News Commentary", "Politics", "Sports News", "Tech News"]],
  ["Religion & Spirituality", ["Buddhism", "Christianity", "Hinduism", "Islam", "Judaism", "Religion", "Spirituality"]],
  ["Science", ["Astronomy", "Chemistry", "Earth Sciences", "Life Sciences", "Mathematics", "Natural Sciences", "Nature", "Physics", "Social Sciences"]],
  ["Society & Culture", ["Documentary", "Personal Journals", "Philosophy", "Places & Travel", "Relationships"]],
  ["Sports", ["Baseball", "Basketball", "Cricket", "Fantasy Sports", "Football", "Golf", "Hockey", "Rugby", "Running", "Soccer", "Softball", "Swimming", "Tennis", "Volleyball", "Wilderness", "Wrestling"]],
  ["Technology", []],
  ["True Crime", []],
  ["TV & Film", ["After Shows", "Film History", "Film Interviews", "Film Reviews", "TV Reviews"]],
]
// APPLE_CATEGORIES:fin
export const APPLE_CATEGORIES: Record<string, string[]> = Object.fromEntries(CATEGORY_ROWS)

/** Nom français des catégories principales (l'anglais garde le nom officiel d'Apple). */
export const CATEGORY_FR: Record<string, string> = {
  'Arts': 'Arts', 'Business': 'Entreprise', 'Comedy': 'Humour', 'Education': 'Éducation', 'Fiction': 'Fiction',
  'Government': 'Administration', 'History': 'Histoire', 'Health & Fitness': 'Santé et forme',
  'Kids & Family': 'Enfants et famille', 'Leisure': 'Loisirs', 'Music': 'Musique', 'News': 'Actualités',
  'Religion & Spirituality': 'Religion et spiritualité', 'Science': 'Sciences', 'Society & Culture': 'Société et culture',
  'Sports': 'Sport', 'Technology': 'Technologie', 'True Crime': 'Faits divers', 'TV & Film': 'Télé et cinéma',
}
/** Nom français des sous-catégories les plus courantes (les autres gardent le nom d'Apple). */
export const SUBCATEGORY_FR: Record<string, string> = {
  'Books': 'Livres', 'Food': 'Cuisine', 'Visual Arts': 'Arts visuels', 'Performing Arts': 'Arts du spectacle',
  'Fashion & Beauty': 'Mode et beauté', 'Careers': 'Carrière', 'Entrepreneurship': 'Entrepreneuriat',
  'Investing': 'Investissement', 'Courses': 'Cours', 'How To': 'Tutoriels', 'Language Learning': 'Langues',
  'Self-Improvement': 'Développement personnel', 'Drama': 'Drame', 'Science Fiction': 'Science-fiction',
  'Comedy Fiction': 'Fiction comique', 'Education for Kids': 'Éducation des enfants', 'Parenting': 'Parentalité',
  'Pets & Animals': 'Animaux', 'Stories for Kids': 'Histoires pour enfants', 'Video Games': 'Jeux vidéo',
  'Games': 'Jeux', 'Hobbies': 'Passe-temps', 'Home & Garden': 'Maison et jardin', 'Crafts': 'Loisirs créatifs',
  'Daily News': 'Actualité du jour', 'Tech News': 'Actualité tech', 'Politics': 'Politique',
  'Music History': 'Histoire de la musique', 'Music Interviews': 'Entretiens musicaux',
  'Music Commentary': 'Critique musicale', 'Documentary': 'Documentaire', 'Philosophy': 'Philosophie',
  'Places & Travel': 'Voyages', 'Relationships': 'Relations', 'Personal Journals': 'Journaux intimes',
  'Mental Health': 'Santé mentale', 'Nutrition': 'Nutrition', 'Fitness': 'Forme', 'Medicine': 'Médecine',
  'Film Reviews': 'Critiques de films', 'TV Reviews': 'Critiques télé', 'Film History': 'Histoire du cinéma',
}

/** Libellé d'une catégorie (« Fiction › Drame ») dans la langue de l'interface. */
export function categoryLabel(c: Category, lang: 'fr' | 'en' = 'fr'): string {
  const [main, sub] = c
  const m = lang === 'fr' ? CATEGORY_FR[main] || main : main
  if (!sub) return m
  return `${m} › ${lang === 'fr' ? SUBCATEGORY_FR[sub] || sub : sub}`
}

/** Catégories valides (1 à 3, dans la liste d'Apple, sans doublon) : codes des problèmes. */
export function categoriesProblems(cats: readonly Category[]): string[] {
  const out: string[] = []
  if (!cats.length) out.push('categories_empty')
  if (cats.length > CATEGORIES_MAX) out.push('categories_too_many')
  for (const [main, sub] of cats) {
    if (!(main in APPLE_CATEGORIES) || (sub && !APPLE_CATEGORIES[main].includes(sub))) { out.push('categories_unknown'); break }
  }
  const keys = cats.map(c => `${c[0]}|${c[1] || ''}`)
  if (new Set(keys).size !== keys.length) out.push('categories_duplicate')
  return out
}

// --------------------------------------------------------------------------
// Adresse du flux
// --------------------------------------------------------------------------

/** Adresse lisible tirée d'un titre (« Contes d'automne » → « contes-d-automne »), même règle que le serveur. */
export function slugify(text: string): string {
  const s = (text || '').normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase()
    .replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 60).replace(/-+$/g, '')
  return s.length >= 3 ? s : (s + '-podcast').slice(0, 60)
}

export const slugOk = (slug: string) => SLUG_RE.test((slug || '').trim().toLowerCase())

/** Adresse publique du flux : https://cm.chapote.fr/podcast/<slug>.xml (`base` : adresse du site de cm). */
export const feedUrl = (base: string, slug: string) => `${base.replace(/\/+$/, '')}/podcast/${slug}.xml`

// --------------------------------------------------------------------------
// Contrôles (avant l'envoi ; le serveur refait les mêmes)
// --------------------------------------------------------------------------

export interface ShowDraft {
  title: string
  description: string
  author: string
  owner_email: string
  language: string
  categories: Category[]
  slug?: string
  website?: string | null
}

export type ShowProblem = 'title' | 'title_long' | 'description' | 'description_long' | 'author' | 'owner_email'
  | 'language' | 'slug' | 'website' | 'categories_empty' | 'categories_too_many' | 'categories_unknown' | 'categories_duplicate'

export function showProblems(d: ShowDraft): ShowProblem[] {
  const out: ShowProblem[] = []
  const title = (d.title || '').trim()
  const desc = (d.description || '').trim()
  if (!title) out.push('title')
  else if (title.length > TITLE_MAX) out.push('title_long')
  if (!desc) out.push('description')
  else if (desc.length > DESCRIPTION_MAX) out.push('description_long')
  if (!(d.author || '').trim()) out.push('author')
  if (!EMAIL_RE.test((d.owner_email || '').trim())) out.push('owner_email')
  if (!LANG_RE.test((d.language || '').trim())) out.push('language')
  if (d.slug !== undefined && !slugOk(d.slug)) out.push('slug')
  if (d.website && !/^https?:\/\/[^\s<>"]+$/.test(d.website.trim())) out.push('website')
  out.push(...(categoriesProblems(d.categories) as ShowProblem[]))
  return out
}

/** Message (clé française) d'un problème d'émission. */
export const SHOW_PROBLEM_TEXT: Record<ShowProblem, string> = {
  title: 'Le titre est obligatoire.',
  title_long: 'Titre : 255 caractères au plus.',
  description: 'La description est obligatoire (Apple et Spotify l’affichent).',
  description_long: 'Description : 4 000 caractères au plus.',
  author: 'L’auteur est obligatoire.',
  owner_email: 'E-mail du propriétaire : obligatoire et valide (les plateformes y envoient un code de vérification).',
  language: 'Langue invalide (ex. fr, en, fr-CA).',
  slug: 'Adresse du flux : 3 à 60 lettres minuscules, chiffres ou tirets.',
  website: 'Site : adresse web invalide (https://…).',
  categories_empty: 'Choisissez au moins une catégorie.',
  categories_too_many: 'Trois catégories au plus.',
  categories_unknown: 'Catégorie inconnue d’Apple Podcasts.',
  categories_duplicate: 'Catégorie en double.',
}

export interface EpisodeDraft {
  title: string
  description: string
  episode_number?: number | null
  season_number?: number | null
  episode_type?: EpisodeType
}

export type EpisodeProblem = 'title' | 'title_long' | 'description' | 'description_long' | 'number' | 'type'

export function episodeProblems(d: EpisodeDraft): EpisodeProblem[] {
  const out: EpisodeProblem[] = []
  const title = (d.title || '').trim()
  const desc = (d.description || '').trim()
  if (!title) out.push('title')
  else if (title.length > TITLE_MAX) out.push('title_long')
  if (!desc) out.push('description')
  else if (desc.length > DESCRIPTION_MAX) out.push('description_long')
  for (const n of [d.episode_number, d.season_number]) {
    if (n !== null && n !== undefined && (!Number.isInteger(n) || n < 1 || n > 100000)) { out.push('number'); break }
  }
  if (d.episode_type && !EPISODE_TYPES.includes(d.episode_type)) out.push('type')
  return out
}

export const EPISODE_PROBLEM_TEXT: Record<EpisodeProblem, string> = {
  title: 'Le titre est obligatoire.',
  title_long: 'Titre : 255 caractères au plus.',
  description: 'La description est obligatoire.',
  description_long: 'Description : 4 000 caractères au plus.',
  number: 'Numéros d’épisode et de saison : nombres entiers de 1 à 100 000.',
  type: 'Type d’épisode : complet, bande-annonce ou bonus.',
}

/** Fichier son accepté tel quel (MP3, M4A) ou vidéo dont cm extrait le son (MP4, MOV). */
export function audioFileKind(f: { name: string; type?: string }): 'audio' | 'video' | null {
  const ext = (/\.([a-z0-9]+)$/i.exec(f.name)?.[1] || '').toLowerCase()
  if (['mp3', 'm4a', 'aac'].includes(ext) || /^audio\//.test(f.type || '')) return 'audio'
  if (['mp4', 'mov'].includes(ext) || /^video\//.test(f.type || '')) return 'video'
  return null
}

/** Image d'émission acceptée : carré de 1 400 à 3 000 px. */
export const imageSideOk = (w: number, h: number) => w === h && w >= IMAGE_MIN && w <= IMAGE_MAX

// --------------------------------------------------------------------------
// Libellés
// --------------------------------------------------------------------------

export const EPISODE_STATE_LABEL: Record<EpisodeState, string> = {
  draft: 'Brouillon', scheduled: 'Programmé', published: 'Publié', receiving: 'Envoi du fichier',
  processing: 'Préparation du son', error: 'Erreur', deleted: 'Retiré',
}
export const EPISODE_TYPE_LABEL: Record<EpisodeType, string> = { full: 'Épisode complet', trailer: 'Bande-annonce', bonus: 'Bonus' }
export const SHOW_TYPE_LABEL: Record<ShowType, string> = {
  episodic: 'Épisodique (le plus récent d’abord)', serial: 'En série (dans l’ordre, du premier au dernier)',
}
/** Appli d'écoute reconnue par les statistiques (api/src/services/cm_podcast_stats.py). */
export const CLIENT_LABEL: Record<string, string> = {
  spotify: 'Spotify', apple: 'Apple Podcasts', deezer: 'Deezer', amazon: 'Amazon Music', youtube: 'YouTube',
  pocketcasts: 'Pocket Casts', overcast: 'Overcast', castbox: 'Castbox', podcastaddict: 'Podcast Addict',
  browser: 'Navigateur', other: 'Autres applis',
}

/** Durée lisible : 42 s, 3:07, 1:02:03. */
export function formatDuration(sec: number | null | undefined): string {
  if (!sec || sec < 0) return '—'
  const s = Math.round(sec)
  if (s < 60) return `${s} s`
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const r = String(s % 60).padStart(2, '0')
  return h ? `${h}:${String(m).padStart(2, '0')}:${r}` : `${m}:${r}`
}

// --------------------------------------------------------------------------
// Inscrire le flux sur les plateformes (une fois, à la main)
// --------------------------------------------------------------------------

export interface Directory {
  id: DirectoryId
  name: string
  /** Page où l'on inscrit le flux. */
  url: string
  /** Étapes (clés françaises, traduites par l'appelant ; {feed} = adresse du flux). */
  steps: string[]
  /** Délai habituel de validation. */
  delay: string
  /** Exemple d'adresse de l'émission une fois acceptée (aide de saisie). */
  example: string
}

export const DIRECTORIES: Directory[] = [
  {
    id: 'spotify', name: 'Spotify', url: 'https://creators.spotify.com/',
    steps: [
      'Connectez-vous à Spotify for Creators avec un compte Spotify.',
      'Choisissez « Ajouter un podcast existant » (vous avez déjà un flux RSS).',
      'Collez l’adresse du flux, puis demandez le code de vérification.',
      'Recopiez le code reçu à l’e-mail du propriétaire de l’émission.',
      'Choisissez la catégorie et le pays, puis validez.',
    ],
    delay: 'En ligne en quelques heures.',
    example: 'https://open.spotify.com/show/…',
  },
  {
    id: 'apple', name: 'Apple Podcasts', url: 'https://podcastsconnect.apple.com/',
    steps: [
      'Connectez-vous à Apple Podcasts Connect avec un identifiant Apple.',
      'Cliquez sur « + » puis « Nouvelle émission ».',
      'Choisissez « Ajouter une émission avec un flux RSS » et collez l’adresse du flux.',
      'Vérifiez les informations lues dans le flux, choisissez la disponibilité, puis « Publier ».',
    ],
    delay: 'Vérification par Apple : de 1 à 5 jours.',
    example: 'https://podcasts.apple.com/fr/podcast/…',
  },
  {
    id: 'deezer', name: 'Deezer', url: 'https://podcasters.deezer.com/',
    steps: [
      'Connectez-vous à Deezer for Podcasters avec un compte Deezer.',
      'Cliquez sur « Soumettre un podcast » et collez l’adresse du flux.',
      'Acceptez les conditions et envoyez.',
    ],
    delay: 'Validation par Deezer : quelques jours.',
    example: 'https://www.deezer.com/fr/show/…',
  },
  {
    id: 'amazon', name: 'Amazon Music', url: 'https://podcasters.amazon.com/',
    steps: [
      'Connectez-vous à Amazon Music for Podcasters avec un compte Amazon.',
      'Choisissez « Ajouter votre podcast » et collez l’adresse du flux.',
      'Recopiez le code reçu à l’e-mail du propriétaire de l’émission, puis validez.',
    ],
    delay: 'En ligne en 1 à 2 jours (Audible compris).',
    example: 'https://music.amazon.fr/podcasts/…',
  },
  {
    id: 'youtube', name: 'YouTube Music', url: 'https://studio.youtube.com/',
    steps: [
      'Ouvrez YouTube Studio sur la chaîne qui portera le podcast.',
      'Créer → « Nouveau podcast », puis « Envoyer un flux RSS ».',
      'Collez l’adresse du flux et acceptez les conditions (code envoyé à l’e-mail du propriétaire).',
      'Chaque épisode devient une vidéo (image fixe) de la chaîne, aussi écoutable dans YouTube Music.',
    ],
    delay: 'Premiers épisodes importés en quelques heures (pas encore ouvert dans tous les pays).',
    example: 'https://www.youtube.com/playlist?list=…',
  },
  {
    id: 'podcastindex', name: 'Podcast Index', url: 'https://podcastindex.org/add',
    steps: [
      'Ouvrez la page « Add » de Podcast Index (sans compte).',
      'Collez l’adresse du flux et envoyez.',
      'Les applis libres (Podverse, Fountain, Castamatic…) trouvent l’émission dans la foulée.',
    ],
    delay: 'Immédiat.',
    example: 'https://podcastindex.org/podcast/…',
  },
]

/** Adresse d'une émission notée pour une plateforme : https obligatoire (même règle que le serveur). */
export const listingUrlOk = (url: string) => /^https:\/\/[^\s<>"]+$/.test((url || '').trim()) && url.trim().length <= 500
