// Traductions anglaises (clé = texte français exact passé à t()) : refonte « navigation ».
const EN: Record<string, string> = {
  // En-tête : titre de la page, puce « Afficher », avatar et feuille « Moi » (mêmes libellés que le site)
  '{titre}. Afficher : {label}. Changer': '{titre}. Showing: {label}. Change',
  // Réglages : sommaire
  'Activées sur ce téléphone': 'On on this phone',
  'Désactivées sur ce téléphone': 'Off on this phone',
  'Non disponibles sur ce téléphone': 'Not available on this phone',
  'Donner mon avis, conditions, version': 'Feedback, terms, version',
  // Réglages : rubriques
  'Aussi pour les notifications et les e-mails. Automatique : celle du téléphone.': 'Also used for notifications and emails. Automatic: the phone’s language.',
  'Sur ce téléphone seulement. Automatique : clair ou sombre comme le téléphone.': 'On this phone only. Automatic: light or dark like the phone.',
  'La même sur le site et dans l’app.': 'The same on the website and in the app.',
  'Icône assortie à la couleur': 'Icon matching the colour',
  'L’icône orange est celle par défaut.': 'The orange icon is the default one.',
  'L’icône de l’app sur l’écran d’accueil, en {couleur}. Le téléphone peut relancer l’app.': 'The app icon on the home screen, in {couleur}. The phone may restart the app.',
  'Activité (la cloche en haut de l’écran) garde toujours l’historique.': 'Activity (the bell at the top of the screen) always keeps the history.',
  // Aide et avis, « Donner mon avis » (mêmes questions que le site)
  'Trois questions, toutes facultatives. Vos réponses partent avec la version de l’app et du téléphone, pour retrouver un souci.': 'Three questions, all optional. Your answers are sent with the app and phone version, to help track down issues.',
  'Chapote CM {version} · cm.chapote.fr · même compte que chapote.fr': 'Chapote CM {version} · cm.chapote.fr · same account as chapote.fr',
  // Aide et avis › À propos (version de l'app, build, mise à jour EAS, serveur)
  'À propos': 'About',
  'Version de l’app': 'App version',
  'Build': 'Build',
  'Mise à jour': 'Update',
  'Celle de l’installation': 'The one installed',
  'Serveur': 'Server',
  'Injoignable': 'Unreachable',
  // Parcours : états vides, « Explorer d'abord »
  'Cette page rassemble les commentaires et les messages de vos vidéos YouTube et Instagram, pour y répondre au même endroit.': 'This page gathers the comments and messages on your YouTube and Instagram videos so you can answer them in one place.',
  'TikTok ne donne pas accès aux commentaires aux outils comme Chapote : répondez-y depuis l’application TikTok. Connectez un compte YouTube ou Instagram pour les retrouver ici.': 'TikTok gives no comment access to tools like Chapote: reply from the TikTok app. Connect a YouTube or Instagram account to find comments here.',
  'Le planning rassemble ce qui est publié sur vos comptes TikTok, YouTube et Instagram, et ce qui va partir. Connectez un compte pour le remplir.': 'The planning shows what is published on your TikTok, YouTube and Instagram accounts, and what is about to go out. Connect an account to fill it.',
  'Ici arrivent les publications préparées automatiquement à partir des vidéos déposées dans vos dossiers Google Drive : légende, comptes et heure sont déjà remplis, il ne reste qu’à vérifier. Rien ne part sans vous. Pour en recevoir, activez les brouillons automatiques sur un dossier de la Bibliothèque.': 'Posts prepared automatically from the videos dropped in your Google Drive folders land here: caption, accounts and time are already filled in, you only have to check. Nothing goes out without you. To receive some, turn on automatic drafts on a Library folder.',
  'Une publication part sur un ou plusieurs comptes TikTok, YouTube ou Instagram. Connectez-en un, puis revenez ici.': 'A post goes out on one or more TikTok, YouTube or Instagram accounts. Connect one, then come back here.',
  'Voir les invitations dans Partage': 'See the invitations in Sharing',
  'Aucun dossier Drive relié à ces comptes pour l’instant : la personne qui les gère peut en ajouter.': 'No Drive folder linked to these accounts yet: the person who manages them can add some.',
  'Pour chaque compte, son propriétaire décide de ce qui peut être envoyé à l’IA. Les personnes invitées voient ces réglages sans pouvoir les changer. Un compte jamais réglé n’envoie rien. L’IA ne voit que « Compte TikTok 1 », jamais vos pseudos.': 'For each account, its owner decides what can be sent to the AI. Invited people see these settings without being able to change them. An account never set sends nothing. The AI only sees “TikTok account 1”, never your handles.',
  'Les vidéos de vos comptes sont rangées dans votre Google Drive le temps de la publication. Chapote ne voit que les fichiers qu’il crée, et vous choisissez ce qui est gardé après publication.': 'Your accounts’ videos are stored in your Google Drive until they are posted. Chapote only sees the files it creates, and you choose what is kept after posting.',
  'Connectez un Google Drive pour publier sur ces comptes.': 'Connect a Google Drive to post on these accounts.',
}

export default EN
