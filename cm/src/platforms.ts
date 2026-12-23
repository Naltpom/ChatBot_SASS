// Registre des plateformes du SITE : une entrée par plateforme du registre commun (src/core/socle/platforms.ts, copie de
// shared/cm-core/socle/platforms.ts), avec ce qui est propre au site : couleur (variable CSS de styles.css), logo, motif
// du lien publié à la main, textes de connexion et de nouvelles permissions, fiche du compte, planning, messages.
// Les textes sont des fonctions qui appellent t() : clés françaises existantes, traduites à l'affichage (et vues
// par `npm run i18n:check`).
// Le reste du site LIT ce registre (et les capacités du registre commun) : pas de `platform === 'x'` ailleurs.
// Le Composer a son propre registre, src/composer/platforms.ts (une entrée par plateforme : réglages, panneau
// d'options, problèmes, récapitulatif) : séparé pour ne charger ses panneaux qu'avec les pages qui publient, car ce
// registre-ci est lu partout (logos du menu, cloche, page d'accueil pré-rendue).
//
// Ajouter une plateforme au site : une entrée dans shared/cm-core/socle/platforms.ts (puis `node shared/sync.mjs`), une
// ici, une dans src/composer/platforms.ts, et sa couleur dans styles.css (variable --{id} claire et sombre, .dot-{id}).
//
// Même forme que le registre de l'app (mobile/src/lib/platforms.ts, APP_PLATFORMS) : color, logo, publishedLink
// (variante du projet seulement), connectHint / unavailable / reconnectHint / hideHintWhenFirst, kindLabel,
// upgrade { title, short, line, text }, statsPending, replyInApp, drafts, dm, sheet { ownLabel, diffs, edit,
// manualTexts } ; mêmes accès : cmPlatform(p) (≈ appPlatform), publishedLinkOf, et du registre commun can,
// isPlatformWith, platformOfKey. Différences propres au site : textes en fonctions qui appellent t() (l'app garde les
// clés et traduit à l'écran), textes de retour de connexion (connectTitle…), SheetPublication et dm.Closed
// (composants légers ici ; l'app les met dans lib/platforms-ui.tsx, car ce fichier-là tourne sous Node).
import type { ComponentType } from 'react'
import type { Account, Config } from './lib/api'
import { t } from './lib/i18n'
import { isPlatform, platformDef, type Platform } from './core/socle/platforms.ts'
import { EPISODE_TYPE_LABEL, TITLE_MAX, type EpisodeType } from './core/apps/content/composer/podcast.ts'
import { threadsKindDetails } from './core/apps/content/composer/threads-kinds.ts'
import { num } from './lib/format'
import {
  facebookLogo, FacebookDmClosed, instagramLogo, InstagramDmClosed, linkedinLogo, podcastLogo, threadsLogo, tiktokLogo, TikTokSheetPublication, youtubeLogo,
  YouTubeSheetPublication, type DmClosedProps, type DrawLogo, type SheetPublicationProps,
} from './platform-parts'

// Registre commun, repris ici (sauf PLATFORMS, qui dans api.ts désigne la liste des identifiants : PLATFORM_IDS).
export {
  ACCOUNT_KEY_RE, can, commentUrl, configEnabled, isPlatform, isPlatformWith, oauthPath, platformDef, PLATFORM_IDS, platformOfKey, platformsWhere,
  type Capability, type ConfigFlag, type Platform, type PlatformDef, type PlatformWith, type PostKind, type ProfileRef, type TextKey,
} from './core/socle/platforms.ts'

/** Options d'une cible telles que l'API les rend (planning). */
type TargetOptions = Record<string, unknown>

export interface CmPlatform {
  /** Couleur des courbes, barres et points : variable CSS (claire / sombre dans styles.css). */
  color: string
  /** Dessin du logo (PlatformLogo.tsx). */
  logo: DrawLogo
  /** Lien d'une publication faite à la main, quand celui du registre commun ne convient pas au site (Facebook) :
   *  motif attendu, exemple affiché (manual.ts, via publishedLinkOf). */
  publishedLink?: { pattern: RegExp; example: string }

