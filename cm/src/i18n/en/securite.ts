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
  '1. Dans votre application d’authentification (Google Authenticator, Microsoft Authenticator, 1Password…), ajoutez un compte : scannez ce QR code, ou saisissez cette clé.':
    '1. In your authenticator app (Google Authenticator, Microsoft Authenticator, 1Password…), add an account: scan this QR code, or enter this key.',
  '2. Code à 6 chiffres affiché par l’application': '2. 6-digit code shown by the app',
  'Votre empreinte, votre visage ou Windows Hello : rien à retenir, et elle sert aussi à vous connecter sans mot de passe.':
    'Your fingerprint, your face or Windows Hello: nothing to remember, and it also lets you sign in without a password.',
  'Ajoutée {ago}': 'Added {ago}',
  'Ajouter une autre clé d’accès': 'Add another passkey',
  'Ce navigateur ne sait pas créer de clé d’accès.': 'This browser can’t create passkeys.',
  'dernière activité {ago}': 'last active {ago}',
  '« C’est mon appareil » coché à la connexion : sur ces navigateurs, la vérification en deux étapes n’est redemandée que toutes les 2 semaines.':
    '“This is my device” was checked at sign-in: on these browsers, two-step verification is only asked every 2 weeks.',
  'Désactiver l’application d’authentification': 'Turn off the authenticator app',
  'Vos clés d’accès restent actives.': 'Your passkeys stay active.',
  'La vérification en deux étapes sera désactivée : votre mot de passe suffira pour entrer.': 'Two-step verification will be turned off: your password alone will let you in.',
  // « Se connecter avec Apple » (components/AppleButton.tsx, Réglages)
  'Continuer avec Apple': 'Continue with Apple',
  'S’inscrire avec Apple': 'Sign up with Apple',
  'Connexion avec Apple indisponible pour le moment : utilisez votre e-mail.': 'Sign in with Apple is unavailable right now: use your email.',
  'Connexion avec Apple impossible : réessayez ou utilisez votre e-mail.': 'Couldn’t sign in with Apple: try again or use your email.',
  'Réponse d’Apple inattendue : réessayez.': 'Unexpected response from Apple. Try again.',
  'Connexion Apple': 'Apple sign-in',
  'Vous vous connectez avec Apple ({email}).': 'You sign in with Apple ({email}).',
  // « Se déconnecter de partout » (Réglages > Sécurité)
  'Se déconnecter de partout': 'Sign out everywhere',
  'chapote.fr, music et cm sur cet appareil': 'chapote.fr, music and cm on this device',
}

export default EN
