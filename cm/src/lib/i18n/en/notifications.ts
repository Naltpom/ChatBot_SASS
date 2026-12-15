// Traductions anglaises (clé = texte français exact passé à t()) : refonte « notifications ».
const EN: Record<string, string> = {
  // Cloche
  'Régler les notifications': 'Notification settings',
  '1 vidéo à terminer dans TikTok': '1 video to finish in TikTok',
  '{n} vidéos à terminer dans TikTok': '{n} videos to finish in TikTok',
  'Elles attendent dans votre boîte TikTok : ouvrez TikTok pour les publier.': 'They are waiting in your TikTok inbox: open TikTok to post them.',
  'Résolue': 'Resolved',
  'Expirée': 'Expired',
  // Notifications du navigateur
  'Notifications bloquées : autorisez-les pour ce site dans les réglages du navigateur.': 'Notifications blocked: allow them for this site in your browser settings.',
  'Le navigateur n’a pas eu votre accord : réessayez et choisissez « Autoriser ».': 'The browser did not get your permission: try again and choose “Allow”.',
  // Page Notifications
  'Les mêmes réglages sur tous vos appareils.': 'The same settings on all your devices.',
  'Ce compte ne fait pas partie de vos comptes : rien à régler pour lui ici.': 'This account is not one of your accounts: there is nothing to set for it here.',
  'La cloche en haut de l’écran garde 30 jours d’historique, même ce que vous coupez ; sa pastille ne compte que ce que vous voulez voir.':
    'The bell at the top of the screen keeps 30 days of history, even what you turn off; its badge only counts what you want to see.',
  'Où vous prévenir': 'Where to notify you',
  'Recevoir ici': 'Receive here',
  'Ce navigateur': 'This browser',
  'Ce navigateur · {name}': 'This browser · {name}',
  'Pas disponible sur ce navigateur': 'Not available on this browser',
  'Pas encore disponible sur Chapote': 'Not available on Chapote yet',
  'Bloquées dans les réglages du navigateur': 'Blocked in the browser settings',
  'Activées, même onglet fermé': 'On, even with the tab closed',
  'Désactivées': 'Off',
  'À ajouter d’abord à l’écran d’accueil': 'Add it to your Home Screen first',
  'Ajoutez Chapote CM à l’écran d’accueil : touchez Partager, puis « Sur l’écran d’accueil ». Ouvrez ensuite Chapote CM depuis son icône pour recevoir les notifications.':
    'Add Chapote CM to your Home Screen: tap Share, then “Add to Home Screen”. Then open Chapote CM from its icon to receive notifications.',
  'Ouvrez cm.chapote.fr dans Safari, puis ajoutez Chapote CM à l’écran d’accueil (Partager → « Sur l’écran d’accueil ») pour recevoir les notifications.':
    'Open cm.chapote.fr in Safari, then add Chapote CM to your Home Screen (Share → “Add to Home Screen”) to receive notifications.',
  'Mettez votre iPhone ou iPad à jour (iOS 16.4 ou plus) pour recevoir les notifications de Chapote CM. La cloche garde tout, et les alertes importantes peuvent arriver par e-mail (ci-dessous).':
    'Update your iPhone or iPad (iOS 16.4 or later) to receive Chapote CM notifications. The bell keeps everything, and important alerts can reach you by email (below).',
  'Ce navigateur ne peut pas recevoir de notifications. La cloche garde tout, et les alertes importantes peuvent arriver par e-mail (ci-dessous).':
    'This browser cannot receive notifications. The bell keeps everything, and important alerts can reach you by email (below).',
  'Vous avez bloqué les notifications pour ce site. Pour les autoriser : cliquez sur l’icône à gauche de l’adresse (cadenas ou réglages), passez « Notifications » sur « Autoriser », puis revenez ici.':
    'You blocked notifications for this site. To allow them: click the icon to the left of the address (padlock or settings), set “Notifications” to “Allow”, then come back here.',
  'C’est fait, vérifier': 'Done, check again',
  'Le navigateur vous demandera votre accord la première fois.': 'The browser will ask for your permission the first time.',
  'Vos autres appareils': 'Your other devices',
  'Téléphone': 'Phone',
  'Navigateur': 'Browser',
  'Téléphone (app Chapote CM)': 'Phone (Chapote CM app)',
  'utilisé {ago}': 'used {ago}',
  'notifications pas autorisées dans l’app': 'notifications not allowed in the app',
  'Prévenir sur {name}': 'Notify on {name}',
  'Avec l’app Chapote CM sur Android, vous êtes aussi prévenu sur votre téléphone.': 'With the Chapote CM app on Android, you are also notified on your phone.',
  'E-mail : {email}. Seulement les alertes que vous cochez ci-dessous, jamais vos commentaires ni vos messages.':
    'Email: {email}. Only the alerts you tick below, never your comments or messages.',
  'Ce qui vous prévient': 'What notifies you',
  'Téléphone : tous vos téléphones. Navigateur : tous vos navigateurs. Réglable même avant d’autoriser un appareil.':
    'Phone: all your phones. Browser: all your browsers. You can set this even before allowing a device.',
  'Cloche et e-mail toujours actifs : sinon les publications de ce compte restent en pause sans que vous le sachiez.':
    'Bell and email always on: otherwise posts on this account stay on hold without you knowing.',
  'Toujours actif': 'Always on',
  // Par compte
  'Pour entendre moins parler d’un compte, ou plus du tout. Les autres suivent le réglage ci-dessus.':
    'To hear less about an account, or nothing at all. The others follow the setting above.',
  'Comme d’habitude': 'As usual',
  'Seulement l’important': 'Only what matters',
  'Aucune': 'None',
  'Personnalisé': 'Custom',
  'D’autres alertes s’ajouteront ici quand vous aurez connecté un compte : commentaires et messages (YouTube, Instagram, Threads, Facebook), vidéos à terminer dans TikTok.': 'More alerts will appear here once you have connected an account: comments and messages (YouTube, Instagram, Threads, Facebook), videos to finish in TikTok.',
  'Personnalisé · 1 coupé': 'Custom · 1 off',
  'Personnalisé · {n} coupés': 'Custom · {n} off',
  'Réglés à part ({n})': 'Set separately ({n})',
  'Sans groupe': 'No group',
  'Tout ce groupe :': 'Whole group:',
  'Afficher {n} de plus': 'Show {n} more',
  'Le réglage ci-dessus.': 'The setting above.',
  'Rien pour ce compte, sauf la cloche et l’e-mail quand il doit être reconnecté.': 'Nothing for this account, except the bell and email when it needs to be reconnected.',
  'Choisissez type par type.': 'Choose type by type.',
  'Notifications de ce compte': 'Notifications for this account',
  'Types de notifications': 'Notification types',
  'Les canaux (téléphone, navigateur, e-mail) restent ceux du réglage général.': 'Channels (phone, browser, email) stay those of the general setting.',
  'Ouvrir la fiche du compte': 'Open the account page',
  'Cloche et e-mail toujours actifs : c’est votre alerte si quelqu’un d’autre se connecte à votre compte.': 'Bell and email always on: it’s your alert if someone else signs in to your account.',
  '{n} brouillons TikTok à publier': '{n} TikTok drafts to post',
  '{platform} à reconnecter': '{platform} to reconnect',
  'À faire': 'To do',
  'Notifications ({n} non lues)': 'Notifications ({n} unread)',
  'Notifications (1 non lue)': 'Notifications (1 unread)',
  'Aucune notification pour l’instant.': 'No notifications yet.',
  '(non lue)': '(unread)',
}

export default EN
