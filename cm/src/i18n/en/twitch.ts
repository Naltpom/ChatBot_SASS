// Traductions anglaises (clé = texte français exact passé à t()).
// Chaînes Twitch de Clip Maker (protocut/TwitchSection.tsx), page de retour /twitch/callback (pages/TwitchCallback.tsx)
// et libellés communs de core/twitch.ts.
const EN: Record<string, string> = {
  'Twitch': 'Twitch',
  'Connectez votre chaîne Twitch : Clip Maker pourra lire ses clips et ses streams. La connexion se retire à tout moment.':
    'Connect your Twitch channel: Clip Maker will be able to read its clips and streams. You can remove the connection at any time.',
  'Aucune chaîne Twitch connectée.': 'No Twitch channel connected.',
  'Chaînes Twitch connectées': 'Connected Twitch channels',
  'Connecter Twitch': 'Connect Twitch',
  'Ouverture de Twitch…': 'Opening Twitch…',
  'Adresse de connexion Twitch inattendue.': 'Unexpected Twitch sign-in address.',
  'Déconnecter {name} ?': 'Disconnect {name}?',
  'Clip Maker ne pourra plus lire ses clips ni ses streams. L’autorisation est aussi retirée chez Twitch.':
    'Clip Maker will no longer be able to read its clips or streams. The authorization is also removed on Twitch.',
  'Déconnecter': 'Disconnect',
  'Déconnexion…': 'Disconnecting…',
  'Chaîne Twitch déconnectée.': 'Twitch channel disconnected.',
  'Connectée': 'Connected',
  'À reconnecter': 'Needs reconnecting',
  'Connexion Twitch': 'Twitch connection',
  'Connexion de la chaîne Twitch…': 'Connecting the Twitch channel…',
  'Retour aux réglages de Clip Maker': 'Back to Clip Maker settings',
  'Chaîne Twitch connectée': 'Twitch channel connected',
  'Connexion annulée': 'Connection cancelled',
  'Connexion Twitch interrompue ({reason}).': 'Twitch connection interrupted ({reason}).',
  'Connexion Twitch interrompue : réponse incomplète.': 'Twitch connection interrupted: incomplete response.',
  'La connexion Twitch n’est pas encore disponible.': 'Twitch connection is not available yet.',
  'Trop de tentatives de connexion Twitch : réessayez dans une heure.': 'Too many Twitch connection attempts: try again in an hour.',
  'Lien de connexion Twitch invalide ou expiré : relancez « Connecter Twitch ».': 'Invalid or expired Twitch link: start “Connect Twitch” again.',
  'Twitch a refusé l’autorisation : relancez « Connecter Twitch ».': 'Twitch refused the authorization: start “Connect Twitch” again.',
  'Twitch n’a pas donné l’accès aux clips de la chaîne : reconnectez-la en acceptant toutes les autorisations.':
    'Twitch did not grant access to the channel’s clips: reconnect it and accept every permission.',
  'Chaîne Twitch introuvable.': 'Twitch channel not found.',
  'L’autorisation Twitch a expiré ou a été retirée : reconnectez la chaîne.': 'The Twitch authorization expired or was removed: reconnect the channel.',
  'Trop de requêtes vers Twitch. Réessayez dans quelques minutes.': 'Too many requests to Twitch. Try again in a few minutes.',
  'Twitch ne répond pas pour le moment. Réessayez dans quelques minutes.': 'Twitch is not responding right now. Try again in a few minutes.',
}
export default EN
