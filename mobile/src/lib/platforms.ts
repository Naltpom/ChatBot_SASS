// Registre des plateformes de l'app : ce qui est propre à l'app pour chaque plateforme (couleurs du thème, logo,
// textes de connexion et de mise à niveau, messages privés, fiche de publication…). Les règles du Composer
// (réglages, options de l'API, problèmes, récapitulatif) sont communes avec le site : src/core/composer.ts.
// Ce qui est commun avec le site (ordre, nom, routes, capacités, liens de profil) vient du registre partagé
// (src/core/platforms.ts, copie de shared/cm-core/platforms.ts), ré-exporté ici.
//
// Ajouter une plateforme dans l'app : une entrée dans le registre partagé (shared/cm-core/platforms.ts), une entrée
// dans APP_PLATFORMS ci-dessous (TypeScript refuse une plateforme oubliée) et une entrée dans PLATFORM_UI
// (lib/platforms-ui.tsx : panneau d'options du Composer, mentions, carte de la fiche du compte).
// L'ordre d'affichage est toujours celui du registre partagé (PLATFORM_IDS), jamais celui des clés ci-dessous.
//
// Même forme que le registre du site (cm/src/platforms.ts, CM_PLATFORMS) : color, logo, publishedLink (variante du
// projet seulement), connectHint / unavailable / reconnectHint / hideHintWhenFirst, kindLabel, upgrade { title, short,
// line, text }, statsPending, replyInApp, drafts, dm, sheet { ownLabel, diffs, edit, manualTexts } ; mêmes accès :
// appPlatform(p) (≈ cmPlatform), publishedLinkOf, et du registre partagé can, isPlatformWith, platformOfKey.
// Différences propres à l'app : textes en clés (traduits à l'écran ; ceux du site sont des fonctions qui appellent t()),
// logo en données ici, composants dans lib/platforms-ui.tsx (ce fichier tourne sous Node).
//
// Fichier PUR (testé avec Node, importé par features/*/logic.ts et planning/sheet.ts) :
// pas de React Native ni de traduction ici. Les textes sont des clés françaises, traduites par l'écran (t()).
import type { Config } from './api'
import { THREADS_REPLY_LABEL, YT_PRIVACY } from '../core/composer.ts'
import { PLATFORM_IDS, isPlatform, platformDef, platformsWhere, type Platform } from '../core/platforms.ts'

export * from '../core/platforms.ts'

// ——— Fiche d'une publication planifiée : libellés propres à l'app ———

/** Facebook : format d'une vidéo déjà planifiée (fiche de publication ; plus court que FB_FORMAT_LABEL du Composer). */
export const FACEBOOK_FORMAT: Record<string, string> = { auto: 'Automatique', reel: 'Reel', video: 'Vidéo classique' }
/** Visibilité YouTube d'une publication déjà planifiée (fiche de publication) : mêmes libellés que le Composer (YT_PRIVACY). */
const YT_PRIVACY_SHEET: Record<string, string> = Object.fromEntries(YT_PRIVACY)
/** Options d'une cible telles que l'API les rend (publication planifiée). */
type ApiOptions = Record<string, any>   // eslint-disable-line @typescript-eslint/no-explicit-any
type Row = [string, string]

/** Logo 24×24 décrit en données (rendu par ui/PlatformLogo.tsx avec react-native-svg), dans l'ordre de dessin. */
export interface LogoArt {
  gradient?: { id: string; cx: string; cy: string; r: string; stops: [string, string][] }
  parts: ['rect' | 'circle' | 'path', Record<string, string>][]
}

export interface AppPlatform {
  /** Couleur de la plateforme dans le thème (c.tiktok…), clair et sombre (≠ teintes du site). */
  color: { light: string; dark: string }
  logo: LogoArt
  /** Lien d'une publication faite à la main, quand celui du registre partagé ne convient pas à l'app (Facebook). */
  publishedLink?: { pattern: RegExp; example: string }

