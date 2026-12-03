// Traductions anglaises (clé = texte français exact passé à t()) : refonte « securite ».
const EN: Record<string, string> = {
  // Connexion (app/login.tsx)
  'Ce compte se vérifie avec une clé d’accès, que l’app ne sait pas utiliser : entrez un code de secours. Ensuite, activez l’empreinte dans Réglages → Sécurité et connexion pour ne plus en avoir besoin.':
    'This account is verified with a passkey, which the app can’t use: enter a backup code. Then turn on fingerprint sign-in in Settings → Security and sign-in so you won’t need one again.',
  'Ce compte se vérifie avec une clé d’accès, que l’app ne sait pas utiliser, et il ne lui reste aucun code de secours. Connectez-vous sur cm.chapote.fr avec votre clé, créez de nouveaux codes (Réglages → Sécurité et connexion), puis revenez ici.':
    'This account is verified with a passkey, which the app can’t use, and it has no backup codes left. Sign in on cm.chapote.fr with your passkey, create new codes (Settings → Security and sign-in), then come back here.',

  // Réglages → Sécurité et connexion (app/settings/security.tsx)
  'C’est votre seule méthode : la vérification en deux étapes sera désactivée.': 'It’s your only method: two-step verification will be turned off.',
  'Elle ne servira plus pour se connecter.': 'It will no longer be used to sign in.',
  'Se déconnecter de ce téléphone ?': 'Sign out of this phone?',
  'Déconnecter « {nom} » ?': 'Sign out “{nom}”?',
  'Il faudra s’y reconnecter.': 'You’ll need to sign in again there.',
  'Déconnecter tous les autres appareils ?': 'Sign out all other devices?',
  'Ce téléphone reste connecté.': 'This phone stays signed in.',
  'Ou ajoutez une clé d’accès (empreinte, visage, Windows Hello) sur le site cm.chapote.fr : Réglages → Sécurité et connexion.':
    'Or add a passkey (fingerprint, face, Windows Hello) on the cm.chapote.fr website: Settings → Security and sign-in.',
  'Empreinte dans l’app': 'Fingerprint in the app',
  'Activée sur ce téléphone : à la connexion, l’empreinte remplace le code.': 'On for this phone: at sign-in, your fingerprint replaces the code.',
  'À la connexion dans l’app, votre empreinte ou votre visage remplace le code.': 'When you sign in to the app, your fingerprint or face replaces the code.',
  'Windows Hello, Touch ID, empreinte du téléphone : elles s’ajoutent sur le site cm.chapote.fr (Réglages → Sécurité et connexion) et servent à vous connecter sur le site, même sans mot de passe.':
    'Windows Hello, Touch ID, your phone’s fingerprint: add them on the cm.chapote.fr website (Settings → Security and sign-in) to sign in there, even without a password.',
  'De nouveaux codes se créent avec votre clé d’accès, sur le site (Réglages → Sécurité et connexion).':
    'New codes are created with your passkey, on the website (Settings → Security and sign-in).',
  'dernière activité {quand}': 'last active {quand}',
  '« C’est mon appareil » se coche à la connexion sur le site : sur ces navigateurs, la vérification en deux étapes n’est redemandée que toutes les 2 semaines.':
    '“This is my device” is checked when signing in on the website: on these browsers, two-step verification is only asked every 2 weeks.',
  // Revue : carte « Protégez vos comptes », empreinte proposée sans double authentification
  'Protéger votre compte avec l’empreinte ?': 'Protect your account with your fingerprint?',
  'À la connexion, votre empreinte ou votre visage confirmera que c’est bien vous : personne ne pourra entrer avec votre seul mot de passe.': 'When you sign in, your fingerprint or face will confirm it’s really you: nobody can get in with just your password.',
  // « Se connecter avec Apple » (iPhone, iPad)
  'Apple n’a pas renvoyé de jeton : réessayez.': 'Apple didn’t return a token. Try again.',
}

export default EN
