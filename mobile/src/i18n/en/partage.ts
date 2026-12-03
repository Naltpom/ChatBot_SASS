// Traductions anglaises (clé = texte français exact passé à t()) : refonte « partage ».
const EN: Record<string, string> = {
  // App seulement
  'Créer et envoyer un lien': 'Create and send a link',
  'Le compte reste connecté ; les personnes du groupe n’y ont plus accès.': 'The account stays connected; the group’s people no longer have access to it.',
  'Les comptes restent connectés ; les personnes invitées sur ce groupe perdent leur accès.': 'The accounts stay connected; people invited to this group lose their access.',
  'Pour ajouter un de vos comptes à ce groupe, ouvrez ce groupe dans Partage sur le site et connectez-le depuis là.': 'To add one of your accounts to this group, open this group in Sharing on the website and connect it from there.',
  'Retirer tous les accès de {email} ?': 'Remove all of {email}’s access?',
  'Retirer {account}': 'Remove {account}',
  'Retirer {account} du groupe « {group} » ?': 'Remove {account} from the group “{group}”?',
  'Supprimer le groupe « {group} » ?': 'Delete the group “{group}”?',
  'Vos comptes, le planning et la bibliothèque restent.': 'Your accounts, schedule and library stay.',
  'Rejoignez « {groupe} » sur Chapote CM ({role}) : {url}': 'Join “{groupe}” on Chapote CM ({role}): {url}',
  // Revue : adresse à confirmer, lien d'invitation, groupe sans partage, connexion dans un groupe
  'Un lien reçu par message ne s’ouvre pas dans l’app ? Collez-le ici.': 'A link you got by message doesn’t open in the app? Paste it here.',
  'J’ai un lien d’invitation': 'I have an invite link',
  // Fusion cm du 01/12/2026 : une personne = un tiroir, groupes avec photo, titre et description
  'Image trop lourde (2 Mo au plus), même recadrée : choisissez une photo plus petite, ou une capture d’écran de celle-ci.': 'Image too large (2 MB at most), even cropped: choose a smaller photo, or a screenshot of it.',
  'Couleur (sans photo) · {couleur}': 'Colour (without a photo) · {couleur}',
  'Les comptes qu’on vous partage rangent leurs vidéos dans le Drive de leur propriétaire : rien à relier pour eux.': 'Accounts shared with you store their videos in their owner’s Drive: nothing to link for them.',
  'Associer une autre adresse Google se fait sur cm.chapote.fr (connexion Google).': 'Adding another Google address is done on cm.chapote.fr (Google sign-in).',
  'Un groupe vous attend': 'A group is waiting for you',
  'Votre niveau sur ces comptes (Lecture seule) ne permet pas de publier. Demandez à leur propriétaire.': 'Your level on these accounts (View only) does not allow posting. Ask their owner.',
}

export default EN
