// FICHIER COPIÉ depuis shared/cm-core/i18n-en-notifications.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Traductions anglaises COMMUNES au site et à l'app (clé = texte français exact passé à t()).
// Ici : notifications (cloche, page, navigateur, par compte).
// Ne modifiez que shared/cm-core/ (`node shared/sync.mjs` recopie). Une clé ne figure que dans un fichier i18n-en-*.ts,
// et les dictionnaires propres des projets (src/i18n/en/*.ts) ne la répètent pas : `npm run i18n:check` le vérifie.
const EN: Record<string, string> = {
  // Cloche et notifications du navigateur
  'Notifications': 'Notifications',
  'Vidéo publiée': 'Video posted',
  'Échec de publication': 'Post failed',

  // Cloche
  'Régler les notifications': 'Notification settings',

  // Page Notifications
  'Les mêmes réglages sur tous vos appareils.': 'The same settings on all your devices.',
  'Ce compte ne fait pas partie de vos comptes : rien à régler pour lui ici.': 'This account is not one of your accounts: there is nothing to set for it here.',
  'La cloche en haut de l’écran garde 30 jours d’historique, même ce que vous coupez ; sa pastille ne compte que ce que vous voulez voir.': 'The bell at the top of the screen keeps 30 days of history, even what you turn off; its badge only counts what you want to see.',
  'Où vous prévenir': 'Where to notify you',
  'Recevoir ici': 'Receive here',
  'Désactivées': 'Off',

  // iPhone / iPad : notifications seulement dans l'app web ajoutée à l'écran d'accueil (cm/src/pwa.ts)
  'Vos autres appareils': 'Your other devices',
  'Téléphone': 'Phone',
  'Navigateur': 'Browser',
  'Téléphone (app Chapote CM)': 'Phone (Chapote CM app)',
  'utilisé {ago}': 'used {ago}',
  'notifications pas autorisées dans l’app': 'notifications not allowed in the app',
  'Prévenir sur {name}': 'Notify on {name}',
  'E-mail : {email}. Seulement les alertes que vous cochez ci-dessous, jamais vos commentaires ni vos messages.': 'Email: {email}. Only the alerts you tick below, never your comments or messages.',
  'Ce qui vous prévient': 'What notifies you',
  'Téléphone : tous vos téléphones. Navigateur : tous vos navigateurs. Réglable même avant d’autoriser un appareil.': 'Phone: all your phones. Browser: all your browsers. You can set this even before allowing a device.',
  'Cloche et e-mail toujours actifs : sinon les publications de ce compte restent en pause sans que vous le sachiez.': 'Bell and email always on: otherwise posts on this account stay on hold without you knowing.',

  // Par compte
  'Pour entendre moins parler d’un compte, ou plus du tout. Les autres suivent le réglage ci-dessus.': 'To hear less about an account, or nothing at all. The others follow the setting above.',
  'Comme d’habitude': 'As usual',
  'Seulement l’important': 'Only what matters',
  'Aucune': 'None',
  'Personnalisé': 'Custom',
  'Personnalisé · 1 coupé': 'Custom · 1 off',
  'Personnalisé · {n} coupés': 'Custom · {n} off',
  'Réglés à part ({n})': 'Set separately ({n})',
  'Tout ce groupe :': 'Whole group:',
  'Le réglage ci-dessus.': 'The setting above.',
  'Rien pour ce compte, sauf la cloche et l’e-mail quand il doit être reconnecté.': 'Nothing for this account, except the bell and email when it needs to be reconnected.',
  'Choisissez type par type.': 'Choose type by type.',
  'Les canaux (téléphone, navigateur, e-mail) restent ceux du réglage général.': 'Channels (phone, browser, email) stay those of the general setting.',
  'Ouvrir la fiche du compte': 'Open the account page',
  'Cloche et e-mail toujours actifs : c’est votre alerte si quelqu’un d’autre se connecte à votre compte.': 'Bell and email always on: it’s your alert if someone else signs in to your account.',
}
export default EN
