// Traductions anglaises (clé = texte français exact passé à t()) : refonte « comptes ».
const EN: Record<string, string> = {
  // Page Comptes
  'Les comptes où Chapote publie et lit vos commentaires.': 'The accounts where Chapote posts and reads your comments.',
  'Connecter un compte': 'Connect an account',
  'Connectez votre premier compte': 'Connect your first account',
  'Chapote publie vos vidéos et lit vos commentaires sur TikTok, YouTube et Instagram. Choisissez la plateforme : sa page de connexion s’ouvre.':
    'Chapote posts your videos and reads your comments on TikTok, YouTube and Instagram. Pick the platform: its sign-in page opens.',
  'Aucun compte ici.': 'No accounts here.',
  'Pour organiser vos comptes en groupes ou les partager :': 'To organize your accounts into groups or share them:',
  'Filtrer les comptes': 'Filter accounts',
  'à traiter': 'to do',
  '{n} à traiter': '{n} to do',
  'Afficher {n} de plus': 'Show {n} more',
  'Sans groupe': 'No group',
  'Permissions à donner': 'Permissions needed',
  '{n} en erreur': '{n} failed',
  'Demandez à {owner} de le reconnecter.': 'Ask {owner} to reconnect it.',
  'Demandez au propriétaire de le reconnecter.': 'Ask the owner to reconnect it.',
  'Voir les {n} comptes à traiter': 'See the {n} accounts to fix',
  '{from} vous propose de devenir propriétaire de {account}.': '{from} is offering to make you the owner of {account}.',
  '{account} est maintenant dans vos comptes.': '{account} is now in your accounts.',
  'Proposition refusée.': 'Offer declined.',
  'Proposition annulée.': 'Offer canceled.',
  '{who} demande à reprendre {account}. Cette personne vient de se connecter au compte chez {platform}.':
    '{who} is asking to take over {account}. They just signed in to this account on {platform}.',
  'Donner {account} à {who} ? Le compte part avec ses publications à venir ; l’historique reste chez vous.':
    'Give {account} to {who}? The account leaves with its scheduled posts; the history stays with you.',
  '{account} a été transféré.': '{account} has been handed over.',
  'Refuser la demande ? Le compte reste chez vous. La personne pourra s’adresser au support de Chapote.':
    'Decline the request? The account stays with you. The person can contact Chapote support.',
  'Demande refusée.': 'Request declined.',
  'Changement de propriétaire proposé à {email} : {account}.': 'Change of owner offered to {email}: {account}.',
  'Votre demande pour {account} : {status}.': 'Your request for {account}: {status}.',
  'en attente de réponse': 'waiting for an answer',
  'acceptée': 'accepted',
  'refusée': 'declined',
  'annulée': 'canceled',
  'sans réponse': 'no answer',
  'Réclamation envoyée : le support vous répond par e-mail.': 'Claim sent: support will reply by email.',
  'La personne a 7 jours pour répondre ; réclamation possible au bout de 3 jours sans réponse.':
    'The person has 7 days to answer; you can file a claim after 3 days without an answer.',
  'Faire une réclamation': 'File a claim',
  'Demande annulée.': 'Request canceled.',
  'Annuler la demande': 'Cancel the request',
  'Réclamation envoyée au support : réponse par e-mail sous 5 jours ouvrés.': 'Claim sent to support: you’ll get an email reply within 5 business days.',
  'Réclamation au support': 'Claim to support',
  'Expliquez pourquoi ce compte vous revient (par exemple : c’est votre marque, la personne a quitté l’équipe). Le support de Chapote vérifie et vous répond par e-mail.':
    'Explain why this account is yours (for example: it’s your brand, the person left the team). Chapote support checks and replies by email.',
  'Votre message': 'Your message',
  'Au moins quelques mots': 'At least a few words',
  'Envoyer au support': 'Send to support',
  'Voir la fiche du compte': 'Open the account page',

  // Fiche compte
  'État': 'Status',
  'Chiffres du {date}': 'Numbers from {date}',
  'Actualiser les chiffres': 'Refresh the numbers',
  'Actualiser le nom et la photo': 'Refresh the name and photo',
  'Raccourcis': 'Shortcuts',
  'Planning de ce compte': 'This account’s planning',
  'Statistiques de ce compte': 'This account’s stats',
  'Notifications de ce compte': 'This account’s notifications',
  'Publication': 'Posting',
  'Publication directe : {v}': 'Direct posting: {v}',
  'Brouillons : {v}': 'Drafts: {v}',
  'N’accepter que le domaine public': 'Accept public domain only',
  'Refuse les vidéos marquées « Œuvre protégée » ou « Droits inconnus », pour éviter les réclamations de droits d’auteur.':
    'Refuses videos marked “Protected work” or “Unknown rights”, to avoid copyright claims.',
  'Groupes': 'Groups',
  'Dans aucun groupe.': 'Not in any group.',
  'Organiser en groupes et partager : Partage': 'Organize into groups and share: Sharing',
  'Équipe Chapote : compte géré par la routine Claude (sans connexion officielle).': 'Chapote team: account managed by the Claude routine (no official connection).',
  'Propriétaire du compte': 'Account owner',
  'Changer de propriétaire…': 'Change owner…',
  'Changer de propriétaire': 'Change owner',
  'Retirer le compte': 'Remove the account',
  'Déconnecter le compte': 'Disconnect the account',
  'Retirer {account} ? Les publications à venir sur ce compte ne partiront plus.': 'Remove {account}? Scheduled posts on this account will no longer go out.',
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
  'Proposer': 'Offer',

  // Retour de connexion : compte géré par quelqu'un d'autre
  'Ce compte est géré par quelqu’un d’autre': 'This account is managed by someone else',
  'Vous venez de vous connecter au compte {platform} lui-même : nous pouvons demander à la personne qui le gère dans Chapote de vous le céder. Il arrivera dans vos comptes avec ses publications à venir, seulement si elle accepte. En cas de refus ou sans réponse, vous pourrez faire une réclamation au support de Chapote.':
    'You just signed in to the {platform} account itself: we can ask the person who manages it in Chapote to hand it over. It will join your accounts with its scheduled posts, only if they accept. If they decline or don’t answer, you can file a claim with Chapote support.',
  'Un mot pour la personne (facultatif)': 'A note for them (optional)',
  'Ex. : je gère ce compte pour la marque depuis janvier': 'E.g. I’ve managed this account for the brand since January',
  'Envoyer la demande': 'Send the request',
  'Valable 15 minutes. Votre nom et votre e-mail seront montrés à la personne qui gère le compte.':
    'Valid for 15 minutes. Your name and email will be shown to the person who manages the account.',
  'Ce compte a été déconnecté, ou il n’est plus partagé avec vous.': 'This account was disconnected, or it’s no longer shared with you.',
  // Revue : fiche du compte (commentaires, qui a accès, profil)
  'Commentaires de ce compte': 'Comments on this account',
  'Qui a accès': 'Who has access',
  'Par partage': 'Through sharing',
  'Gérer dans Partage': 'Manage in Sharing',
  'Voir sur {platform}': 'View on {platform}',
  // Revue : actions en lot (≥ 50 comptes)
  'Notifications coupées pour {n} compte(s).': 'Notifications muted for {n} account(s).',
  'Seulement l’important pour {n} compte(s).': 'Only important alerts for {n} account(s).',
  'Annuler la sélection': 'Cancel selection',
  'Sélectionner': 'Select',
  'Actions sur la sélection': 'Actions on the selection',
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
