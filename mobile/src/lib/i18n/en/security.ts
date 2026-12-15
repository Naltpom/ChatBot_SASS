// Traductions anglaises (clé = texte français exact passé à t()) : refonte « securite ».
const EN: Record<string, string> = {
  // Connexion (apps/accueil/auth/LoginScreen.tsx)
  'Ce compte se vérifie avec une clé d’accès, que l’app ne sait pas utiliser : entrez un code de secours. Ensuite, activez l’empreinte dans Réglages → Sécurité et connexion pour ne plus en avoir besoin.':
    'This account is verified with a passkey, which the app can’t use: enter a backup code. Then turn on fingerprint sign-in in Settings → Security and sign-in so you won’t need one again.',
  'Ce compte se vérifie avec une clé d’accès, que l’app ne sait pas utiliser, et il ne lui reste aucun code de secours. Connectez-vous sur cm.chapote.fr avec votre clé, créez de nouveaux codes (Réglages → Sécurité et connexion), puis revenez ici.':
    'This account is verified with a passkey, which the app can’t use, and it has no backup codes left. Sign in on cm.chapote.fr with your passkey, create new codes (Settings → Security and sign-in), then come back here.',

  // Réglages → Sécurité et connexion (apps/espace/settings/SecurityScreen.tsx)
  'C’est votre seule méthode : la vérification en deux étapes sera désactivée.': 'It’s your only method: two-step verification will be turned off.',
  'Elle ne servira plus pour se connecter.': 'It will no longer be used to sign in.',
  'Se déconnecter de ce téléphone ?': 'Sign out of this phone?',
  'Déconnecter « {nom} » ?': 'Sign out “{nom}”?',
  'Il faudra s’y reconnecter.': 'You’ll need to sign in again there.',
  'Appareil déconnecté.': 'Device signed out.',
  'Appareils connectés': 'Signed-in devices',
  'Déconnecter tous les autres appareils ?': 'Sign out all other devices?',
  'Ce téléphone reste connecté.': 'This phone stays signed in.',
  '{n} appareils déconnectés.': '{n} devices signed out.',
  'Les autres appareils sont déconnectés.': 'Your other devices are signed out.',
  'Ce navigateur redemandera la vérification à la prochaine connexion.': 'This browser will ask for verification at the next sign-in.',
  'Vérification en deux étapes': 'Two-step verification',
  'Protégez votre compte': 'Protect your account',
  'Chapote peut publier sur vos réseaux : avec une deuxième étape, quelqu’un qui connaît votre mot de passe ne peut pas entrer.':
    'Chapote can post to your social accounts: with a second step, someone who knows your password still can’t get in.',
  'Utiliser une application d’authentification': 'Use an authenticator app',
  'Ou ajoutez une clé d’accès (empreinte, visage, Windows Hello) sur le site cm.chapote.fr : Réglages → Sécurité et connexion.':
    'Or add a passkey (fingerprint, face, Windows Hello) on the cm.chapote.fr website: Settings → Security and sign-in.',
  'Obligatoire pour votre compte.': 'Required for your account.',
  'Demandée à la connexion, sauf sur vos appareils de confiance (14 jours).': 'Asked at sign-in, except on your trusted devices (14 days).',
  'Empreinte dans l’app': 'Fingerprint in the app',
  'Activée sur ce téléphone : à la connexion, l’empreinte remplace le code.': 'On for this phone: at sign-in, your fingerprint replaces the code.',
  'À la connexion dans l’app, votre empreinte ou votre visage remplace le code.': 'When you sign in to the app, your fingerprint or face replaces the code.',
  'Windows Hello, Touch ID, empreinte du téléphone : elles s’ajoutent sur le site cm.chapote.fr (Réglages → Sécurité et connexion) et servent à vous connecter sur le site, même sans mot de passe.':
    'Windows Hello, Touch ID, your phone’s fingerprint: add them on the cm.chapote.fr website (Settings → Security and sign-in) to sign in there, even without a password.',
  'Application d’authentification': 'Authenticator app',
  'Activée : un code à 6 chiffres, sans réseau.': 'On: a 6-digit code, works offline.',
  'Un code à 6 chiffres sur votre téléphone, en secours de la clé d’accès.': 'A 6-digit code on your phone, as a backup to your passkey.',
  'Configurer': 'Set up',
  'Plus aucun code : créez-en de nouveaux.': 'No codes left: create new ones.',
  '1 code restant, à usage unique.': '1 code left, single use.',
  '{n} codes restants, à usage unique.': '{n} codes left, single use each.',
  'Nouveaux codes': 'New codes',
  'De nouveaux codes se créent avec votre clé d’accès, sur le site (Réglages → Sécurité et connexion).':
    'New codes are created with your passkey, on the website (Settings → Security and sign-in).',
  'Un appareil que vous ne connaissez pas ? Déconnectez-le, puis changez votre mot de passe.': 'A device you don’t recognize? Sign it out, then change your password.',
  'dernière activité {quand}': 'last active {quand}',
  'Ce téléphone': 'This phone',
  'Cet appareil': 'This device',
  'Appareil de confiance': 'Trusted device',
  'Afficher les {n} autres': 'Show {n} more',
  'Déconnecter tous les autres appareils': 'Sign out all other devices',
  'Appareils de confiance': 'Trusted devices',
  '« C’est mon appareil » se coche à la connexion sur le site : sur ces navigateurs, la vérification en deux étapes n’est redemandée que toutes les 2 semaines.':
    '“This is my device” is checked when signing in on the website: on these browsers, two-step verification is only asked every 2 weeks.',
  'Jusqu’au {date}': 'Until {date}',
  'Compte créé avec Google : pas de mot de passe. Vous pouvez en créer un.': 'Account created with Google: no password. You can create one.',
  'Le changer déconnecte vos autres appareils.': 'Changing it signs out your other devices.',
  'Les anciens codes ne marcheront plus.': 'The old codes will stop working.',
  'Code de l’application d’authentification': 'Authenticator app code',
  'Créer de nouveaux codes': 'Create new codes',
  'Si vous n’avez plus votre clé d’accès ni votre téléphone, un de ces codes vous laisse entrer, une seule fois chacun. Gardez-les en lieu sûr (gestionnaire de mots de passe, papier) : ils ne seront plus affichés.':
    'If you no longer have your passkey or your phone, one of these codes lets you in, once each. Keep them somewhere safe (password manager, paper): they won’t be shown again.',
  // Où une connexion a été ouverte (lib/security-logic.ts appLabel)
  'Application Chapote CM': 'Chapote CM app',
  'Site Chapote CM': 'Chapote CM website',
  // Revue : carte « Protégez vos comptes », empreinte proposée sans double authentification
  'Protégez vos comptes': 'Protect your accounts',
  'Ajoutez une clé d’accès : connexion avec l’empreinte, le visage ou le code de l’appareil, sans mot de passe à retenir.': 'Add a passkey: sign in with your fingerprint, face or device code, no password to remember.',
  'Ajouter une clé d’accès': 'Add a passkey',
  'Protéger votre compte avec l’empreinte ?': 'Protect your account with your fingerprint?',
  'À la connexion, votre empreinte ou votre visage confirmera que c’est bien vous : personne ne pourra entrer avec votre seul mot de passe.': 'When you sign in, your fingerprint or face will confirm it’s really you: nobody can get in with just your password.',
}

export default EN
