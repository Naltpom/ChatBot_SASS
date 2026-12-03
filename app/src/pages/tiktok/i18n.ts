// Langue du module TikTok (Espace client) : français par défaut, anglais au choix (bouton FR / EN,
// ?lang=en, mémorisé dans le navigateur). L'anglais reprend MOT POUR MOT les textes obligatoires des
// Content Sharing Guidelines (https://developers.tiktok.com/doc/content-sharing-guidelines), pour la
// vidéo de démonstration envoyée à TikTok et pour les créateurs non francophones.
import { useCallback, useEffect, useState } from 'react'

export type TtLang = 'fr' | 'en'

const KEY = 'chapote.tiktok.lang'
const EVENT = 'chapote-tiktok-lang'

export function initialLang(): TtLang {
  try {
    const q = new URLSearchParams(window.location.search).get('lang')
    if (q === 'en' || q === 'fr') return q
    const s = window.localStorage.getItem(KEY)
    if (s === 'en' || s === 'fr') return s
  } catch { /* stockage indisponible : français */ }
  return 'fr'
}

// Clé = texte français affiché ; valeur = anglais. Un texte absent reste en français.
const EN: Record<string, string> = {
  // Page des comptes
  'TikTok': 'TikTok',
  'Publiez vos vidéos sur vos comptes TikTok, directement ou en brouillon.': 'Post your videos to your TikTok accounts, directly or as drafts.',
  'Se connecter avec TikTok': 'Continue with TikTok',
  'Connecter un compte Sandbox': 'Connect a Sandbox account',
  'Redirection…': 'Redirecting…',
  'Espace :': 'Space:',
  'Espace perso': 'Personal space',
  'Module indisponible': 'Module unavailable',
  "La publication TikTok n'est pas disponible pour le moment.": 'TikTok posting is not available right now.',
  'Erreur': 'Error',
  'Comptes connectés': 'Connected accounts',
  'Chargement…': 'Loading…',
  'Impossible de charger les comptes': 'Could not load accounts',
  'Aucun compte TikTok connecté. Cliquez sur « Se connecter avec TikTok » pour autoriser Chapote à publier sur votre compte.':
    'No TikTok account connected. Click “Continue with TikTok” to allow Chapote to post to your account.',
  'Compte TikTok': 'TikTok account',
  'À reconnecter': 'Reconnect needed',
  'Connecté': 'Connected',
  'Sandbox': 'Sandbox',
  'Autorisations de publication manquantes': 'Posting permissions missing',
  'Reconnecter': 'Reconnect',
  'Publier une vidéo': 'Post a video',
  'Déconnexion…': 'Disconnecting…',
  'Déconnecter': 'Disconnect',
  "L'autorisation TikTok de ce compte a expiré ou a été révoquée : reconnectez-le pour publier.":
    'The TikTok authorization for this account expired or was revoked: reconnect it to post.',
  "Pour connecter un autre compte, connectez-vous d'abord à ce compte sur tiktok.com dans ce navigateur.":
    'To connect another account, first log in to that account on tiktok.com in this browser.',
  'Historique des publications': 'Post history',
  "Impossible de charger l'historique": 'Could not load history',
  "Aucune publication pour l'instant.": 'No posts yet.',
  'Date': 'Date', 'Compte': 'Account', 'Vidéo': 'Video', 'Mode': 'Mode', 'Statut': 'Status',
  'Publication directe': 'Direct post',
  'Brouillon': 'Draft',
  'Voir sur TikTok': 'View on TikTok',
  "Conditions d'utilisation du module TikTok": 'TikTok module Terms of Service',
  'Politique de confidentialité du module TikTok': 'TikTok module Privacy Policy',
  // Profil, statistiques, vidéos (Display API)
  'Profil et statistiques': 'Profile and statistics',
  'Compte vérifié': 'Verified account',
  'Ouvrir le profil TikTok': 'Open TikTok profile',
  'Abonnés': 'Followers',
  'Abonnements': 'Following',
  "J'aime": 'Likes',
  'Vidéos': 'Videos',
  'Vidéos récentes': 'Recent videos',
  'Vues': 'Views',
  'Commentaires': 'Comments',
  'Partages': 'Shares',
  'Aucune vidéo publique sur ce compte.': 'No public videos on this account.',
  'Chargement du profil TikTok…': 'Loading TikTok profile…',
  'Impossible de lire le profil TikTok': 'Could not read the TikTok profile',
  'Rafraîchir': 'Refresh',
  // Composer
  'Publier sur TikTok': 'Post to TikTok',
  '← Comptes': '← Accounts',
  'Impossible de préparer la publication': 'Could not prepare the post',
  'Aucun compte sélectionné.': 'No account selected.',
  'Chargement des informations du compte TikTok…': 'Loading TikTok account information…',
  'Compte TikTok introuvable dans cet espace.': 'TikTok account not found in this space.',
  'Publication sur le compte TikTok': 'Posting to TikTok account',
  'Publication impossible pour le moment': 'Posting is not possible right now',
  'Réessayez plus tard.': 'Please try again later.',
  'Mode de publication': 'Posting mode',
  'Publier directement': 'Post directly',
  'Envoyer en brouillon': 'Send as draft',
  'La vidéo est publiée sur le profil TikTok avec les réglages ci-dessous.': 'The video is posted to the TikTok profile with the settings below.',
  "La vidéo est envoyée dans la boîte de réception TikTok de ce compte. Vous recevrez une notification dans l'app TikTok pour terminer l'édition (légende, son, confidentialité) et la publier vous-même.":
    "The video is sent to this account's TikTok inbox. You'll get a notification in the TikTok app to finish editing (caption, sound, privacy) and post it yourself.",
  'Format non pris en charge : choisissez une vidéo MP4, MOV ou WebM.': 'Unsupported format: choose an MP4, MOV or WebM video.',
  'MP4, MOV ou WebM': 'MP4, MOV or WebM',
  'maximum': 'max',
  'maximum pour ce compte': 'max for this account',
  "Aperçu indisponible dans ce navigateur (codec non pris en charge) : la durée sera vérifiée par Chapote avant l'envoi.":
    'Preview unavailable in this browser (unsupported codec): Chapote will check the duration before sending.',
  'Titre': 'Title',
  'Qui peut voir cette vidéo': 'Who can view this video',
  'Choisir…': 'Select…',
  'Tout le monde': 'Everyone',
  'Amis': 'Friends',
  'Moi uniquement': 'Only me',
  'Interactions': 'Interactions',
  'Autoriser les commentaires': 'Allow Comment',
  'Autoriser les Duos': 'Allow Duet',
  'Autoriser les Collages': 'Allow Stitch',
  'Désactivé dans les paramètres de votre compte TikTok': 'Disabled in your TikTok account settings',
  'Les options grisées sont désactivées dans les paramètres de votre compte TikTok.': 'Greyed-out options are disabled in your TikTok account settings.',
  'Divulgation de contenu commercial': 'Disclose video content',
  "Activez si cette vidéo fait la promotion de vous-même, d'une marque, d'un produit ou d'un service.":
    'Turn on to disclose that this video promotes goods or services in exchange for something of value. Your video could promote yourself, a third party, or both.',
  'Votre marque': 'Your brand',
  'Vous faites la promotion de vous-même ou de votre propre activité.': 'You are promoting yourself or your own business.',
  'Contenu de marque': 'Branded content',
  "Vous faites la promotion d'une autre marque ou d'un tiers.": 'You are promoting another brand or a third party.',
  'En publiant, vous acceptez la': "By posting, you agree to TikTok's",
  'et la': 'and',
  'de TikTok.': '',
  'Publier': 'Post',
  'À compléter :': 'To complete:',
  'une vidéo': 'a video',
  'une vidéo de durée valide': 'a video with a valid duration',
  'le type de contenu commercial': 'the type of commercial content',
  'Envoi de la vidéo…': 'Uploading the video…',
  'Vidéo envoyée': 'Video sent',
  "Ouvrez l'app TikTok : la vidéo vous attend dans votre boîte de réception pour être finalisée et publiée.":
    'Open the TikTok app: the video is waiting in your inbox to be finished and posted.',
  'La publication a échoué': 'Posting failed',
  'Publier une autre vidéo': 'Post another video',
  "Voir l'historique": 'View history',
  'Voir sur mon profil TikTok': 'View on my TikTok profile',
  'Voir la vidéo sur TikTok': 'View the video on TikTok',
  'Visible uniquement par vous : ouvrez votre profil TikTok pour la voir (vidéos privées).':
    'Visible only to you: open your TikTok profile to see it (private videos).',
  // Statuts
  'Envoi de la vidéo à Chapote…': 'Uploading to Chapote…',
  "En attente d'envoi à TikTok…": 'Waiting to send to TikTok…',
  'Envoi à TikTok…': 'Sending to TikTok…',
  'Traitement par TikTok…': 'Processing by TikTok…',
  'Dans la boîte de réception TikTok': 'In the TikTok inbox',
  'Publiée': 'Posted',
  'Échec': 'Failed',
  // Textes obligatoires (guidelines)
  "Vous devez indiquer si votre contenu fait la promotion de vous-même, d'un tiers, ou des deux.":
    'You need to indicate if your content promotes yourself, a third party, or both.',
  'Votre vidéo sera étiquetée « Contenu promotionnel ».': "Your video will be labeled as 'Promotional content'",
  'Votre vidéo sera étiquetée « Partenariat rémunéré ».': "Your video will be labeled as 'Paid partnership'",
  "La visibilité d'un contenu de marque ne peut pas être privée.": 'Branded content visibility cannot be set to private.',
  'Le traitement peut prendre quelques minutes avant que la vidéo soit visible sur votre profil.':
    'It may take a few minutes for your content to process and be visible on your profile.',
}

/** Traduction d'un texte français du module (identité en français). */
export function tr(lang: TtLang, fr: string): string {
  if (lang === 'fr') return fr
  return EN[fr] ?? fr
}

/** Langue du module + setter partagé entre les pages ouvertes (évènement local). */
export function useTtLang() {
  const [lang, setLangState] = useState<TtLang>(initialLang)
  useEffect(() => {
    const on = (e: Event) => setLangState((e as CustomEvent<TtLang>).detail)
    window.addEventListener(EVENT, on)
    return () => window.removeEventListener(EVENT, on)
  }, [])
  const setLang = useCallback((l: TtLang) => {
    try { window.localStorage.setItem(KEY, l) } catch { /* pas de stockage : langue de la page seulement */ }
    window.dispatchEvent(new CustomEvent<TtLang>(EVENT, { detail: l }))
  }, [])
  const t = useCallback((fr: string) => tr(lang, fr), [lang])
  return { lang, setLang, t }
}