  // Connexion (clés i18n)
  /** Astuce sous la plateforme dans le choix « Connecter un compte ». */
  connectHint: string
  /** Astuce masquée à la toute première connexion (écran vide). */
  hideHintWhenFirst: boolean
  /** Astuce aussi montrée pendant la reconnexion en lot. */
  reconnectHint: boolean
  /** Module éteint par le serveur. */
  unavailable: string
  /** Le retour OAuth s'ouvre dans l'app (lien Android /<plateforme>/callback). Garder cohérent avec les intent
   *  filters de mobile/app.json, qui ne sont pas générés. */
  appCallback: boolean
  /** Ce qu'est le compte quand le nom de la plateforme ne suffit pas (« Page Facebook »). */
  kindLabel: string | null
  /** Nouvelles permissions à accepter (missing_scopes) : titre de la carte d'activité (avec {platform}), son texte
   *  court, la ligne « À traiter » de l'écran Comptes et le texte de la fiche du compte. */
  upgrade: { title: string; short: string; line: string; text: string }
  /** Note sous l'état du compte (fiche) d'après /config (TikTok : chiffres pas encore ouverts). */
  statsPending?: (config: Config) => string | null
  /** Action principale d'un commentaire quand l'API ne permet pas d'y répondre : ouvrir la vidéo dans l'app. */
  replyInApp?: string
  /** Brouillons à terminer dans l'app de la plateforme (capacité `inboxDrafts` du registre partagé) : libellé du
   *  filtre et des événements de l'écran Activité. */
  drafts?: { label: string }

  /** Messages privés (plateformes `dm` du registre partagé). */
  dm?: {
    /** Interlocuteur : nom affiché ('name', Messenger) ou @pseudo ('at'). */
    handle: 'name' | 'at'
    /** Fenêtre de réponse de 24 h dépassée. */
    windowText: string
    /** Écrire depuis l'app de la plateforme. */
    app?: { label: string; url: (who: string) => string }
    /** Libellé du choix de compte quand tous les comptes de messages sont de cette plateforme. */
    accountsLabel?: string
  }
  /** Vignette paysage (fiche vidéo). */
  landscape?: (v: { duration_sec?: number | null }) => boolean

  /** Fiche d'une publication planifiée. */
  sheet: {
    /** Libellé du texte propre (textKey du registre partagé) quand il diffère du texte commun. */
    ownLabel: string
    /** Lignes propres à la plateforme, après le texte propre. */
    diffs: (o: ApiOptions, item: { status?: string }) => Row[]
    /** Texte modifiable (editKey du registre partagé) ; `locked` : il ne se modifie pas (brouillon TikTok). */
    edit: { label: string; max: number; multiline: boolean; locked?: (o: ApiOptions) => boolean }
    /** Textes à copier pour publier soi-même. */
    manualTexts: (o: ApiOptions, common: string, withTags: (s: string) => string) => Row[]
  }
}

// ——— Textes partagés par plusieurs entrées ———

const META_UNAVAILABLE = 'Connexion officielle bientôt (validation Meta)'
const MODULE_UNAVAILABLE = 'Module indisponible'
const UPGRADE = {
  title: '{platform} : nouvelles permissions', short: 'commentaires et messages depuis Chapote',
  line: 'Nouvelles permissions : lire et répondre aux commentaires et messages depuis Chapote.',
}
/** Fiche du compte, réseau sans texte propre (Threads ; TikTok n'a jamais de permission à ajouter, même repli). */
const THREADS_UPGRADE_TEXT = 'Threads demande de nouvelles permissions pour ce profil (publications ou réponses). Reconnectez-le et acceptez-les : rien d’autre ne change.'

/** Threads et Facebook : texte propre (ou commun) puis lien, à copier. */
const textAndLink = (label: string, key: 'text' | 'description') => (o: ApiOptions, common: string, withTags: (s: string) => string): Row[] => {
  const own = String(o[key] || common || '').trim()
  const out: Row[] = own ? [[label, withTags(own)]] : []
  if (o.link) out.push(['Lien', String(o.link)])
  return out
}

/** Note de musique du logo TikTok (dessinée trois fois, décalée). */
const TIKTOK_NOTE = 'M13.4 5.5h2.2c.2 1.6 1.3 2.8 2.9 3v2.2c-1.1 0-2.1-.3-2.9-.9v4.7a4 4 0 1 1-4-4v2.2a1.8 1.8 0 1 0 1.8 1.8z'

// ——— Le registre ———

