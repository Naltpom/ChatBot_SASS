// Traductions anglaises (clé = texte français exact passé à t()) : refonte « notifications ».
const EN: Record<string, string> = {
  // Cloche
  '1 vidéo à terminer dans TikTok': '1 video to finish in TikTok',
  '{n} vidéos à terminer dans TikTok': '{n} videos to finish in TikTok',
  'Elles attendent dans votre boîte TikTok : ouvrez TikTok pour les publier.': 'They are waiting in your TikTok inbox: open TikTok to post them.',
  // Notifications du navigateur
  'Notifications bloquées : autorisez-les pour ce site dans les réglages du navigateur.': 'Notifications blocked: allow them for this site in your browser settings.',
  'Le navigateur n’a pas eu votre accord : réessayez et choisissez « Autoriser ».': 'The browser did not get your permission: try again and choose “Allow”.',
  // Page Notifications
  'Ce navigateur': 'This browser',
  'Ce navigateur · {name}': 'This browser · {name}',
  'Pas disponible sur ce navigateur': 'Not available on this browser',
  'Pas encore disponible sur Chapote': 'Not available on Chapote yet',
  'Bloquées dans les réglages du navigateur': 'Blocked in the browser settings',
  'Activées, même onglet fermé': 'On, even with the tab closed',
  // iPhone / iPad : notifications seulement dans l'app web ajoutée à l'écran d'accueil (cm/src/pwa.ts)
  'Après l’ajout à l’écran d’accueil': 'After adding to the Home Screen',
  'Ajoutez Chapote CM à l’écran d’accueil (Partager → Sur l’écran d’accueil), puis ouvrez-le depuis son icône pour recevoir les notifications.':
    'Add Chapote CM to your Home Screen (Share → Add to Home Screen), then open it from its icon to receive notifications.',
  'Mettez votre iPhone ou iPad à jour (iOS 16.4 ou plus) pour recevoir les notifications de Chapote CM. La cloche garde tout, et les alertes importantes peuvent arriver par e-mail (ci-dessous).':
    'Update your iPhone or iPad (iOS 16.4 or later) to receive Chapote CM notifications. The bell keeps everything, and important alerts can reach you by email (below).',
  'Sur l’écran d’accueil pour les recevoir': 'On the Home Screen to receive them',
  'Ce navigateur ne peut pas recevoir de notifications. La cloche garde tout, et les alertes importantes peuvent arriver par e-mail (ci-dessous).':
    'This browser cannot receive notifications. The bell keeps everything, and important alerts can reach you by email (below).',
  'Vous avez bloqué les notifications pour ce site. Pour les autoriser : cliquez sur l’icône à gauche de l’adresse (cadenas ou réglages), passez « Notifications » sur « Autoriser », puis revenez ici.':
    'You blocked notifications for this site. To allow them: click the icon to the left of the address (padlock or settings), set “Notifications” to “Allow”, then come back here.',
  'C’est fait, vérifier': 'Done, check again',
  'Le navigateur vous demandera votre accord la première fois.': 'The browser will ask for your permission the first time.',
  'Avec l’app Chapote CM sur Android, vous êtes aussi prévenu sur votre téléphone.': 'With the Chapote CM app on Android, you are also notified on your phone.',
  'Toujours actif': 'Always on',
  // Par compte
  'D’autres alertes s’ajouteront ici quand vous aurez connecté un compte : commentaires et messages (YouTube, Instagram, Threads, Facebook), vidéos à terminer dans TikTok.': 'More alerts will appear here once you have connected an account: comments and messages (YouTube, Instagram, Threads, Facebook), videos to finish in TikTok.',
  'Types de notifications': 'Notification types',
}

export default EN
