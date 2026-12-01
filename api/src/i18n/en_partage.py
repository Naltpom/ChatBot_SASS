"""Partage et droits (cm) : messages des routes de partage, e-mail et notification d'invitation, page du lien, en anglais.

Clé = texte français exact du code (services/cm_access.py, services/cm_share.py, routers/cm_team.py,
routers/cm_sharing.py, routers/cm_invite_links.py, routers/cm.py) ; ``{}`` = une valeur, dans l'ordre du français.
"""
EN = {
    # ---- Droits (cm_access, groupes)
    "Seul le propriétaire de ce compte (la personne qui l'a connecté) peut faire cela.":
        "Only this account's owner (the person who connected it) can do this.",
    "Seul un admin du groupe peut y ajouter un compte.": "Only a group admin can add an account to it.",
    "{} est déjà connecté par le propriétaire : demandez-lui de l'ajouter au groupe.":
        "{} is already connected by its owner: ask them to add it to the group.",
    "Seul le créateur du groupe peut le renommer ou changer sa couleur.":
        "Only the group's creator can rename it or change its color.",
    "Vous ne pouvez ajouter au groupe que vos propres comptes.": "You can only add your own accounts to the group.",
    "{} comptes au plus par groupe.": "Up to {} accounts per group.",

    # ---- Partage, invitations
    "Cette version de l'app ne peut plus créer de groupe de personnes ainsi : partagez un groupe depuis Partage.":
        "This version of the app can no longer bring people together this way: share a group from Sharing.",
    "Accès de {} mis à jour.": "Access for {} updated.",
    "Invitation envoyée à {} : l'accès s'ouvrira quand cette personne l'acceptera dans Partage.":
        "Invitation sent to {}: access opens once they accept it in Sharing.",
    "Cette version de l'app ne peut plus étendre l'accès d'une personne : mettez l'app à jour, ou utilisez « Donner accès » dans Partage sur cm.chapote.fr.":
        "This version of the app can no longer extend someone's access: update the app, or use “Give access” in Sharing on cm.chapote.fr.",
    "Le niveau Admin ne vaut plus que pour les comptes d'un groupe : mettez l'app à jour pour le donner depuis Partage.":
        "The Admin level now only applies to a group's accounts: update the app to give it from Sharing.",
    "Le niveau Admin se donne sur un groupe : partagez-lui un groupe avec ce niveau.":
        "The Admin level is given on a group: share a group with them at this level.",
    "Cette personne a déjà répondu à l'invitation.": "This person has already answered the invitation.",
    "Invitation déjà renvoyée plusieurs fois : réessayez dans une heure.": "Invitation already resent several times: try again in an hour.",
    "Aucune invitation en attente pour cette personne.": "No pending invitation for this person.",
    "Ces comptes sont à vous : il n'y a rien à quitter.": "These accounts are yours: there is nothing to leave.",
    "Cochez au moins un compte.": "Select at least one account.",
    "Donnez le nom que les autres verront.": "Enter the name others will see.",
    "Ce groupe est déjà à vous : rien à rejoindre.": "This group is already yours: nothing to join.",

    # ---- E-mail et notification d'invitation (services/cm_share.py)
    "{} vous invite sur « {} »": "{} invited you to “{}”",
    "{} vous invite à rejoindre le groupe « {} » sur Chapote CM, avec le niveau « {} ».":
        "{} invited you to join the group “{}” on Chapote CM, with the “{}” level.",
    "Ce groupe réunit 1 compte TikTok, YouTube ou Instagram.": "This group has 1 TikTok, YouTube or Instagram account.",
    "Ce groupe réunit {} comptes TikTok, YouTube ou Instagram.": "This group has {} TikTok, YouTube or Instagram accounts.",
    "Acceptez ou refusez l'invitation dans Chapote CM, page Partage :": "Accept or decline the invitation in Chapote CM, on the Sharing page:",
    "Créez votre compte Chapote CM avec cette adresse ({}), puis acceptez l'invitation dans la page Partage :":
        "Create your Chapote CM account with this address ({}), then accept the invitation on the Sharing page:",
    "Niveau « {} ». Acceptez ou refusez dans Partage.": "Level “{}”. Accept or decline in Sharing.",
    "Voir l'invitation": "View invitation",

    "Vous avez aussi {} autre(s) invitation(s) en attente, dans la même page.":
        "You also have {} other pending invitation(s), on the same page.",
    "Invitations déjà renvoyées plusieurs fois à cette personne : réessayez dans une heure.":
        "Invitations already resent several times to this person: try again in an hour.",

    "Confirmez d'abord votre adresse e-mail pour accepter cette invitation.":
        "Please confirm your email address first to accept this invitation.",

    "La reprise d'un compte passe désormais par une demande à son propriétaire. Mettez à jour l'application puis reconnectez le compte.":
        "Taking over an account now goes through a request to its owner. Update the app, then reconnect the account.",

    # ---- Page du lien d'invitation (/api/cm/join)
    "Continuer sur le site": "Continue on the website",

    # ---- Tiroir d'une personne (fusion cm), photo et description des groupes
    "Comptes introuvables": "Accounts not found",
    "les comptes de {}": "{}'s accounts",
    "Seul le créateur du groupe peut changer sa photo ou sa description.":
        "Only the group's creator can change its photo or description.",
    "Photo du groupe : envoyez une image. Sans image, le groupe montre la photo de son premier compte.":
        "Group photo: upload an image. Without one, the group shows its first account's photo.",
    "Votre niveau sur le groupe de ce dossier ({}) ne permet pas de modifier ses vidéos.":
        "Your level on this folder's group ({}) doesn't allow you to edit its videos.",
    "Photo du groupe : image PNG, JPEG ou WebP de 2 Mo au plus.": "Group photo: PNG, JPEG or WebP image of 2 MB at most.",
    "Photo du groupe : seules les images PNG, JPEG ou WebP sont acceptées.":
        "Group photo: only PNG, JPEG or WebP images are accepted.",
    "Pas de photo envoyée pour ce groupe.": "No photo was uploaded for this group.",
    "Plusieurs comptes « {} » parmi vos comptes : donnez « account_id ».":
        "Several “{}” accounts among your accounts: give “account_id”.",
}
