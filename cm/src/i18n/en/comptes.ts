// Traductions anglaises (clé = texte français exact passé à t()) : refonte « comptes ».
const EN: Record<string, string> = {
  // Page Comptes
  'Donner {account} à {who} ? Le compte part avec ses publications à venir ; l’historique reste chez vous.':
    'Give {account} to {who}? The account leaves with its scheduled posts; the history stays with you.',
  'Refuser la demande ? Le compte reste chez vous. La personne pourra s’adresser au support de Chapote.':
    'Decline the request? The account stays with you. The person can contact Chapote support.',
  'Voir la fiche du compte': 'Open the account page',

  // Fiche compte
  'État': 'Status',
  'Raccourcis': 'Shortcuts',
  'Propriétaire du compte': 'Account owner',
  'Retirer {account} ? Les publications à venir sur ce compte ne partiront plus.': 'Remove {account}? Scheduled posts on this account will no longer go out.',

  // Retour de connexion : compte géré par quelqu'un d'autre
  'Ce compte est géré par quelqu’un d’autre': 'This account is managed by someone else',
  'Vous venez de vous connecter au compte {platform} lui-même : nous pouvons demander à la personne qui le gère dans Chapote de vous le céder. Il arrivera dans vos comptes avec ses publications à venir, seulement si elle accepte. En cas de refus ou sans réponse, vous pourrez faire une réclamation au support de Chapote.':
    'You just signed in to the {platform} account itself: we can ask the person who manages it in Chapote to hand it over. It will join your accounts with its scheduled posts, only if they accept. If they decline or don’t answer, you can file a claim with Chapote support.',
  'Valable 15 minutes. Votre nom et votre e-mail seront montrés à la personne qui gère le compte.':
    'Valid for 15 minutes. Your name and email will be shown to the person who manages the account.',
  // Revue : actions en lot (≥ 50 comptes)
  'Actions sur la sélection': 'Actions on the selection',
  // Comptes déconnectés et « Supprimer les données »
  'Déconnecter {account} ? Chapote oublie seulement l’accès au compte. Il reste dans vos comptes et ses groupes ; ses publications à venir sont mises en attente et reprendront si vous le reconnectez.':
    'Disconnect {account}? Chapote only forgets its access to the account. It stays in your accounts and its groups; its upcoming posts are put on hold and resume if you reconnect it.',
  'Comptes déconnectés': 'Disconnected accounts',
  'Effacer définitivement tout ce que Chapote garde sur {nom} ? Tapez EFFACER pour confirmer.': 'Permanently erase everything Chapote keeps about {nom}? Type EFFACER to confirm.',
  'Données de {nom} effacées ({n} publication(s)).': '{nom}’s data erased ({n} post(s)).',
  'RGPD': 'GDPR',
  'RGPD : effacer un compte': 'GDPR: erase an account',
  'Demande reçue à rgpd@chapote.fr : cherchez le compte, puis effacez tout ce que Chapote garde sur lui. Le Google Drive et le compte chez la plateforme ne sont pas touchés.': 'Request received at rgpd@chapote.fr: find the account, then erase everything Chapote keeps about it. The Google Drive and the account on the platform are not touched.',
  'Nom, pseudo ou identifiant du compte': 'Account name, handle or ID',
  'Comptes dans Chapote': 'Accounts in Chapote',
  'Aucun compte trouvé.': 'No account found.',
  '{n} publication(s)': '{n} post(s)',
  'connecté le {date}': 'connected on {date}',
  'Copies masquées (« Supprimer les données »)': 'Hidden copies (“Delete data”)',
  'Gardées {n} jours après la suppression demandée par le propriétaire, puis effacées automatiquement.': 'Kept {n} days after the owner’s deletion, then erased automatically.',
  'Aucune copie masquée.': 'No hidden copies.',
  'Supprimé le {date}': 'Deleted on {date}',
  'effacé le {date}': 'erased on {date}',
  'Effacer maintenant': 'Erase now',
  // Threads et Pages Facebook
  'Votre profil Threads : la connexion se fait chez Threads, puis vous revenez ici.': 'Your Threads profile: you sign in on Threads, then come back here.',
  'Vous choisissez ensuite les Pages à connecter (il faut pouvoir y publier).': 'You then choose the Pages to connect (you need to be able to post on them).',
  'Connecter Threads': 'Connect Threads',
  'Connecter une Page Facebook': 'Connect a Facebook Page',
  'Aucune Page Facebook trouvée. Vérifiez que vous gérez une Page et que vous l’avez autorisée sur l’écran de Facebook, puis recommencez.': 'No Facebook Page found. Check that you manage a Page and that you allowed it on the Facebook screen, then try again.',
  'Cochez les Pages que Chapote peut gérer : publier, lire les statistiques, les commentaires et les messages.': 'Tick the Pages Chapote may manage: post, read stats, comments and messages.',
  'Certaines permissions n’ont pas été accordées : quelques fonctions resteront indisponibles. Vous pourrez reconnecter plus tard pour les donner.': 'Some permissions were not granted: a few features will stay unavailable. You can reconnect later to grant them.',
  'Pages Facebook': 'Facebook Pages',
  'déjà connectée': 'already connected',
  'Rôle insuffisant pour publier': 'Role not sufficient to post',
  'Connecter {n} Pages': 'Connect {n} Pages',
  'Connecter la Page': 'Connect the Page',
  'Ce choix est valable 15 minutes.': 'This choice is valid for 15 minutes.',
  '{n} Pages n’ont pas pu être connectées :': '{n} Pages could not be connected:',
  'Une Page n’a pas pu être connectée :': 'One Page could not be connected:',
  '{n} Pages Facebook connectées et ajoutées au groupe.': '{n} Facebook Pages connected and added to the group.',
  '{n} Pages Facebook connectées.': '{n} Facebook Pages connected.',
  'Connexion des Pages Facebook': 'Connecting Facebook Pages',
}

export default EN