export const APP_PLATFORMS: Record<Platform, AppPlatform> = {
  tiktok: {
    color: { light: '#1d1d1f', dark: '#f5f5f7' },
    logo: {
      parts: [
        ['rect', { x: '1.5', y: '1.5', width: '21', height: '21', rx: '6', fill: '#111' }],
        ['path', { d: TIKTOK_NOTE, fill: '#25F4EE', transform: 'translate(-.6 -.5)' }],
        ['path', { d: TIKTOK_NOTE, fill: '#FE2C55', transform: 'translate(.6 .5)' }],
        ['path', { d: TIKTOK_NOTE, fill: '#fff' }],
      ],
    },
    connectHint: 'Pour connecter un autre compte, connectez-vous d’abord à ce compte sur tiktok.com dans le navigateur du téléphone.',
    hideHintWhenFirst: true, reconnectHint: true, unavailable: MODULE_UNAVAILABLE, appCallback: true, kindLabel: null,
    upgrade: { ...UPGRADE, text: THREADS_UPGRADE_TEXT },
    statsPending: config => (config.tiktok_stats ? null
      : 'Statistiques TikTok : elles s’afficheront après la validation de l’accès aux chiffres par TikTok, puis une reconnexion des comptes.'),
    replyInApp: 'Répondre dans TikTok',
    drafts: { label: 'À terminer dans TikTok' },
    sheet: {
      ownLabel: 'Légende',
      diffs: (o, item) => (o.mode === 'draft' && item.status !== 'INBOX' ? [['Envoi', 'Brouillon dans l’app TikTok']] : []),
      edit: { label: 'Légende', max: 2200, multiline: true, locked: o => o.mode === 'draft' },
      manualTexts: (o, common, withTags) => { const own = String((o.title || o.caption) || common || '').trim(); return own ? [['Légende', withTags(own)]] : [] },
    },
  },

  youtube: {
    color: { light: '#ff0033', dark: '#ff4d6a' },
    logo: {
      parts: [
        ['rect', { x: '1', y: '4.5', width: '22', height: '15', rx: '4.5', fill: '#FF0033' }],
        ['path', { d: 'M10 8.6v6.8l5.8-3.4z', fill: '#fff' }],
      ],
    },
    connectHint: 'Pour une chaîne de marque, choisissez-la sur l’écran Google qui s’ouvre.',
    hideHintWhenFirst: false, reconnectHint: false, unavailable: MODULE_UNAVAILABLE, appCallback: true, kindLabel: null,
    upgrade: {
      title: 'YouTube : nouvelle permission', short: 'commentaires depuis Chapote',
      line: 'Nouvelle permission : lire et répondre aux commentaires YouTube depuis Chapote.',
      text: 'Google peut maintenant donner à Chapote l’accès aux commentaires de cette chaîne. Reconnectez-la et acceptez la nouvelle permission : rien d’autre ne change.',
    },
    // Au-delà de 3 minutes : une vidéo classique (paysage), pas un Short.
    landscape: v => (v.duration_sec || 0) > 180,
    sheet: {
      ownLabel: 'Description',
      diffs: o => [
        ...(o.title ? [['Titre YouTube', String(o.title)] as Row] : []),
        ...(Array.isArray(o.tags) && o.tags.length ? [['Mots-clés', o.tags.join(', ')] as Row] : []),
        ...(o.privacy_status ? [['Visibilité', `${YT_PRIVACY_SHEET[o.privacy_status] || 'Privée'}${o.made_for_kids ? ' · pour enfants' : ''}`] as Row] : []),
      ],
      edit: { label: 'Titre YouTube', max: 100, multiline: false },
      manualTexts: (o, common) => {
        const out: Row[] = []
        if (o.title) out.push(['Titre YouTube', String(o.title)])
        const d = String(o.description || common || '').trim()
        if (d) out.push(['Description', d])
        return out
      },
    },
  },

  instagram: {
    color: { light: '#c13584', dark: '#e1306c' },
    logo: {
      gradient: { id: 'ig', cx: '30%', cy: '107%', r: '150%', stops: [['0', '#FFD776'], ['.1', '#FFD776'], ['.5', '#F3425F'], ['1', '#9F31E3']] },
      parts: [
        ['rect', { x: '1.5', y: '1.5', width: '21', height: '21', rx: '6', fill: 'url(#ig)' }],
        ['rect', { x: '6', y: '6', width: '12', height: '12', rx: '3.6', fill: 'none', stroke: '#fff', strokeWidth: '1.8' }],
        ['circle', { cx: '12', cy: '12', r: '2.9', fill: 'none', stroke: '#fff', strokeWidth: '1.8' }],
        ['circle', { cx: '15.9', cy: '8.1', r: '1', fill: '#fff' }],
      ],
    },
    connectHint: 'Compte professionnel (Créateur ou Entreprise) seulement.',
    hideHintWhenFirst: false, reconnectHint: false, unavailable: META_UNAVAILABLE, appCallback: true, kindLabel: null,
    upgrade: { ...UPGRADE, text: 'Instagram peut maintenant donner à Chapote l’accès aux commentaires et aux messages de ce compte. Reconnectez-le et acceptez les nouvelles permissions : rien d’autre ne change.' },
    dm: {
      handle: 'at', windowText: 'Instagram n’autorise une réponse que dans les 24 h qui suivent le dernier message de la personne.',
      app: { label: 'Écrire depuis Instagram', url: who => `https://ig.me/m/${who}` }, accountsLabel: 'Compte Instagram',
    },
    sheet: {
      ownLabel: 'Légende',
      diffs: o => [
        ...(Array.isArray(o.collaborators) && o.collaborators.length ? [['Collaborateurs', o.collaborators.map((c: string) => `@${c}`).join(', ')] as Row] : []),
        ...(o.trial ? [['Reel d’essai', o.trial === 'manual'
          ? 'Montré d’abord à des non-abonnés ; vous choisissez la version à garder dans Instagram.'
          : 'Montré d’abord à des non-abonnés ; Instagram garde automatiquement la version qui marche le mieux.'] as Row] : []),
        ...(o.share_to_feed === false ? [['Fil', 'Reel seulement (pas dans le fil)'] as Row] : []),
      ],
      edit: { label: 'Légende', max: 2200, multiline: true },
      manualTexts: (o, common, withTags) => { const own = String(o.caption || common || '').trim(); return own ? [['Légende', withTags(own)]] : [] },
    },
  },

  threads: {
    color: { light: '#000000', dark: '#e5e5ea' },
    logo: {
      parts: [
        ['rect', { x: '1.5', y: '1.5', width: '21', height: '21', rx: '6', fill: '#000' }],
        ['path', { d: 'M15.6 11.4c-.1 0-.2-.1-.3-.1-.2-2.6-1.6-4.1-4-4.1-1.4 0-2.6.6-3.3 1.7l1.3.9c.5-.8 1.3-1 2-1 .8 0 1.5.3 1.9.8.3.4.5.9.6 1.5-.7-.1-1.4-.2-2.2-.1-2.2.1-3.6 1.4-3.5 3.2.1.9.5 1.7 1.3 2.2.7.4 1.5.6 2.4.6 1.2-.1 2.1-.5 2.8-1.3.5-.6.8-1.4.9-2.4.6.3 1 .8 1.2 1.3.4.9.4 2.4-.8 3.6-1.1 1.1-2.4 1.5-4.4 1.6-2.2 0-3.8-.7-4.9-2.1-1-1.3-1.5-3.1-1.5-5.4s.5-4.1 1.5-5.4c1.1-1.4 2.8-2.1 4.9-2.1 2.2 0 3.9.7 5 2.1.6.7 1 1.5 1.2 2.5l1.6-.4c-.3-1.2-.8-2.2-1.5-3.1-1.4-1.8-3.5-2.7-6.2-2.7-2.7 0-4.8.9-6.2 2.7C4.6 7.3 4 9.4 4 12s.6 4.7 1.9 6.3c1.4 1.8 3.5 2.7 6.2 2.7 2.4 0 4.1-.6 5.5-2 1.8-1.8 1.8-4.1 1.2-5.5-.4-1-1.3-1.8-2.4-2.3zm-4 3.9c-1 .1-2-.4-2-1.3 0-.7.5-1.4 2-1.5h.5c.6 0 1.1.1 1.6.2-.2 2.2-1.2 2.6-2.1 2.6z', fill: '#fff' }],
      ],
    },
    connectHint: 'Le profil Threads connecté dans le navigateur du téléphone.',
    // Retour OAuth terminé par la page web (pas de lien d'app pour Threads).
    hideHintWhenFirst: false, reconnectHint: false, unavailable: META_UNAVAILABLE, appCallback: false, kindLabel: 'Profil Threads',
    upgrade: { ...UPGRADE, text: THREADS_UPGRADE_TEXT },
    sheet: {
      ownLabel: 'Texte',
      diffs: o => [
        ...(o.reply_control && o.reply_control !== 'everyone' ? [['Qui peut répondre', THREADS_REPLY_LABEL[o.reply_control] || String(o.reply_control)] as Row] : []),
        ...(o.topic_tag ? [['Sujet', String(o.topic_tag)] as Row] : []),
        ...(o.crossreshare_to_ig ? [['Story Instagram', o.crossreshare_to_ig_status === 'FAILED' ? 'Échec' : 'Oui'] as Row] : []),
        ...(o.link ? [['Lien', String(o.link)] as Row] : []),
      ],
      edit: { label: 'Texte Threads', max: 500, multiline: true },
      manualTexts: textAndLink('Texte', 'text'),
    },
  },

  facebook: {
    color: { light: '#0866ff', dark: '#4599ff' },
    logo: {
      parts: [
        ['circle', { cx: '12', cy: '12', r: '10.5', fill: '#0866FF' }],
        ['path', { d: 'M13.4 22.4v-7.1h2.4l.4-2.8h-2.8v-1.8c0-.8.3-1.4 1.4-1.4h1.5V6.8c-.3 0-1.2-.1-2.2-.1-2.2 0-3.6 1.3-3.6 3.7v2.1H8.1v2.8h2.4v7.1', fill: '#fff' }],
      ],
    },
    // Variante de l'app (≠ site) : tout chemin non vide, exemple d'un Reel.
    publishedLink: { pattern: /^https:\/\/((www\.|m\.|web\.)?facebook\.com|fb\.watch)\/\S+/i, example: 'https://www.facebook.com/reel/…' },
    connectHint: 'Vous choisissez ensuite les Pages à connecter (rôle qui permet de publier).',
    // Retour OAuth terminé par la page web (choix des Pages).
    hideHintWhenFirst: false, reconnectHint: false, unavailable: META_UNAVAILABLE, appCallback: false, kindLabel: 'Page Facebook',
    upgrade: { ...UPGRADE, text: 'Facebook demande de nouvelles permissions pour cette Page (publications, commentaires ou messages). Reconnectez-la et acceptez-les : rien d’autre ne change.' },
    dm: { handle: 'name', windowText: 'Messenger n’autorise une réponse que dans les 24 h qui suivent le dernier message de la personne.' },
    sheet: {
      ownLabel: 'Description',
      diffs: o => [
        ...(o.title ? [['Titre Facebook', String(o.title)] as Row] : []),
        ...(o.format && o.format !== 'auto' ? [['Format', FACEBOOK_FORMAT[o.format] || String(o.format)] as Row] : []),
        ...(o.link ? [['Lien', String(o.link)] as Row] : []),
      ],
      edit: { label: 'Description Facebook', max: 5000, multiline: true },
      manualTexts: textAndLink('Description', 'description'),
    },
  },
}

