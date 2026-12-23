// Traductions anglaises (clé = texte français exact passé à t()) : refonte « admin » (Quoi de neuf, bandeau
// « Nos conditions évoluent »). Mêmes textes que le site (cm/src/lib/i18n/en/admin.ts).
const EN: Record<string, string> = {
  // ---- Feuille « Moi »
  '{n} nouveauté': '{n} update',
  '{n} nouveautés': '{n} updates',

  // ---- Quoi de neuf
  'Les nouveautés de Chapote CM, les plus récentes d’abord.': 'What’s new in Chapote CM, most recent first.',
  'Rien de nouveau pour l’instant': 'Nothing new yet',
  'Lire l’article': 'Read the article',
  'Toutes les nouveautés': 'All updates',
  'Voir les nouveautés': 'See the updates',
  'Nouveauté introuvable': 'Update not found',
  'Une nouveauté est disponible': 'Something new is available',
  '{n} nouveautés sont disponibles': '{n} updates are available',
  'Mettre la vidéo en pause': 'Pause the video',
  'Lire la vidéo': 'Play the video',
  'Les nouveautés de Chapote CM s’afficheront ici dès leur sortie.': 'New Chapote CM features will show up here as soon as they are out.',
  'Nouveau': 'New',

  // ---- Bandeau « Nos conditions évoluent »
  'Nos conditions évoluent': 'Our terms are changing',
  '{title} : nouvelle version le {date}': '{title}: new version on {date}',
  '{title} : nouvelle version en vigueur depuis le {date}': '{title}: new version in effect since {date}',
  'Lire': 'Read',
  'Lire : {title}': 'Read: {title}',
  'J’accepte': 'I accept',
  'Ajout': 'Added',
  'Personne ne correspond à « {q} ».': 'No one matches “{q}”.',
  '{nom}, {role}. Modifier': '{nom}, {role}. Edit',
  'Aucun compte': 'No accounts',
  'Affiché : {label}. Changer': 'Showing: {label}. Change',
  'Comptes connectés': 'Connected accounts',
}

export default EN
