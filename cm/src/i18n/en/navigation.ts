// Traductions anglaises (clé = texte français exact passé à t()) : refonte « navigation ».
const EN: Record<string, string> = {
  // Coque : barre latérale, avatar, feuille « Moi »
  'Administration': 'Administration',
  // Réglages : sommaire
  'Rubriques des réglages': 'Settings sections',
  'Activées sur ce navigateur': 'On in this browser',
  'Désactivées sur ce navigateur': 'Off in this browser',
  'Non disponibles sur ce navigateur': 'Not available in this browser',
  'Donner mon avis, conditions': 'Feedback, terms',
  // Réglages : rubriques
  'Même compte que chapote.fr : un changement ici vaut aussi là-bas.': 'Same account as chapote.fr: a change here applies there too.',
  'Connexion Google': 'Google sign-in',
  'Vous vous connectez avec Google ({email}).': 'You sign in with Google ({email}).',
  'Confidentialité et données': 'Privacy and data',
  'Aussi pour les notifications et les e-mails. Automatique : celle de votre navigateur.': 'Also used for notifications and emails. Automatic: your browser’s language.',
  'Sur cet appareil seulement. Automatique : clair ou sombre comme l’appareil.': 'On this device only. Automatic: light or dark like the device.',
  'La même sur le site et dans l’app. Sur Android, l’app propose l’icône assortie.': 'The same on the website and in the app. On Android, the app offers the matching icon.',
  'La cloche en haut de l’écran garde toujours l’historique.': 'The bell at the top of the screen always keeps the history.',
  'Où sont gardées vos vidéos. Obligatoire pour publier.': 'Where your videos are kept. Required to publish.',
  'version du {date}': 'version of {date}',
  'Serveur {version}': 'Server {version}',
  'Version du site': 'Site version',
  // Parcours : bienvenue, états vides
  'Une publication part sur un ou plusieurs comptes TikTok, YouTube, Instagram, Threads ou Facebook. Connectez-en un, puis revenez ici.': 'A post goes out to one or more TikTok, YouTube, Instagram, Threads or Facebook accounts. Connect one, then come back here.',
  'Ici arrivent les publications préparées automatiquement à partir des vidéos déposées dans vos dossiers Google Drive : légende, comptes et heure sont déjà remplis, il ne reste qu’à vérifier. Rien ne part sans vous.': 'Posts prepared automatically from the videos dropped in your Google Drive folders land here: caption, accounts and time are already filled in, you only have to check. Nothing goes out without you.',
  'Pour en recevoir, activez les brouillons automatiques sur un dossier de la Bibliothèque.': 'To receive some, turn on automatic drafts on a Library folder.',
  'Aucun dossier Drive n’est relié pour l’instant : un administrateur peut en ajouter.': 'No Drive folder is linked yet: an administrator can add one.',
  'Connectez un compte pour voir ses chiffres': 'Connect an account to see its figures',
  'Abonnés, vues et publications de vos comptes TikTok, YouTube, Instagram, Threads et Facebook, relevés plusieurs fois par jour.': 'Followers, views and posts of your TikTok, YouTube, Instagram, Threads and Facebook accounts, read several times a day.',
  'Un e-mail et un mot de passe. Ensuite, quatre étapes rapides : vos informations, vos comptes, Google Drive, votre première vidéo.': 'An email and a password. Then four quick steps: your details, your accounts, Google Drive, your first video.',
  'Chapote CM est réservé aux {n} ans et plus. Votre date de naissance ne sert qu’à le vérifier.': 'Chapote CM is for people aged {n} and over. Your date of birth is only used to check this.',
  'Sans compte connecté, vous pouvez regarder le site ; il vous proposera d’en connecter un quand il en aura besoin.': 'Without a connected account you can look around the site; it will offer to connect one when it needs it.',
  'Chapote crée un dossier « cm.chapote.fr » à la racine de votre Drive. Vous pourrez le déplacer.': 'Chapote creates a “cm.chapote.fr” folder at the root of your Drive. You can move it afterwards.',
  'Glissez leur dossier dans « cm.chapote.fr » : Chapote le voit tout seul, et ses vidéos apparaissent dans la Bibliothèque en quelques minutes, prêtes à planifier.': 'Drag their folder into “cm.chapote.fr”: Chapote sees it by itself, and its videos show up in the Library within minutes, ready to schedule.',
  'Choisissez une vidéo sur votre ordinateur (ou dans votre Bibliothèque Drive).': 'Pick a video on your computer (or from your Drive Library).',
  'Choisissez l’heure. Chapote publie, même ordinateur éteint.': 'Pick the time. Chapote publishes, even with your computer off.',
  'Compte Chapote': 'Chapote account',
  'Bienvenue': 'Welcome',
  'Pour chaque compte, son propriétaire décide de ce qui peut être envoyé à l’IA. Les personnes invitées voient ces réglages sans pouvoir les changer. Un compte jamais réglé n’envoie rien. Sous les noms, l’IA ne voit que « Compte TikTok 1 », jamais vos pseudos.': 'For each account, its owner decides what can be sent to the AI. Invited people see these settings without being able to change them. An account never set sends nothing. Instead of names, the AI only sees “TikTok account 1”, never your handles.',
  // Revue : puce « Afficher » (téléphone), premiers pas sur le Planning, invitations à l'arrivée
  'Afficher : {label}. Changer': 'Showing: {label}. Change',
  '{n} invitations vous attendent': '{n} invites are waiting for you',
  'Voir toutes les invitations': 'See all invites',
  'Vous avez aussi vos propres comptes ? Connectez-les': 'Do you also have your own accounts? Connect them',
  // Threads et Pages Facebook
  'Brouillon enregistré : rien ne part.': 'Draft saved: nothing goes out.',
  'Programmée pour le {when}.': 'Scheduled for {when}.',
  'Programmer « {title} »': 'Schedule “{title}”',
  'Prévue le {when} (passé)': 'Planned for {when} (past)',
  'Prévue le {when}': 'Planned for {when}',
  'Supprimer ce brouillon ? Il ne partira sur aucun compte.': 'Delete this draft? It won’t go out on any account.',
  '« Enregistrer en brouillon » dans Nouvelle publication, ou « Mettre en brouillon » sur une publication du planning : elle attend ici sans partir.': '“Save as draft” in New post, or “Save as draft” on a post in the planning: it waits here without going out.',
}

export default EN
