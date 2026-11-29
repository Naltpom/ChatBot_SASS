// Traductions anglaises (clé = texte français exact passé à t()) : refonte « comptes ».
const EN: Record<string, string> = {
  // Écran Comptes
  'Les comptes où Chapote publie et lit vos commentaires.': 'The accounts where Chapote posts and reads your comments.',
  'Chapote publie vos vidéos et lit vos commentaires sur TikTok, YouTube et Instagram. Choisissez la plateforme : sa page de connexion s’ouvre.':
    'Chapote posts your videos and reads your comments on TikTok, YouTube and Instagram. Pick the platform: its sign-in page opens.',
  'Aucun compte ici.': 'No accounts here.',
  'Pour organiser vos comptes en groupes ou les partager :': 'To organize your accounts into groups or share them:',
  'Équipe Chapote': 'Chapote team',
  'Filtrer les comptes': 'Filter accounts',
  'à traiter': 'to do',
  '{n} à traiter': '{n} to do',
  'Afficher {n} de plus': 'Show {n} more',
  'Sans groupe': 'No group',
  'Permissions à donner': 'Permissions needed',
  'de {owner}': 'from {owner}',
  'De {owner}': 'From {owner}',
  'Demandez à {owner} de le reconnecter.': 'Ask {owner} to reconnect it.',
  'Demandez au propriétaire de le reconnecter.': 'Ask the owner to reconnect it.',
  'Voir les {n} comptes à traiter': 'See the {n} accounts to fix',
  '{from} vous propose de devenir propriétaire de {account}.': '{from} is offering to make you the owner of {account}.',
  '{account} est maintenant dans vos comptes.': '{account} is now in your accounts.',
  'Proposition refusée.': 'Offer declined.',
  'Proposition annulée.': 'Offer canceled.',
  'Annuler la proposition pour {account}': 'Cancel the offer for {account}',
  '{who} demande à reprendre {account}. Cette personne vient de se connecter au compte chez {platform}.':
    '{who} is asking to take over {account}. They just signed in to this account on {platform}.',
  'Donner {account} à {who} ?': 'Give {account} to {who}?',
  'Le compte part avec ses publications à venir ; l’historique reste chez vous.': 'The account leaves with its scheduled posts; the history stays with you.',
  '{account} a été transféré.': '{account} has been handed over.',
  'Le compte reste chez vous. La personne pourra s’adresser au support de Chapote.': 'The account stays with you. The person can contact Chapote support.',
  'Changement de propriétaire proposé à {email} : {account}.': 'Change of owner offered to {email}: {account}.',
  'Votre demande pour {account} : {status}.': 'Your request for {account}: {status}.',
  'La personne a 7 jours pour répondre ; réclamation possible au bout de 3 jours sans réponse.':
    'The person has 7 days to answer; you can file a claim after 3 days without an answer.',
  'Ce compte est déjà géré par quelqu’un d’autre dans Chapote. Vous venez de vous y connecter : nous pouvons lui demander de vous le céder. Il accepte ou refuse ; en cas de litige, le support de Chapote tranche.':
    'This account is already managed by someone else in Chapote. You just signed in to it: we can ask them to hand it over. They accept or decline; if there’s a dispute, Chapote support decides.',

  // Fiche compte
  'Compte introuvable': 'Account not found',
  'Ce compte a été déconnecté, ou il n’est plus partagé avec vous.': 'This account was disconnected, or it’s no longer shared with you.',
  'Voir les comptes': 'See accounts',
  'Chiffres du {date}': 'Numbers from {date}',
  'Actualiser les chiffres': 'Refresh the numbers',
  'Actualiser le nom et la photo': 'Refresh the name and photo',
  'Nom et photo du compte actualisés.': 'Account name and photo refreshed.',
  'Planning de ce compte': 'This account’s planning',
  'Statistiques de ce compte': 'This account’s stats',
  'Notifications de ce compte': 'This account’s notifications',
  'Publication directe : {v}': 'Direct posting: {v}',
  'Brouillons : {v}': 'Drafts: {v}',
  'N’accepter que le domaine public': 'Accept public domain only',
  'Refuse les vidéos marquées « Œuvre protégée » ou « Droits inconnus », pour éviter les réclamations de droits d’auteur.':
    'Refuses videos marked “Protected work” or “Unknown rights”, to avoid copyright claims.',
  'Dans aucun groupe.': 'Not in any group.',
  'Organiser en groupes et partager : Partage': 'Organize into groups and share: Sharing',
  'Équipe Chapote : compte géré par la routine Claude (sans connexion officielle).': 'Chapote team: account managed by the Claude routine (no official connection).',
  'Changer de propriétaire…': 'Change owner…',
  'Changer de propriétaire': 'Change owner',
  'Retirer le compte': 'Remove the account',
  'Déconnecter le compte': 'Disconnect the account',
  '{account} est retiré.': '{account} has been removed.',
  '{account} est déconnecté.': '{account} has been disconnected.',
  'en 7 jours': 'in 7 days',
  'Proposition envoyée à {email} : {account} changera de propriétaire quand cette personne acceptera.':
    'Offer sent to {email}: {account} will change owner when this person accepts.',
  '{account} partira chez cette personne avec son planning à venir, ses chiffres et ses vidéos. Les publications déjà parties restent dans votre historique.':
    '{account} will move to this person with its upcoming planning, numbers and videos. Posts already published stay in your history.',
  'Adresse e-mail de la personne': 'Their email address',
  'Elle verra la proposition sur sa page Comptes et aura 14 jours pour l’accepter. Rien ne change d’ici là.':
    'They’ll see the offer on their Accounts page and have 14 days to accept it. Nothing changes until then.',
  // Revue : fiche du compte (commentaires, qui a accès)
  'Commentaires de ce compte': 'Comments on this account',
  'Qui a accès': 'Who has access',
  'Par partage': 'Through sharing',
  'Gérer dans Partage': 'Manage in Sharing',
  // Revue : actions en lot (≥ 50 comptes)
  '{n} en erreur': '{n} failed',
  'Notifications coupées pour {n} compte(s).': 'Notifications muted for {n} account(s).',
  'Seulement l’important pour {n} compte(s).': 'Only important alerts for {n} account(s).',
  'Annuler la sélection': 'Cancel selection',
  'Sélectionner': 'Select',
  '{n} sélectionnés': '{n} selected',
  '{n} sélectionné': '{n} selected',
  'Tout le groupe': 'Whole group',
  'Aucune notification': 'No notifications',
  // « À traiter » : comptes regroupés
  '{n} comptes à reconnecter': '{n} accounts to reconnect',
  '{n} comptes avec de nouvelles permissions': '{n} accounts with new permissions',
  'Connexion expirée : les publications sur ces comptes sont en pause.': 'Connection expired: posts on these accounts are paused.',
  'Reconnectez-les pour lire et répondre aux commentaires depuis Chapote.': 'Reconnect them to read and reply to comments from Chapote.',
  'Comptes à reconnecter': 'Accounts to reconnect',
  'Nouvelles permissions': 'New permissions',
  'La page de connexion de la plateforme s’ouvre pour chaque compte ; revenez ici pour le suivant.': 'The platform’s sign-in page opens for each account; come back here for the next one.',
}

export default EN