  // Connexion (page Comptes, retours de connexion)
  /** Aide sous le bouton de connexion. */
  connectHint: () => string
  /** Connexion fermée par /config. */
  unavailable: () => string
  /** L'aide accompagne aussi la reconnexion en lot (file de comptes). */
  reconnectHint?: boolean
  /** Premier compte (liste vide) et connexion ouverte : pas d'aide sous le bouton. */
  hideHintWhenFirst?: boolean
  /** Titre de la page de retour de connexion (sinon « Connexion {plateforme} »). */
  connectTitle?: () => string
  /** Nom de ce qu'on connecte au retour d'un parcours (sinon le nom de la plateforme). */
  connectName?: () => string
  /** Plusieurs comptes connectés d'un coup (sinon « Compte {plateforme} connecté. »). */
  manyConnected?: (n: number, inGroup: boolean) => string

  /** Nouvelles permissions à accepter (missing_scopes) : titre dans « À faire » de la cloche, fin de son texte,
   *  ligne « À traiter » de la page Comptes, explication (fenêtre de reconnexion, fiche du compte). */
  upgrade: { title: () => string; short: () => string; line: () => string; text: () => string }

  // Fiche du compte
  /** Type de compte affiché à la place du nom de la plateforme (« Page Facebook »). */
  kindLabel?: () => string
  /** Note sous l'état quand les chiffres attendent une validation de la plateforme. */
  statsPending?: (config: Config | null) => string | null
  /** Section « Publication » de la fiche. */
  SheetPublication?: ComponentType<SheetPublicationProps>

  // Nouvelle publication, parcours
  /** Après le nom de la plateforme dans le choix des comptes (« · Reel »). */
  pickerDetail: (a: Account) => string
  /** Nom dans les limites de vidéo du parcours « discussion » (non traduit). */
  limitName: string

  // Commentaires et messages
  /** Pas de commentaires par l'API : lien vers la vidéo pour répondre dans l'app. */
  replyInApp?: () => string
  /** Brouillons à terminer dans l'app de la plateforme (capacité `inboxDrafts` du registre commun) : « À faire » de
   *  la cloche. */
  drafts?: { title: (n: number) => string; text: () => string }
  /** Messages privés (capacité `dm` du registre commun) : interlocuteur affiché en @pseudo, note hors délai. */
  dm?: { at: boolean; Closed: ComponentType<DmClosedProps> }

  /** Planning : fenêtre d'une publication. */
  sheet: {
    /** Libellé du texte propre de la cible (clé `textKey` du registre commun). */
    ownLabel: () => string
    /** Réglages propres qui diffèrent du commun, après le texte : [libellé, valeur]. */
    diffs: (o: TargetOptions, status: string) => [string, string][]
    /** Modification d'une cible planifiée (clé `editKey`) : libellé, champ d'une ligne (input) ou non, texte figé. */
    edit: { label: () => string; input?: { maxLength: number }; locked?: (o: TargetOptions) => boolean }
    /** Publier soi-même : textes à copier, si la règle commune (texte propre, sinon légende, sinon commun) ne suffit pas. */
    manualTexts?: (o: TargetOptions, common: string) => [string, string][]
  }
}

