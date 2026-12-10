// FICHIER COPIÉ depuis shared/cm-core/platforms.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Registre des plateformes sociales, commun au site (cm/) et à l'app (mobile/). Source unique : shared/cm-core/
// (voir accounts.ts ; `node shared/sync.mjs` recopie ce fichier dans cm/src/core/ et mobile/src/core/).
// Ici seulement ce qui est IDENTIQUE dans les deux projets (ordre, nom, routes, capacités, liens). Ce qui est propre à
// un projet (logo, couleurs du thème, panneau d'options du Composer, textes de connexion) vit dans cm/src/platforms.ts
// et mobile/src/lib/platforms.ts, qui ont une entrée par plateforme de ce registre.
// Ajouter une plateforme côté front : une entrée dans DEFS (l'ordre du tableau est l'ordre affiché partout),
// puis une entrée dans chacun des deux registres de projet.

/** Nature d'une publication : vidéo, image, texte, carrousel, story (Instagram : une photo ou une vidéo de 3 à
 *  60 s), son seul (MP3 ou M4A, podcast seulement), sondage, texte long et fil de posts (Threads seulement), document
 *  PDF (LinkedIn seulement). Une nature inconnue de ce front (serveur plus récent) est ignorée : jamais proposée. */
export type PostKind = 'video' | 'image' | 'text' | 'carousel' | 'story' | 'audio' | 'poll' | 'long_text' | 'thread' | 'document'
/** Option d'une cible qui porte son texte propre (légende, titre, texte, description). */
export type TextKey = 'caption' | 'title' | 'text' | 'description'
/** Chiffre relevé par les API officielles (GET /api/cm/stats → metrics ; `followers` : du compte, les autres : par
 *  publication). */
export type StatMetric = 'followers' | 'views' | 'likes' | 'comments' | 'shares' | 'saves'
/** Drapeau de GET /config qui ouvre la connexion d'une plateforme. */
export type ConfigFlag = 'tiktok' | 'youtube' | 'instagram_api' | 'threads' | 'facebook' | 'podcast' | 'linkedin'
/** Ce que le lien de profil lit d'un compte. */
export interface ProfileRef { username?: string | null; handle?: string | null; page_id?: string | null }

interface Def<P extends string = string> {
  id: P
  /** Nom affiché, jamais traduit (« TikTok »). */
  label: string
  /** Clé i18n du type de compte attendu (accueil, parcours) : « Compte TikTok ». */
  signupHint: string
  /** Drapeau de /config qui ouvre la connexion. */
  configFlag: ConfigFlag
  /** Plateforme optionnelle : proposée à la connexion seulement si /config l'ouvre, pastille de filtre seulement
   *  avec un compte (les autres : toujours listées, grisées si le module est éteint). */
  optIn: boolean
  /** Connexion : OAuth 'meta' (Meta, et LinkedIn par les mêmes routes) → /api/cm/{p}/oauth/… {org_id} ; OAuth 'own' →
   *  /api/{p}/oauth/… {org_id, app:'cm'} ; 'form' : pas d'OAuth, le compte naît d'un formulaire propre à la plateforme
   *  (émission de podcast). */
  oauth: 'meta' | 'own' | 'form'
  /** Connexion par choix de Pages : l'échange OAuth ne connecte rien, il rend des Pages à choisir (Facebook). */
  pagePicker: boolean
  /** Déconnexion : DELETE path(id), suivi de la requête ?org si withOrg. */
  disconnect: { path: (id: number) => string; withOrg: boolean }
  /** Natures acceptées quand /config.post_kinds ne le dit pas (repli de l'app ; le site garde « vidéo seulement »). */
  kinds: readonly PostKind[]
  /** Chiffres relevés pour cette plateforme (repli : miroir de `stats_metrics` des adaptateurs de l'API, que
   *  GET /api/cm/stats renvoie dans `metrics` ; la valeur de l'API passe avant quand elle est connue). */
  metrics: readonly StatMetric[]
  /** Nom court d'un chiffre quand celui de tous ne convient pas (podcast : les vues sont des écoutes). Clé i18n. */
  metricShort?: Partial<Record<StatMetric, string>>
  /** Texte propre d'une cible (lignes « diffère du texte commun », publication manuelle). */
  textKey: TextKey
  /** Texte modifiable d'une cible déjà planifiée (≠ textKey pour YouTube : on modifie le titre). */
  editKey: TextKey
  /** Commentaires lisibles par l'API (TikTok : non, on renvoie vers l'app). */
  comments: boolean
  /** Repli « réponse privée » à un commentaire. */
  privateReply: boolean
  /** Messages privés (Instagram, Messenger d'une Page). */
  dm: boolean
  /** Réponses automatiques par mot-clé. */
  keywordReplies: boolean
  /** Reels d'essai (versions d'essai d'une publication). */
  trials: boolean
  /** Le compte a une catégorie affichée après son type (« Page Facebook · Restaurant »). */
  hasCategory: boolean
  /** Les chiffres comptent des « publications » (sinon des « vidéos »). */
  countsPosts: boolean
  /** Envoi en brouillon : la publication attend dans l'app de la plateforme (cible INBOX, « à terminer dans … »). */
  inboxDrafts: boolean
  /** Profil chez la plateforme (lien « Voir sur … ») ; null sans identifiant public connu. */
  profileUrl: (a: ProfileRef) => string | null
  /** Lien d'une publication faite à la main : motif attendu et exemple affiché. Absent : chaque projet a sa
   *  propre variante (Facebook diffère entre le site et l'app), à fournir par son registre. */
  publishedLink?: { pattern: RegExp; example: string }
}