// ——— Lecture du registre ———

/** Entrée d'une plateforme reçue du serveur ; undefined si cette version de l'app ne la connaît pas. */
export const appPlatform = (p: string | null | undefined): AppPlatform | undefined =>
  (p && isPlatform(p) ? APP_PLATFORMS[p] : undefined)

// Capacité d'une plateforme reçue du serveur, tolérante aux valeurs inconnues : can(p, cap, unknown) du registre
// partagé (ré-exporté ci-dessus) ; plateforme d'une clé « p:id » : platformOfKey.

/** Libellé (clé i18n) des brouillons à terminer dans l'app de la plateforme (capacité `inboxDrafts` : TikTok seul ;
 *  avec une deuxième, l'écran Activité devra les montrer par plateforme). */
export const draftsLabel = (): string => {
  const p = platformsWhere(d => d.inboxDrafts)[0]
  return (p && APP_PLATFORMS[p].drafts?.label) || ''
}

/** Textes « nouvelles permissions » d'une plateforme ; plateforme inconnue de l'app (serveur plus récent) : ceux
 *  d'avant le registre (dernières branches des anciens `if`). */
export const upgradeOf = (p: string | null | undefined): AppPlatform['upgrade'] => appPlatform(p)?.upgrade ?? { ...UPGRADE, text: THREADS_UPGRADE_TEXT }

/** Lien d'une publication faite à la main : variante de l'app, sinon celle du registre partagé. */
export const publishedLinkOf = (p: string): { pattern: RegExp; example: string } | undefined =>
  (isPlatform(p) ? APP_PLATFORMS[p].publishedLink ?? platformDef(p).publishedLink : undefined)

/** Couleurs du thème (clés c.tiktok…), pour ui/theme.tsx. */
export const platformColors = (mode: 'light' | 'dark') =>
  Object.fromEntries(PLATFORM_IDS.map(p => [p, APP_PLATFORMS[p].color[mode]])) as Record<Platform, string>

/** Plateformes dont le retour OAuth s'ouvre dans l'app, dans l'ordre du registre. */
export const appCallbackPlatforms = (): Platform[] => PLATFORM_IDS.filter(p => APP_PLATFORMS[p].appCallback)