const label = (p: Platform) => platformDef(p).label
const legende = () => t('Légende')
const genericUpgradeLine = () => t('Nouvelles permissions : lire et répondre aux commentaires et messages depuis Chapote.')
const genericUpgradeShort = () => t('commentaires et messages depuis Chapote')
const genericUpgradeTitle = (p: Platform) => () => t('{platform} : nouvelles permissions', { platform: label(p) })
const instagramUpgradeText = () => t('Instagram peut maintenant donner à Chapote l’accès aux commentaires et aux messages de ce compte. Reconnectez-le et acceptez les nouvelles permissions : rien d’autre ne change.')
const metaUpgradeText = (p: Platform) => () => t('{platform} demande de nouvelles permissions pour ce compte (publication, commentaires, statistiques ou messages). Reconnectez-le et acceptez-les : rien d’autre ne change.', { platform: label(p) })
const moduleOff = () => t('Module indisponible')
const linkRow = (o: TargetOptions): [string, string][] => (o.link ? [[t('Lien'), String(o.link)]] : [])
/** Sondage, texte long ou fil de posts Threads : choix, extrait et longueur, nombre de suites. */
function threadsKindRows(o: TargetOptions): [string, string][] {
  const d = threadsKindDetails(o)
  const out: [string, string][] = []
  if (d.choices) out.push([t('Choix du sondage'), d.choices.map((c, i) => `${i + 1}. ${c}`).join(' · ')])
  if (d.longText) {
    if (d.longText.excerpt) out.push([t('Texte long'), d.longText.excerpt])
    out.push([t('Longueur du texte long'), `${num(d.longText.length)} / ${num(d.longText.max)}`])
  }
  if (d.suites !== undefined) out.push([t('Suites du fil'), num(d.suites)])
  return out
}
const genericUpgrade = (p: Platform) => ({ title: genericUpgradeTitle(p), line: genericUpgradeLine, short: genericUpgradeShort })

