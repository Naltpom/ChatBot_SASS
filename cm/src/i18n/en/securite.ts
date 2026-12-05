// Traductions anglaises (clé = texte français exact passé à t()) : refonte « securite ».
const EN: Record<string, string> = {
  // Connexion, vérification en deux étapes (pages/auth)
  'Vérification annulée.': 'Verification cancelled.',
  'Activez d’abord la vérification en deux étapes.': 'Turn on two-step verification first.',
  'Confirmez que c’est vous': 'Confirm it’s you',
  'Cette action demande votre second facteur, même sur un appareil de confiance.': 'This action needs your second step, even on a trusted device.',
  'Clé d’accès non reconnue. Connectez-vous avec votre e-mail, puis ajoutez une clé dans Réglages → Sécurité et connexion.':
    'Passkey not recognized. Sign in with your email, then add a passkey in Settings → Security and sign-in.',
  'Votre session a expiré : reconnectez-vous, vous retrouverez la page où vous étiez.': 'Your session expired. Sign in again to get back to the page you were on.',
  'Se connecter avec une clé d’accès': 'Sign in with a passkey',
  'Clé d’accès non reconnue pour ce compte.': 'Passkey not recognized for this account.',
  'Ce compte se vérifie avec une clé d’accès, que ce navigateur ne sait pas utiliser. Ouvrez Chapote dans un navigateur récent (Chrome, Safari, Edge, Firefox).':
    'This account is verified with a passkey, which this browser can’t use. Open Chapote in a recent browser (Chrome, Safari, Edge, Firefox).',
  'Confirmez avec votre clé d’accès : empreinte, visage ou code de votre appareil.': 'Confirm with your passkey: fingerprint, face or your device’s PIN.',
  'Utiliser ma clé d’accès': 'Use my passkey',
  'C’est mon appareil : ne plus demander pendant 14 jours': 'This is my device: don’t ask again for 14 days',
  'Saisir un code à la place': 'Enter a code instead',

  // Réglages → Sécurité et connexion
  'QR code à scanner avec l’application d’authentification': 'QR code to scan with the authenticator app',
  'Vos codes de secours': 'Your backup codes',
  'Si vous n’avez plus votre clé d’accès ni votre téléphone, un de ces codes vous laisse entrer, une seule fois chacun. Gardez-les en lieu sûr (gestionnaire de mots de passe, papier) : ils ne seront plus affichés.':
    'If you no longer have your passkey or your phone, one of these codes lets you in, once each. Keep them somewhere safe (password manager, paper): they won’t be shown again.',
  'Je les ai notés': 'I’ve saved them',
  'Clé copiée': 'Key copied',
  'Cet appareil a déjà une clé d’accès pour ce compte.': 'This device already has a passkey for this account.',
  'Clé d’accès « {name} » ajoutée.': 'Passkey “{name}” added.',
  'Retirer « {name} » ? C’est votre seule méthode : la vérification en deux étapes sera désactivée.':
    'Remove “{name}”? It’s your only method: two-step verification will be turned off.',
  'Application d’authentification activée.': 'Authenticator app turned on.',
  'Application d’authentification désactivée.': 'Authenticator app turned off.',
  'Se déconnecter de cet appareil ?': 'Sign out of this device?',
  'Déconnecter « {name} » ? Il faudra s’y reconnecter.': 'Sign out “{name}”? You’ll need to sign in again there.',
  'Déconnecter tous les autres appareils ? Celui-ci reste connecté.': 'Sign out all other devices? This one stays signed in.',
  '{n} appareils déconnectés.': '{n} devices signed out.',
  'Les autres appareils sont déconnectés.': 'Your other devices are signed out.',
  'Ce navigateur redemandera la vérification à la prochaine connexion.': 'This browser will ask for verification at the next sign-in.',
  '1. Dans votre application d’authentification (Google Authenticator, Microsoft Authenticator, 1Password…), ajoutez un compte : scannez ce QR code, ou saisissez cette clé.':
    '1. In your authenticator app (Google Authenticator, Microsoft Authenticator, 1Password…), add an account: scan this QR code, or enter this key.',
  '2. Code à 6 chiffres affiché par l’application': '2. 6-digit code shown by the app',
  'Vérification en deux étapes': 'Two-step verification',
  'Protégez votre compte': 'Protect your account',
  'Chapote peut publier sur vos réseaux : avec une deuxième étape, quelqu’un qui connaît votre mot de passe ne peut pas entrer.':
    'Chapote can post to your social accounts: with a second step, someone who knows your password still can’t get in.',
  'Ajouter une clé d’accès': 'Add a passkey',
  'Votre empreinte, votre visage ou Windows Hello : rien à retenir, et elle sert aussi à vous connecter sans mot de passe.':
    'Your fingerprint, your face or Windows Hello: nothing to remember, and it also lets you sign in without a password.',
  'Utiliser une application d’authentification': 'Use an authenticator app',
  'Obligatoire pour votre compte.': 'Required for your account.',
  'Demandée à la connexion, sauf sur vos appareils de confiance (14 jours).': 'Asked at sign-in, except on your trusted devices (14 days).',
  'Ajoutée {ago}': 'Added {ago}',
  'Ajouter une autre clé d’accès': 'Add another passkey',
  'Ce navigateur ne sait pas créer de clé d’accès.': 'This browser can’t create passkeys.',
  'Application d’authentification': 'Authenticator app',
  'Activée : un code à 6 chiffres, sans réseau.': 'On: a 6-digit code, works offline.',
  'Un code à 6 chiffres sur votre téléphone, en secours de la clé d’accès.': 'A 6-digit code on your phone, as a backup to your passkey.',
  'Configurer': 'Set up',
  'Codes de secours': 'Backup codes',
  'Plus aucun code : créez-en de nouveaux.': 'No codes left: create new ones.',
  '1 code restant, à usage unique.': '1 code left, single use.',
  '{n} codes restants, à usage unique.': '{n} codes left, single use each.',
  'Nouveaux codes': 'New codes',
  'Appareils connectés · {n}': 'Connected devices · {n}',
  'Un appareil que vous ne connaissez pas ? Déconnectez-le, puis changez votre mot de passe.': 'A device you don’t recognize? Sign it out, then change your password.',
  'Cet appareil': 'This device',
  'Appareil de confiance': 'Trusted device',
  'dernière activité {ago}': 'last active {ago}',
  'Afficher les {n} autres': 'Show {n} more',
  'Déconnecter tous les autres appareils': 'Sign out all other devices',
  'Appareils de confiance': 'Trusted devices',
  '« C’est mon appareil » coché à la connexion : sur ces navigateurs, la vérification en deux étapes n’est redemandée que toutes les 2 semaines.':
    '“This is my device” was checked at sign-in: on these browsers, two-step verification is only asked every 2 weeks.',
  'Jusqu’au {date}': 'Until {date}',
  'Compte créé avec Google : pas de mot de passe. Vous pouvez en créer un.': 'Account created with Google: no password. You can create one.',
  'Compte créé avec Apple : la connexion passe par Apple, sans mot de passe.': 'Account created with Apple: you sign in with Apple, without a password.',
  'Le changer déconnecte vos autres appareils.': 'Changing it signs out your other devices.',
  'Changer': 'Change',
  'Désactiver l’application d’authentification': 'Turn off the authenticator app',
  'Vos clés d’accès restent actives.': 'Your passkeys stay active.',
  'La vérification en deux étapes sera désactivée : votre mot de passe suffira pour entrer.': 'Two-step verification will be turned off: your password alone will let you in.',
  'Créer de nouveaux codes': 'Create new codes',
  'Les anciens codes ne marcheront plus.': 'The old codes will stop working.',
  // Où une connexion a été ouverte (securite-logic.ts appLabel)
  'Application Chapote CM': 'Chapote CM app',
  'Site Chapote CM': 'Chapote CM website',
  // Revue : carte « Protégez vos comptes » (Planning)
  'Protégez vos comptes': 'Protect your accounts',
  'Ajoutez une clé d’accès : connexion avec l’empreinte, le visage ou le code de l’appareil, sans mot de passe à retenir.': 'Add a passkey: sign in with your fingerprint, face or device code, no password to remember.',
  'Se déconnecter de partout': 'Sign out everywhere',
  'chapote.fr, music et cm sur cet appareil': 'chapote.fr, music and cm on this device',
}

export default EN
