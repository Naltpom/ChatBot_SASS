// Traductions anglaises (clé = texte français exact passé à t()) : refonte « notifications ».
const EN: Record<string, string> = {
  // Activité
  'Régler les notifications': 'Notification settings',
  'À terminer dans TikTok': 'Finish in TikTok',
  'Les vidéos publiées, les échecs et les vidéos à terminer dans TikTok apparaîtront ici.': 'Posted videos, failures and videos to finish in TikTok will show up here.',
  // Écran Notifications
  'Les mêmes réglages sur tous vos appareils.': 'The same settings on all your devices.',
  'Ce compte ne fait pas partie de vos comptes : rien à régler pour lui ici.': 'This account is not one of your accounts: there is nothing to set for it here.',
  'La cloche en haut de l’écran garde 30 jours d’historique, même ce que vous coupez ; sa pastille ne compte que ce que vous voulez voir.':
    'The bell at the top of the screen keeps 30 days of history, even what you turn off; its badge only counts what you want to see.',
  'Où vous prévenir': 'Where to notify you',
  'Recevoir ici': 'Receive here',
  'Ce téléphone': 'This phone',
  'Pas disponible ici': 'Not available here',
  'Refusées dans les réglages du téléphone': 'Refused in the phone settings',
  'Activées': 'On',
  'Désactivées': 'Off',
  'Les notifications de Chapote CM sont refusées sur ce téléphone. Ouvrez les réglages du téléphone, autorisez « Notifications », puis revenez ici.':
    'Chapote CM notifications are refused on this phone. Open the phone settings, allow “Notifications”, then come back here.',
  'Ouvrir les réglages du téléphone': 'Open phone settings',
  'Le téléphone vous demandera votre accord la première fois.': 'The phone will ask for your permission the first time.',
  'Vos autres appareils': 'Your other devices',
  'Navigateur': 'Browser',
  'Téléphone (app Chapote CM)': 'Phone (Chapote CM app)',
  'utilisé {ago}': 'used {ago}',
  'notifications pas autorisées dans l’app': 'notifications not allowed in the app',
  'Prévenir sur {name}': 'Notify on {name}',
  'E-mail : {email}. Seulement les alertes que vous cochez ci-dessous, jamais vos commentaires ni vos messages.':
    'Email: {email}. Only the alerts you tick below, never your comments or messages.',
  'Ce qui vous prévient': 'What notifies you',
  'Téléphone : tous vos téléphones. Navigateur : tous vos navigateurs. Réglable même avant d’autoriser un appareil.':
    'Phone: all your phones. Browser: all your browsers. You can set this even before allowing a device.',
  'Cloche et e-mail toujours actifs : sinon les publications de ce compte restent en pause sans que vous le sachiez.':
    'Bell and email always on: otherwise posts on this account stay on hold without you knowing.',
  // Par compte
  'Par compte': 'Per account',
  'Pour entendre moins parler d’un compte, ou plus du tout. Les autres suivent le réglage ci-dessus.':
    'To hear less about an account, or nothing at all. The others follow the setting above.',
  'Comme d’habitude': 'As usual',
  'Seulement l’important': 'Only what matters',
  'Aucune': 'None',
  'Personnalisé': 'Custom',
  'Connectez un compte : ses publications, échecs et commentaires apparaîtront ici, à régler de la même façon.':
    'Connect an account: its posts, failures and comments will show up here, set the same way.',
  'Personnalisé · 1 coupé': 'Custom · 1 off',
  'Personnalisé · {n} coupés': 'Custom · {n} off',
  'Réglés à part ({n})': 'Set separately ({n})',
  'Aucun compte ne correspond.': 'No account matches.',
  'Sans groupe': 'No group',
  'Tout ce groupe :': 'Whole group:',
  'Afficher {n} de plus': 'Show {n} more',
  'Le réglage ci-dessus.': 'The setting above.',
  'Rien pour ce compte, sauf la cloche et l’e-mail quand il doit être reconnecté.': 'Nothing for this account, except the bell and email when it needs to be reconnected.',
  'Choisissez type par type.': 'Choose type by type.',
  'Notifications de ce compte': 'Notifications for this account',
  'Les canaux (téléphone, navigateur, e-mail) restent ceux du réglage général.': 'Channels (phone, browser, email) stay those of the general setting.',
  'Ouvrir la fiche du compte': 'Open the account page',
  'Cloche et e-mail toujours actifs : c’est votre alerte si quelqu’un d’autre se connecte à votre compte.': 'Bell and email always on: it’s your alert if someone else signs in to your account.',
  // Rappel « Story à faire » (features/planning/story.ts)
  'Partager en story': 'Share to story',
  'Ouvrir Instagram': 'Open Instagram',
  'Instagram va s’ouvrir sur le reel. Vérifiez que vous êtes bien sur {account} (appui long sur votre photo de profil pour changer de compte), puis ✈️ → « Ajouter à votre story ».':
    'Instagram will open on the reel. Check you’re on {account} (long-press your profile photo to switch accounts), then ✈️ → “Add to your story”.',
  'Instagram va s’ouvrir sur le reel. Vérifiez que vous êtes sur le bon compte, puis ✈️ → « Ajouter à votre story ».':
    'Instagram will open on the reel. Check you’re on the right account, then ✈️ → “Add to your story”.',
}

export default EN