export const CM_PLATFORMS: Record<Platform, CmPlatform> = {
  tiktok: {
    color: 'var(--tiktok)', logo: tiktokLogo,
    connectHint: () => t('Pour connecter un autre compte, connectez-vous d’abord à ce compte sur tiktok.com dans ce navigateur.'),
    unavailable: moduleOff, reconnectHint: true, hideHintWhenFirst: true,
    upgrade: { ...genericUpgrade('tiktok'), line: () => t('Nouvelles permissions : profil et statistiques du compte.'), short: () => t('profil et statistiques du compte'),
      text: () => t('TikTok peut maintenant donner à Chapote le profil et les statistiques de ce compte. Reconnectez-le et acceptez les nouvelles permissions : rien d’autre ne change.') },
    statsPending: config => (config && !config.tiktok_stats
      ? t("Statistiques TikTok : elles s'afficheront après la validation de l'accès aux chiffres par TikTok, puis une reconnexion des comptes.") : null),
    SheetPublication: TikTokSheetPublication,
    pickerDetail: () => '', limitName: 'TikTok',
    replyInApp: () => t('Répondre dans TikTok'),
    drafts: {
      title: n => (n > 1 ? t('{n} vidéos à terminer dans TikTok', { n }) : t('1 vidéo à terminer dans TikTok')),
      text: () => t('Elles attendent dans votre boîte TikTok : ouvrez TikTok pour les publier.'),
    },
    sheet: {
      ownLabel: legende,
      diffs: (o, status) => [
        ...(o.mode === 'draft' && status !== 'INBOX' ? [[t('Envoi'), t('Brouillon dans l’app TikTok')] as [string, string]] : []),
        ...(o.mode !== 'draft' && o.cover_image ? [[t('Miniature'), t('image importée, ajoutée à la fin de la vidéo')] as [string, string]] : []),
      ],
      // Brouillon : le texte s'écrit dans l'app TikTok.
      edit: { label: legende, locked: o => o.mode === 'draft' },
    },
  },
  youtube: {
    color: 'var(--youtube)', logo: youtubeLogo,
    connectHint: () => t("Pour une chaîne de marque, choisissez-la sur l'écran Google qui s'ouvre."),
    unavailable: moduleOff,
    upgrade: {
      title: () => t('YouTube : nouvelle permission'),
      short: () => t('commentaires depuis Chapote'),
      line: () => t('Nouvelle permission : lire et répondre aux commentaires YouTube depuis Chapote.'),
      text: () => t('Google peut maintenant donner à Chapote l’accès aux commentaires de cette chaîne. Reconnectez-la et acceptez la nouvelle permission : rien d’autre ne change.'),
    },
    SheetPublication: YouTubeSheetPublication,
    // Short ou vidéo longue selon la durée, inconnue au choix des comptes.
    pickerDetail: () => '', limitName: 'YouTube Shorts',
    sheet: {
      ownLabel: () => t('Description'),
      diffs: o => {
        const out: [string, string][] = []
        if (o.title) out.push([t('Titre YouTube'), String(o.title)])
        if (Array.isArray(o.tags) && o.tags.length) out.push([t('Tags'), o.tags.join(', ')])
        if (o.privacy_status) out.push([t('Visibilité'), `${o.privacy_status === 'public' ? t('Publique') : o.privacy_status === 'unlisted' ? t('Non répertoriée') : t('Privée')}${o.made_for_kids ? ` · ${t('pour enfants')}` : ''}`])
        return out
      },
      edit: { label: () => t('Titre YouTube'), input: { maxLength: 100 } },
      // Titre et description à part (pas de hashtags ajoutés).
      manualTexts: (o, common) => {
        const out: [string, string][] = []
        if (o.title) out.push(['Titre YouTube', String(o.title)])
        const d = String(o.description || common || '').trim()
        if (d) out.push(['Description', d])
        return out
      },
    },
  },
  instagram: {
    color: 'var(--instagram)', logo: instagramLogo,
    connectHint: () => t('Compte professionnel (Créateur ou Entreprise) seulement.'),
    unavailable: () => t('Connexion officielle bientôt (validation Meta)'),
    upgrade: { title: () => t('Instagram : nouvelles permissions'), short: genericUpgradeShort, line: genericUpgradeLine, text: instagramUpgradeText },
    pickerDetail: a => ` · Reel${a.mode === 'routine' ? ' · routine' : ''}`, limitName: 'Instagram Reels',
    dm: { at: true, Closed: InstagramDmClosed },
    sheet: {
      ownLabel: legende,
      diffs: o => {
        const out: [string, string][] = []
        if (o.trial) out.push([t('Reel d’essai'), o.trial === 'manual' ? t('Montré d’abord à des non-abonnés ; vous choisissez la version à garder dans Instagram.') : t('Montré d’abord à des non-abonnés ; Instagram garde automatiquement la version qui marche le mieux.')])
        if (Array.isArray(o.collaborators) && o.collaborators.length) out.push([t('Collaborateurs'), o.collaborators.map((c: string) => `@${c}`).join(', ')])
        return out
      },
      edit: { label: legende },
    },
  },
  threads: {
    color: 'var(--threads)', logo: threadsLogo,
    connectHint: () => t('Votre profil Threads : la connexion se fait chez Threads, puis vous revenez ici.'),
    unavailable: moduleOff,
    upgrade: { ...genericUpgrade('threads'), text: metaUpgradeText('threads') },
    pickerDetail: () => '', limitName: 'Threads',
    sheet: {
      ownLabel: legende,
      diffs: o => [...threadsKindRows(o), ...(o.topic_tag ? [[t('Sujet'), String(o.topic_tag)] as [string, string]] : []), ...linkRow(o)],
      edit: { label: legende },
    },
  },
  facebook: {
    color: 'var(--facebook)', logo: facebookLogo,
    // Variante du site (l'app a la sienne) : voir shared/cm-core/platforms.ts.
    publishedLink: { pattern: /^https:\/\/((www|m|web)\.)?(facebook\.com|fb\.watch)\//i, example: 'https://www.facebook.com/…' },
    connectHint: () => t('Vous choisissez ensuite les Pages à connecter (il faut pouvoir y publier).'),
    unavailable: moduleOff,
    connectTitle: () => t('Connexion des Pages Facebook'), connectName: () => t('Pages Facebook'),
    manyConnected: (n, inGroup) => (inGroup ? t('{n} Pages Facebook connectées et ajoutées au groupe.', { n }) : t('{n} Pages Facebook connectées.', { n })),
    upgrade: { ...genericUpgrade('facebook'), text: metaUpgradeText('facebook') },
    kindLabel: () => t('Page Facebook'),
    pickerDetail: () => ` · ${t('Page')}`, limitName: 'Facebook',
    dm: { at: false, Closed: FacebookDmClosed },
    sheet: {
      ownLabel: legende,
      diffs: o => [...linkRow(o), ...(o.format && o.format !== 'auto' ? [[t('Format'), o.format === 'reel' ? t('Reel') : t('Vidéo classique')] as [string, string]] : [])],
      edit: { label: legende },
    },
  },
  podcast: {
    color: 'var(--podcast)', logo: podcastLogo,
    connectHint: () => t('Une émission dont cm sert le flux RSS, à inscrire une fois sur Spotify, Apple Podcasts, Deezer, Amazon Music et YouTube.'),
    unavailable: moduleOff,
    // Une émission n'a pas de permissions à accepter : textes génériques, jamais montrés.
    upgrade: { ...genericUpgrade('podcast'), text: metaUpgradeText('podcast') },
    kindLabel: () => t('Émission de podcast'),
    pickerDetail: () => ` · ${t('Épisode')}`, limitName: 'Podcast',
    sheet: {
      ownLabel: () => t('Description de l’épisode'),
      diffs: o => {
        const out: [string, string][] = []
        if (o.title) out.push([t('Titre de l’épisode'), String(o.title)])
        if (o.episode_number) out.push([t('N° d’épisode'), String(o.episode_number)])
        if (o.season_number) out.push([t('Saison'), String(o.season_number)])
        if (o.episode_type && o.episode_type !== 'full') out.push([t('Type d’épisode'), t(EPISODE_TYPE_LABEL[o.episode_type as EpisodeType] ?? String(o.episode_type))])
        if (typeof o.explicit === 'boolean') out.push([t('Contenu explicite'), o.explicit ? t('oui') : t('non')])
        return out
      },
      edit: { label: () => t('Titre de l’épisode'), input: { maxLength: TITLE_MAX } },
    },
  },
  linkedin: {
    color: 'var(--linkedin)', logo: linkedinLogo,
    connectHint: () => t('Votre profil LinkedIn personnel : la connexion se fait chez LinkedIn, puis vous revenez ici.'),
    unavailable: moduleOff,
    upgrade: {
      title: genericUpgradeTitle('linkedin'), short: () => t('publication depuis Chapote'),
      line: () => t('Nouvelle permission : publier sur ce profil LinkedIn depuis Chapote.'),
      text: () => t('LinkedIn demande une nouvelle permission pour ce profil (publication). Reconnectez-le et acceptez-la : rien d’autre ne change.'),
    },
    kindLabel: () => t('Profil LinkedIn'),
    statsPending: () => t('Statistiques : LinkedIn ne les donne pas pour un profil personnel.'),
    pickerDetail: () => '', limitName: 'LinkedIn',
    sheet: {
      ownLabel: () => t('Texte'),
      diffs: o => [
        ...(o.visibility === 'CONNECTIONS' ? [[t('Visible par'), t('Vos relations')] as [string, string]] : []),
        ...(o.alt_text ? [[t('Texte alternatif'), String(o.alt_text)] as [string, string]] : []),
      ],
      edit: { label: () => t('Texte LinkedIn') },
    },
  },
}

/** Entrée du site d'une plateforme (undefined pour une valeur inconnue venue de l'API). Une plateforme reçue de
 *  l'API (compte, commentaire) passe par cmPlatform / upgradeOf / can(p, cap, repli), jamais CM_PLATFORMS[p]. */
export const cmPlatform = (p: string | null | undefined): CmPlatform | undefined => (isPlatform(p) ? CM_PLATFORMS[p] : undefined)

/** Textes des nouvelles permissions d'une plateforme reçue de l'API. Valeur inconnue : mêmes replis que l'ancien
 *  code (titre générique sans nom, texte d'Instagram), comme upgradeOf de l'app. */
export const upgradeOf = (p: string | null | undefined): CmPlatform['upgrade'] => cmPlatform(p)?.upgrade ?? {
  title: () => t('{platform} : nouvelles permissions', { platform: undefined }),
  short: genericUpgradeShort, line: genericUpgradeLine, text: instagramUpgradeText,
}


/** Lien d'une publication faite à la main : variante du site, sinon celle du registre commun. */
export const publishedLinkOf = (p: string | null | undefined): { pattern: RegExp; example: string } | undefined =>
  (isPlatform(p) ? CM_PLATFORMS[p].publishedLink ?? platformDef(p).publishedLink : undefined)
