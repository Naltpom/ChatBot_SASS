// Traductions anglaises (clé = texte français exact passé à t()) : encart « Versions d'essai » de la fiche de
// publication et version affichée dans son aperçu. Les libellés des lignes et « meilleure » viennent de core/apps/content/composer/trial-compare.ts, sans appel t('…') que
// i18n-check puisse y relever.
const EN: Record<string, string> = {
  'Versions d’essai': 'Trial versions',
  'Chiffres des versions d’essai': 'Trial version stats',
  'principale': 'main',
  '{version} sur Instagram': '{version} on Instagram',
  'Afficher {version}': 'Show {version}',
  'affichée': 'shown',
  'Version affichée : {version}': 'Version shown: {version}',
  'Relevé': 'Fetched',
  'Pas encore de chiffres': 'No stats yet',
  'Chiffres Instagram, avec jusqu’à 48 h de retard. Portée estimée par Instagram. Instagram ne donne pas les abonnés gagnés par un Reel.':
    'Instagram stats, up to 48 h late. Reach estimated by Instagram. Instagram does not report followers gained per Reel.',

  // ---- Lignes du tableau et meilleure valeur (core/apps/content/composer/trial-compare.ts)
  'Vues': 'Views',
  'Portée': 'Reach',
  'Temps moyen regardé': 'Average watch time',
  'J’aime': 'Likes',
  'Partages': 'Shares',
  'Enregistrements': 'Saves',
  'Commentaires': 'Comments',
  'meilleure': 'best',
}
export default EN
