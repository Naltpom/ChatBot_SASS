// Traductions anglaises (clé = texte français exact passé à t()).
const EN: Record<string, string> = {
  // Titres d'écrans et onglets (app/_layout.tsx, app/(tabs)/_layout.tsx)
  'Fiche vidéo': 'Video details',
  'Vidéo de la bibliothèque': 'Library video',
  'Activité': 'Activity',
  'Connexion du compte': 'Connecting account',

  // ui/ErrorScreen.tsx, ui/LaunchCover.tsx, ui/Progress.tsx, ui/dialog.tsx, ui/kit.tsx
  'Oups, un problème': 'Oops, something went wrong',
  'L’app a rencontré une erreur. Envoyez ce message pour qu’on la corrige :': 'The app ran into an error. Send us this message so we can fix it:',
  'Chargement de Chapote CM': 'Loading Chapote CM',

  // ui/ScopeBar.tsx
  'Un compte': 'One account',
  'Affiché : {label}. Changer': 'Showing: {label}. Change',
  '{who} vous invite : {role}': '{who} invited you: {role}',
  'chez {owner}': 'owned by {owner}',
  'Invitations': 'Invitations',
  'Tous mes comptes et groupes': 'All my accounts and groups',
  'Groupes (plusieurs possibles)': 'Groups (you can pick several)',
  'Un seul compte': 'A single account',
  'Chercher un compte': 'Search for an account',
  'lecture seule': 'read-only',

  // ui/theme.tsx (PALETTE_PREVIEW) et lib/app-icon.ts (LABEL)
  'orange': 'orange',
  'bleu océan': 'ocean blue',
  'vert forêt': 'forest green',

  // STATUS (libellés traduits à l'affichage)
  '{account} · à publier depuis {date}': '{account} · to post since {date}',
  'Retirer du planning': 'Remove from schedule',
  'Retirer du planning ?': 'Remove from schedule?',
  'Elle ne sera plus proposée à publier sur {name}.': 'It will no longer be offered for posting on {name}.',

  // lib/http.ts (les replis des erreurs de l'API sont dans le dictionnaire commun : core/api-base.ts)
  'Connectez-vous.': 'Please sign in.',
  'Session terminée : reconnectez-vous.': 'Session ended: please sign in again.',

  // lib/push.ts
  'Les notifications ne marchent que sur un vrai téléphone.': 'Notifications only work on a real phone.',
  'Sur Android, Expo Go ne reçoit pas les notifications : il faudra l’app installée (build de développement).': 'On Android, Expo Go can’t receive notifications: you’ll need the installed app (development build).',
  'Réglage des notifications impossible': 'Couldn’t update notification settings',
  'Publications et commentaires': 'Posts and comments',
  'Notifications refusées : autorisez-les dans les réglages du téléphone.': 'Notifications denied: allow them in your phone’s settings.',
  'Impossible d’obtenir le jeton de notifications pour ce téléphone{detail}.': 'Couldn’t get a notification token for this phone{detail}.',

  // lib/passkey.ts
  'Activer la connexion par empreinte': 'Turn on fingerprint sign-in',
  'Empreinte non vérifiée.': 'Fingerprint not verified.',
  'Connexion à Chapote CM': 'Sign in to Chapote CM',
  'Opération annulée.': 'Cancelled.',
  'L’empreinte n’est plus active sur ce téléphone (empreintes du téléphone changées ?) : utilisez le code, puis réactivez-la dans Réglages.': 'Fingerprint sign-in is no longer active on this phone (did your phone’s fingerprints change?): use the code, then turn it back on in Settings.',
  'Trop d’essais : réessayez dans un moment, ou utilisez le code.': 'Too many tries: try again in a moment, or use the code.',
  'Se connecter avec l’empreinte ?': 'Sign in with your fingerprint?',
  'La prochaine fois, votre empreinte ou votre visage remplacera le code de connexion. Rien n’est demandé en dehors de la connexion.': 'Next time, your fingerprint or face will replace the sign-in code. It’s only asked for when you sign in.',

  // lib/app-update.tsx
  'Nouvelle version prête': 'New version ready',
  'Redémarrer': 'Restart',

  // lib/store-update.tsx
  'Une mise à jour est disponible': 'An update is available',
  'Mise à jour nécessaire': 'Update required',
  'Elle se télécharge sans quitter l’app, puis l’app redémarre toute seule.': 'It downloads without leaving the app, then the app restarts on its own.',
  'Mettez à jour depuis l’App Store, sans la chercher.': 'Update from the App Store, no searching needed.',
  'Ouvrez l’App Store, cherchez « Chapote CM » et touchez « Mettre à jour ».': 'Open the App Store, search for “Chapote CM” and tap “Update”.',
  'Téléchargement en cours… Vous pouvez continuer à utiliser l’app.': 'Downloading… You can keep using the app.',
  'Installation : l’app va redémarrer toute seule.': 'Installing: the app will restart on its own.',

  // lib/app-icon.ts, lib/appearance-sync.tsx
  'Icône {color} ?': 'Use the {color} icon?',
  'Sur certains téléphones, l’app redémarre pour changer d’icône : vous reviendrez ici. L’icône peut mettre quelques secondes à changer sur l’écran d’accueil.': 'On some phones, the app restarts to change its icon: you’ll come back here. The icon may take a few seconds to update on the home screen.',
  'Non, garder l’icône actuelle': 'No, keep the current icon',
  'Oui, changer': 'Yes, change it',
  'La couleur de l’app a changé (choisie sur le site).': 'The app color changed (picked on the website).',

  // lib/upload.ts
  'Envoi annulé.': 'Upload cancelled.',
  'Couverture trop lourde (8 Mo au plus).': 'Cover too large (8 MB max).',

  // lib/assistant.ts
  'Assistant Chapote CM': 'Chapote CM Assistant',
  'C’est programmé': 'It’s scheduled',
  'La vidéo partira à l’heure prévue. Vous pouvez la vérifier dans le planning.': 'The video will go out at the planned time. You can check it in the schedule.',
  'Programmation impossible': 'Couldn’t schedule',
  'Ouvrir le dossier {name}': 'Open folder {name}',
  // Planning et activité : filtres par état
  'Rien pour ce filtre ce jour-là': 'Nothing for this filter on that day',
  'À regarder': 'Needs a look',
  'Échecs': 'Failures',
  'Brouillons TikTok à publier': 'TikTok drafts to post',
  'Vidéos publiées': 'Posted videos',
  'Rien de ce type': 'Nothing of this kind',
  'Rien sur les 14 derniers jours pour « {filter} ».': 'Nothing in the last 14 days for “{filter}”.',
  'Lien de la vidéo {name} (facultatif)': '{name} video link (optional)',
  '« Publié dans l’app » : collez le lien de la vidéo si vous l’avez.': '“Posted in the app”: paste the video link if you have it.',
  'Lien de la vidéo {name} (vide pour le retirer)': '{name} video link (empty to remove it)',
  "Autre vidéo pour cette version.": "Different video for this version.",
  "Dès qu’un message arrive. Par compte : page Comptes.": "As soon as a message arrives. Per account: Accounts page.",
  "{type} de {compte}": "{type} for {compte}",
  "Vidéos, couvertures": "Videos, covers",
  "Où sont gardées les vidéos": "Where videos are kept",
  "Notifications, apparence, langue, sécurité": "Notifications, appearance, language, security",
  "Commentaires, {n} non lus": "Comments, {n} unread",
  "Actualiser {nom}": "Refresh {nom}",
  "Plus d’actions pour {nom}": "More actions for {nom}",
  "La connexion a expiré ou a été retirée : les publications sur ce compte sont en pause jusqu’à la reconnexion.": "The connection expired or was removed: posts on this account are paused until you reconnect.",
  "Activité ({n} non lues)": "Activity ({n} unread)",
  "Non lue": "Unread",
  "Publications, échecs, commentaires, messages et comptes à reconnecter apparaîtront ici.": "Posts, failures, comments, messages and accounts to reconnect will show up here.",
  // Commentaires → Mot-clé (réponses automatiques) et permission « mots-clés » du partage
  "Modifier le mot-clé": "Edit keyword",
  // Références des publications, règles de mot-clé réglées sur le site, « Traité MCP » (docs/CM.md)
  'Traité MCP': 'Done by MCP',
  'Message impossible : la publication n’a pas de valeur pour {k}. Ajoutez-la sur le site.': 'Message unavailable: the post has no value for {k}. Add it on the website.',
  'Le commentaire n’est que le mot (mot exact)': 'The comment is only the word (exact word)',
  'Aussi sur l’étiquette « {f} »': 'Also on the “{f}” flag',
  'Cite la référence {k}': 'Uses the reference {k}',
  'Réglages du site': 'Website settings',
  'Réglages faits sur le site : à modifier sur le site.': 'Set up on the website: edit it on the website.',
  'Citées par les mots-clés ; à modifier sur le site.': 'Used by keywords; edit them on the website.',
}
export default EN
