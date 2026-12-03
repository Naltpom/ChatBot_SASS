// FICHIER COPIÉ depuis shared/cm-core/i18n-en-commun.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Traductions anglaises COMMUNES au site et à l'app (clé = texte français exact passé à t()).
// Ici : textes de partout : coque, navigation, composants, mises en forme (core/format.ts), administration.
// Ne modifiez que shared/cm-core/ (`node shared/sync.mjs` recopie). Une clé ne figure que dans un fichier i18n-en-*.ts,
// et les dictionnaires propres des projets (src/i18n/en/*.ts) ne la répètent pas : `npm run i18n:check` le vérifie.
const EN: Record<string, string> = {
  // Réglage Langue, composants partagés
  'Langue': 'Language',
  'Voir le planning': 'View schedule',
  'Ouvrir le brouillon': 'Open draft',
  'Chiffres relevés par Chapote depuis le {day} : rien avant cette date.': 'Chapote has tracked these numbers since {day}: nothing before that date.',
  'Télécharger la vidéo': 'Download video',
  'Télécharger la miniature': 'Download thumbnail',
  'Téléchargement impossible': 'Download failed',
  'Hashtags': 'Hashtags',
  'Miniature': 'Thumbnail',
  'Lire la vidéo en plein écran': 'Play video full screen',
  'Par dossiers': 'By folder',
  'Toutes les vidéos': 'All videos',
  'Aucune vidéo posée directement dans ce dossier : ouvrez un sous-dossier.': 'No video directly in this folder: open a subfolder.',

  // Planning : filtre par état
  'Non publié': 'Not posted yet',

  // Demandes de confirmation (components/confirm.tsx) : le bouton du geste
  'Publier quand même': 'Post anyway',
  'Annuler la publication': 'Cancel the post',
  'Garder': 'Keep',
  'Effacer': 'Erase',
  'Continuer': 'Continue',

  // Menu de l'avatar, coque
  '{n} nouveauté': '{n} update',
  '{n} nouveautés': '{n} updates',

  // Bandeau « Nos conditions évoluent » et pages légales
  'Nos conditions évoluent': 'Our terms are changing',
  '{title} : nouvelle version le {date}': '{title}: new version on {date}',
  '{title} : nouvelle version en vigueur depuis le {date}': '{title}: new version in effect since {date}',
  'Lire': 'Read',
  'Lire : {title}': 'Read: {title}',
  'J’accepte': 'I accept',

  // Quoi de neuf
  'Les nouveautés de Chapote CM, les plus récentes d’abord.': 'What’s new in Chapote CM, most recent first.',
  'Rien de nouveau pour l’instant': 'Nothing new yet',
  'Les nouveautés de Chapote CM s’afficheront ici dès leur sortie.': 'New Chapote CM features will show up here as soon as they are out.',
  'Nouveau': 'New',

  // Administration : textes légaux
  'Texte': 'Text',
  'Supprimer ce brouillon ?': 'Delete this draft?',

  // Administration : nouveautés
  'Brouillons': 'Drafts',
  'Programmées': 'Scheduled',
  'Supprimer': 'Delete',

  // Administration → Diffusion (publication programmée par plateforme) et « À publier à la main »
  'À publier à la main': 'To post by hand',
  '{n} vidéos à publier à la main': '{n} videos to post by hand',
  '1 vidéo à publier à la main': '1 video to post by hand',
  'C’est l’heure : téléchargez la vidéo et la miniature (en haut de la fiche), copiez le texte, publiez dans {name}, puis revenez ici.': 'It’s time: download the video and the thumbnail (top of the post), copy the text, post it in {name}, then come back here.',

  // User stories : tickets (pages/admin/StoryTicket.tsx) — historique en direct, commentaires, fichiers
  'Télécharger': 'Download',

  // Coque : barre latérale, avatar, feuille « Moi »
  'Gérer': 'Manage',
  'Moi': 'Me',
  'Moi ({what})': 'Me ({what})',
  'Aide et avis': 'Help and feedback',
  'Quoi de neuf': 'What’s new',
  '{n} compte à reconnecter': '{n} account to reconnect',

  // Réglages : sommaire
  'Sécurité et connexion': 'Security and sign-in',
  'Langue automatique': 'Automatic language',
  'Thème automatique': 'Automatic theme',
  'Thème clair': 'Light theme',
  'Thème sombre': 'Dark theme',
  'Automatique': 'Automatic',
  'Vérification en deux étapes activée': 'Two-step verification on',
  'Vérification en deux étapes désactivée': 'Two-step verification off',

  // Réglages : rubriques
  'Toutes vos données sont supprimées sous 7 jours. Pour un réseau seulement : Comptes → Déconnecter.': 'All your data is deleted within 7 days. For a single network only: Accounts → Disconnect.',
  'Appareil déconnecté.': 'Device signed out.',
  'Un souci, une idée : l’équipe lit chaque message.': 'A problem, an idea: the team reads every message.',

  // Threads et Pages Facebook
  'Profil Threads': 'Threads profile',
  '{n} brouillon': '{n} draft',
  '{n} brouillons': '{n} drafts',
  'Enregistrer en brouillon': 'Save as draft',
  'Mes réseaux': 'My networks',
  'Envoi lancé.': 'Sending started.',
  'Brouillon supprimé.': 'Draft deleted.',
  'Aucun brouillon': 'No drafts',
  'Mes brouillons': 'My drafts',
  'Proposés depuis le Drive': 'Suggested from Drive',

  // Coque, navigation (Layout, main)
  'Stats': 'Stats',
  'Vidéos': 'Videos',
  'Mon compte': 'My account',
  'Assistant IA': 'AI assistant',
  'Politique IA': 'AI policy',
  'Créer un compte': 'Create an account',
  'Donner mon avis': 'Give feedback',
  'Chargement…': 'Loading…',
  '{n} groupes': '{n} groups',
  'Tous': 'All',
  '{n} invitation': '{n} invitation',
  '{n} invitations': '{n} invitations',

  // Composants communs (ui, list, StatsTabs, ChapoteAssistant)
  'Trier par': 'Sort by',

  // Avis (FeedbackSheet)
  'Comment publiez-vous vos vidéos aujourd’hui ?': 'How do you post your videos today?',
  'Ex. 4 comptes, je publie le soir depuis mon téléphone…': 'E.g. 4 accounts, I post in the evening from my phone…',
  'Qu’est-ce qui vous a bloqué ou agacé dans Chapote CM ?': 'What blocked or annoyed you in Chapote CM?',
  'Un écran, une étape, un mot pas clair…': 'A screen, a step, an unclear word…',
  'Que manque-t-il pour que vous l’utilisiez tous les jours ?': 'What’s missing for you to use it every day?',
  'Répondez à au moins une question.': 'Answer at least one question.',
  'L’envoi n’a pas marché. Réessayez dans un instant.': 'Sending failed. Try again in a moment.',
  'Merci ! Votre avis est bien arrivé. C’est ce qui décide de la suite de Chapote CM.': 'Thank you! Your feedback was received. It shapes what comes next for Chapote CM.',
  'Envoi…': 'Sending…',

  // palette.ts
  'Bleu océan': 'Ocean blue',
  'Vert forêt': 'Forest green',
  'Clair': 'Light',
  'Sombre': 'Dark',

  // api.ts et core/api-base.ts (erreurs affichées : apiErrorOf, libellés)
  'Connexion impossible : vérifiez votre réseau.': 'Can’t connect: check your network.',
  'Erreur {status}': 'Error {status}',
  'Champ invalide : {detail}': 'Invalid field: {detail}',
  'Trop de tentatives : réessayez dans un moment.': 'Too many attempts: try again in a moment.',
  'Le serveur ne répond pas : réessayez dans un moment.': 'The server isn’t responding: try again in a moment.',
  'Envoi interrompu : vérifiez votre connexion et relancez.': 'Upload interrupted: check your connection and try again.',
  'Envoi refusé ({status})': 'Upload rejected ({status})',

  // format.ts (dates, durées, statuts)
  '{m} min {s}': '{m} min {s}',
  '{s} s': '{s} s',
  'aujourd\'hui': 'today',
  'demain': 'tomorrow',
  'hier': 'yesterday',
  '{n} %': '{n}%',
  'Bonjour': 'Hello',
  'Bonsoir': 'Good evening',
  'à l’instant': 'just now',
  'il y a {n} min': '{n} min ago',
  'il y a {n} h': '{n} h ago',
  'Envoi de la vidéo…': 'Uploading video…',
  'Envoi en cours': 'Sending',
  'Publication en cours': 'Posting',
  'À publier par la routine': 'To be posted by the routine',
  'Routine en cours': 'Routine running',
  'Brouillon TikTok': 'TikTok draft',
  'Annulée': 'Cancelled',
  'Enregistrements': 'Saves',
  'Réponse à un commentaire': 'Reply to a comment',
  'Assistant': 'Assistant',
  'Contenu': 'Content',
  'Préférences': 'Preferences',
  'Connexion expirée : les publications sur ce compte sont en pause.': 'Connection expired: posts on this account are paused.',
  'Nouvelles permissions : lire et répondre aux commentaires et messages depuis Chapote.': 'New permissions: read and reply to comments and messages from Chapote.',
  'Reconnecter {name}': 'Reconnect {name}',
  'Activer les nouvelles permissions': 'Enable the new permissions',
  'Instagram peut maintenant donner à Chapote l’accès aux commentaires et aux messages de ce compte. Reconnectez-le et acceptez les nouvelles permissions : rien d’autre ne change.': 'Instagram can now give Chapote access to this account’s comments and messages. Reconnect it and accept the new permissions: nothing else changes.',
  'Ce compte est déjà à jour : rien à faire.': 'This account is already up to date: nothing to do.',
  'Reconnecter maintenant': 'Reconnect now',
  'Activer maintenant': 'Enable now',
  '{platform} à reconnecter': 'Reconnect {platform}',
  'les publications sur ce compte sont en pause': 'posts on this account are paused',
  'Instagram : nouvelles permissions': 'Instagram: new permissions',
  'commentaires et messages depuis Chapote': 'comments and messages from Chapote',
  'Historique': 'History',
  'Nouvelle permission : lire et répondre aux commentaires YouTube depuis Chapote.': 'New permission: read and reply to YouTube comments from Chapote.',
  'Google peut maintenant donner à Chapote l’accès aux commentaires de cette chaîne. Reconnectez-la et acceptez la nouvelle permission : rien d’autre ne change.': 'Google can now give Chapote access to this channel’s comments. Reconnect it and accept the new permission: nothing else changes.',
  'YouTube : nouvelle permission': 'YouTube: new permission',
  'commentaires depuis Chapote': 'comments from Chapote',

  // Threads et Pages Facebook
  '{platform} : nouvelles permissions': '{platform}: new permissions',
  '{n} publications': '{n} posts',
  '{n} publication': '{n} post',
}
export default EN