const DEFS = [
  {
    id: 'tiktok', label: 'TikTok', signupHint: 'Compte TikTok', configFlag: 'tiktok', optIn: false,
    oauth: 'own', pagePicker: false, disconnect: { path: id => `/api/tiktok/accounts/${id}`, withOrg: false },
    kinds: ['video'], metrics: ['followers', 'views', 'likes', 'comments', 'shares'], textKey: 'title', editKey: 'title',
    comments: false, privateReply: false, dm: false, keywordReplies: false, trials: false, hasCategory: false, countsPosts: false,
    inboxDrafts: true,
    profileUrl: a => (a.username ? `https://www.tiktok.com/@${encodeURIComponent(a.username)}` : null),
    publishedLink: { pattern: /^https:\/\/(www\.|vm\.|vt\.|m\.)?tiktok\.com\//i, example: 'https://www.tiktok.com/@compte/video/…' },
  },
  {
    id: 'youtube', label: 'YouTube', signupHint: 'Chaîne YouTube (Shorts)', configFlag: 'youtube', optIn: false,
    oauth: 'own', pagePicker: false, disconnect: { path: id => `/api/youtube/accounts/${id}`, withOrg: false },
    kinds: ['video'], metrics: ['followers', 'views', 'likes', 'comments'], textKey: 'description', editKey: 'title',
    comments: true, privateReply: false, dm: false, keywordReplies: false, trials: false, hasCategory: false, countsPosts: false,
    inboxDrafts: false,
    profileUrl: a => (a.handle ? `https://www.youtube.com/${a.handle.startsWith('@') ? encodeURI(a.handle) : '@' + encodeURIComponent(a.handle)}` : null),
    publishedLink: { pattern: /^https:\/\/((www\.|m\.)?youtube\.com\/(shorts\/|watch\?v=|live\/)|youtu\.be\/)[\w-]{6,}/i, example: 'https://youtube.com/shorts/…' },
  },
  {
    id: 'instagram', label: 'Instagram', signupHint: 'Compte pro ou créateur', configFlag: 'instagram_api', optIn: false,
    oauth: 'meta', pagePicker: false, disconnect: { path: id => `/api/cm/instagram/accounts/${id}`, withOrg: true },
    kinds: ['video'], metrics: ['followers', 'views', 'likes', 'comments', 'shares', 'saves'], textKey: 'caption', editKey: 'caption',
    comments: true, privateReply: true, dm: true, keywordReplies: true, trials: true, hasCategory: false, countsPosts: false,
    inboxDrafts: false,
    profileUrl: a => (a.username ? `https://www.instagram.com/${encodeURIComponent(a.username)}/` : null),
    publishedLink: { pattern: /^https:\/\/(www\.)?instagram\.com\/([\w.]+\/)?(reels?|p|tv)\/[\w-]+/i, example: 'https://www.instagram.com/reel/…' },
  },
  {
    id: 'threads', label: 'Threads', signupHint: 'Profil Threads', configFlag: 'threads', optIn: true,
    oauth: 'meta', pagePicker: false, disconnect: { path: id => `/api/cm/threads/accounts/${id}`, withOrg: true },
    kinds: ['video', 'image', 'text', 'carousel'], metrics: ['followers', 'views', 'likes', 'comments', 'shares'], textKey: 'text', editKey: 'text',
    comments: true, privateReply: false, dm: false, keywordReplies: false, trials: false, hasCategory: false, countsPosts: true,
    inboxDrafts: false,
    profileUrl: a => (a.username ? `https://www.threads.com/@${encodeURIComponent(a.username)}` : null),
    publishedLink: { pattern: /^https:\/\/(www\.)?threads\.(com|net)\/@[\w.]+\/post\/[\w-]+/i, example: 'https://www.threads.com/@compte/post/…' },
  },
  {
    id: 'facebook', label: 'Facebook', signupHint: 'Page Facebook', configFlag: 'facebook', optIn: true,
    oauth: 'meta', pagePicker: true, disconnect: { path: id => `/api/cm/facebook/pages/${id}`, withOrg: true },
    kinds: ['video', 'image', 'text'], metrics: ['followers', 'views', 'likes', 'comments'], textKey: 'description', editKey: 'description',
    comments: true, privateReply: true, dm: true, keywordReplies: false, trials: false, hasCategory: true, countsPosts: true,
    inboxDrafts: false,
    profileUrl: a => { const id = a.username || a.page_id; return id ? `https://www.facebook.com/${encodeURIComponent(id)}` : null },
    // publishedLink : variante propre à chaque projet (site : /^https:\/\/((www|m|web)\.)?(facebook\.com|fb\.watch)\//i ;
    // app : /^https:\/\/((www\.|m\.|web\.)?facebook\.com|fb\.watch)\/\S+/i) → cm/src/platforms.ts, mobile/src/lib/platforms.ts.
  },
  {
    // Le compte est une émission dont cm sert le flux RSS : ni jeton, ni boîte de réception, ni profil chez un tiers.
    id: 'podcast', label: 'Podcast', signupHint: 'Émission de podcast', configFlag: 'podcast', optIn: true,
    oauth: 'form', pagePicker: false, disconnect: { path: id => `/api/cm/podcast/accounts/${id}`, withOrg: true },
    kinds: ['video', 'audio'], metrics: ['views'], metricShort: { views: 'écoutes' }, textKey: 'description', editKey: 'title',
    comments: false, privateReply: false, dm: false, keywordReplies: false, trials: false, hasCategory: false, countsPosts: false,
    inboxDrafts: false,
    profileUrl: () => null,
    // Un épisode a une adresse par appli d'écoute : toute adresse https convient.
    publishedLink: { pattern: /^https:\/\/\S+\.\S+/i, example: 'https://open.spotify.com/episode/…' },
  },
  {
    // Profil personnel : LinkedIn ne donne à l'app ni la lecture des posts, ni les commentaires, ni l'adresse publique
    // du profil (pas de chiffres, pas de boîte de réception, pas de lien « Voir sur LinkedIn »).
    id: 'linkedin', label: 'LinkedIn', signupHint: 'Profil LinkedIn', configFlag: 'linkedin', optIn: true,
    oauth: 'meta', pagePicker: false, disconnect: { path: id => `/api/cm/linkedin/accounts/${id}`, withOrg: true },
    kinds: ['video', 'image', 'text', 'carousel', 'document'], metrics: [], textKey: 'text', editKey: 'text',
    comments: false, privateReply: false, dm: false, keywordReplies: false, trials: false, hasCategory: false, countsPosts: true,
    inboxDrafts: false,
    profileUrl: () => null,
    publishedLink: { pattern: /^https:\/\/(www\.)?linkedin\.com\/(feed\/update|posts)\/\S+/i, example: 'https://www.linkedin.com/feed/update/…' },
  },
] as const satisfies readonly Def[]

/** Identifiant d'une plateforme ('tiktok' | 'youtube' | 'instagram' | 'threads' | 'facebook' | 'podcast' |
 *  'linkedin'), dérivé du registre. */
export type Platform = (typeof DEFS)[number]['id']
/** Entrée du registre. */
export type PlatformDef = Def<Platform>

/** Le registre, dans l'ordre affiché partout (tri, sections, pastilles, courbes). */
export const PLATFORMS: readonly PlatformDef[] = DEFS
/** Les identifiants, dans le même ordre. */
export const PLATFORM_IDS: readonly Platform[] = DEFS.map(d => d.id)

/** En-tête par lequel le site et l'app annoncent à l'API les plateformes qu'ils savent afficher : une app installée
 *  qui ne l'envoie pas ne reçoit rien d'une plateforme ajoutée après elle (docs/CM_ROUTINES.md §13). */
export const PLATFORMS_HEADER = 'X-Chapote-Platforms'
/** Valeur de cet en-tête : les plateformes de ce registre, séparées par des virgules. */
export const PLATFORMS_HEADER_VALUE = PLATFORM_IDS.join(',')

const BY_ID = new Map<string, PlatformDef>(PLATFORMS.map(d => [d.id, d]))
export const isPlatform = (x: unknown): x is Platform => typeof x === 'string' && BY_ID.has(x)
/** Entrée d'une plateforme (l'identifiant doit être connu : vérifier avec isPlatform s'il vient de l'extérieur). */
export const platformDef = (id: Platform): PlatformDef => {
  const def = BY_ID.get(id)
  if (!def) throw new TypeError(`platformDef: ${id}`)
  return def
}
/** Plateformes qui ont une capacité, dans l'ordre du registre. */
export const platformsWhere = (pred: (d: PlatformDef) => boolean): Platform[] => PLATFORMS.filter(pred).map(d => d.id)

/** Capacités (champs booléens d'une entrée : comments, dm, trials, optIn…). */
export type Capability = { [K in keyof Def]-?: Def[K] extends boolean ? K : never }[keyof Def]
/** Plateformes qui ont une capacité, en type (DmPlatform = PlatformWith<'dm'>) : suit le registre tout seul. */
export type PlatformWith<C extends Capability> = Extract<(typeof DEFS)[number], { readonly [K in C]: true }>['id']
/** Capacité d'une plateforme reçue de l'API (lecture tolérante) ; `unknown` : la réponse pour une plateforme que ce
 *  front ne connaît pas encore (serveur plus récent). */
export const can = (p: string | null | undefined, cap: Capability, unknown = false): boolean =>
  (isPlatform(p) ? platformDef(p)[cap] : unknown)
/** Garde de type : plateforme connue qui a la capacité. */
export const isPlatformWith = <C extends Capability>(p: unknown, cap: C): p is PlatformWith<C> => isPlatform(p) && platformDef(p)[cap]
/** Plateforme d'une clé « youtube:12 » (sans contrôle de l'id ; null si la plateforme est inconnue). Clé complète
 *  et vérifiée : parseAccountKey (accounts.ts). */
export function platformOfKey(k: string): Platform | null {
  const i = k.indexOf(':'), p = i < 0 ? null : k.slice(0, i)
  return isPlatform(p) ? p : null
}

/** « tiktok:12 » : plateforme connue, id de 1 à 10 chiffres (groupes 1 et 2). */
export const ACCOUNT_KEY_RE = new RegExp(`^(${PLATFORM_IDS.join('|')}):(\\d{1,10})$`)

/** Connexion ouverte d'après /config (drapeau de la plateforme ; false sans /config). */
export function configEnabled(config: Partial<Record<ConfigFlag, boolean | null | undefined>> | null | undefined, p: Platform): boolean {
  return config?.[platformDef(p).configFlag] ?? false
}
/** Plateformes connectées par OAuth (les autres naissent d'un formulaire : oauth 'form'). */
export const isOAuth = (p: Platform): boolean => platformDef(p).oauth !== 'form'
/** Route OAuth : /api/cm/{p}/oauth/{step} (Meta) ou /api/{p}/oauth/{step}. Le corps reste celui de chaque projet
 *  ('own' ajoute app:'cm'). Une plateforme sans OAuth n'a pas de route : l'appeler est une erreur du front. */
export function oauthPath(p: Platform, step: 'start' | 'exchange'): string {
  const { oauth } = platformDef(p)
  if (oauth === 'form') throw new Error(`${p} : pas de connexion OAuth`)
  return oauth === 'meta' ? `/api/cm/${p}/oauth/${step}` : `/api/${p}/oauth/${step}`
}

/** Lien d'un commentaire chez sa plateforme (ouvre l'app si elle est installée : liens universels). YouTube : la
 *  vidéo avec le commentaire en tête (`lc=`) ; ailleurs (Instagram, Threads, Facebook, TikTok), pas de lien public
 *  vers un commentaire : celui de la publication. null sans lien connu. */
export function commentUrl(c: { platform: string; media_id?: string | null; external_id?: string | null; video_url?: string | null }): string | null {
  if (c.platform === 'youtube' && c.media_id && c.external_id) {
    return `https://www.youtube.com/watch?v=${encodeURIComponent(c.media_id)}&lc=${encodeURIComponent(c.external_id)}`
  }
  return c.video_url || null
}

/** Longueur d'un texte comptée par Threads, même règle que l'API : un caractère au-delà de U+FFFF compte 4 (sa
 *  longueur en UTF-8), un symbole de U+2600 à U+27BF compte 3, tout autre caractère compte 1. Parcours par point de
 *  code : une séquence d'emojis jointe (ZWJ) ou suivie d'un sélecteur de variante compte chacun de ses points. */
export function threadsLength(text: string): number {
  let n = 0
  for (const ch of text || '') {
    const c = ch.codePointAt(0) ?? 0
    n += c > 0xffff ? 4 : c >= 0x2600 && c <= 0x27bf ? 3 : 1
  }
  return n
}
