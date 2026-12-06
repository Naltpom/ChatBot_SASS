// Clip Maker : onglet « Nouveau » (recherche, thèmes, filtres, résultats) et feuille « Nouveau projet ».
const en: Record<string, string> = {
  'Sujet ou lien d’une vidéo': 'Topic or video link',
  'Chercher': 'Search',
  'Thèmes': 'Themes',
  'Pays': 'Country',
  'Tri': 'Sort',
  'Date de mise en ligne': 'Upload date',
  'Français': 'French',
  'Monde (anglais)': 'World (English)',
  'Plus vues': 'Most viewed',
  'Pertinence': 'Relevance',
  'Plus récentes': 'Most recent',
  'Plus de 4 min': 'Over 4 min',
  'Toutes durées': 'Any length',
  '4 à 20 min': '4 to 20 min',
  'Plus de 20 min': 'Over 20 min',
  'Moins de 4 min': 'Under 4 min',
  'Cette semaine': 'This week',
  'Toutes dates': 'Any date',
  'Ce mois-ci': 'This month',
  'Importer une vidéo du téléphone': 'Import a video from the phone',
  '{label} · vidéos populaires du moment ({country}), toutes licences : vérifiez-la avant de publier':
    '{label} · popular videos right now ({country}), any licence: check it before publishing',
  '{label} · les plus vues': '{label} · most viewed',
  'Résultats': 'Results',
  'Aucun résultat.': 'No results.',
  'Aucun résultat en Creative Commons : retirez ce filtre ou élargissez la date.': 'No Creative Commons results: remove this filter or widen the date.',

  'Vidéo sans titre': 'Untitled video',
  'il y a {n} j': '{n} d ago',
  'Déjà un projet · {status} · ouvrir': 'Already a project · {status} · open',
  'Déjà un projet · {status} · 1 clip · ouvrir': 'Already a project · {status} · 1 clip · open',
  'Déjà un projet · {status} · {n} clips · ouvrir': 'Already a project · {status} · {n} clips · open',

  'Nouveau projet': 'New project',
  'Fichier illisible': 'Unreadable file',
  'La taille de cette vidéo est inconnue : choisissez-en une autre.': 'This video’s size is unknown: choose another one.',
  'Fichier importé': 'Imported file',
  'Lecture de la fiche (vues, licence, moments les plus revus)…': 'Reading the video details (views, licence, most replayed moments)…',
  'Pas de courbe d’audience pour cette vidéo (trop peu vue, ou hors YouTube) : Claude s’appuiera sur le texte seul.':
    'No audience curve for this video (too few views, or not on YouTube): Claude will rely on the text alone.',
  'Sans clé Anthropic (onglet Réglages), les clips sont choisis aux pics d’audience, sans IA.':
    'Without an Anthropic key (Settings tab), clips are picked at the audience peaks, without AI.',
  'Modèle pour la sélection des moments': 'Model for picking the moments',
  'J’ai déjà le fichier de cette vidéo': 'I already have this video’s file',
  'Fichier : {name} ({size})': 'File: {name} ({size})',
  'Ton fichier sert de vidéo ; la fiche YouTube (vues, courbe d’audience) est gardée.':
    'Your file is used as the video; the YouTube details (views, audience curve) are kept.',
  'Téléchargée ailleurs ? Envoie-la : pas de téléchargement par le serveur, la fiche YouTube est gardée.':
    'Downloaded elsewhere? Send it: no download by the server, the YouTube details are kept.',
  'Lancer le découpage': 'Start cutting',
  'Import du fichier': 'File import',
  'Import : {pct} % de {size}. Gardez l’app ouverte.': 'Import: {pct}% of {size}. Keep the app open.',
  'Serveur momentanément injoignable (mise à jour ?) : l’import reprend tout seul dès son retour.':
    'Server briefly unreachable (update?): the import resumes on its own as soon as it is back.',
  'Une vidéo du téléphone : Clip Maker en tire les meilleurs moments, en clips verticaux sous-titrés.':
    'A video from the phone: Clip Maker picks its best moments and turns them into captioned vertical clips.',
}
export default en
