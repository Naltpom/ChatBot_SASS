// Clip Maker : « Programmer les clips » (série de clips mise dans le planning).
const en: Record<string, string> = {
  'Programmer les clips': 'Schedule the clips',
  'Clips programmés': 'Scheduled clips',
  '{n} clips programmés dans le planning.': '{n} clips scheduled in the planner.',
  '1 clip programmé dans le planning.': '1 clip scheduled in the planner.',
  '{n} clips étaient déjà programmés : rien n’a été doublé.': '{n} clips were already scheduled: nothing was duplicated.',
  '1 clip était déjà programmé : rien n’a été doublé.': '1 clip was already scheduled: nothing was duplicated.',
  '{title} : {error}': '{title}: {error}',

  '{n} clips créés.': '{n} clips created.',
  '1 clip créé.': '1 clip created.',
  'Aucun clip créé pour l’instant : validez des clips dans le studio.': 'No clip created yet: approve clips in the studio.',
  '{n} pas encore créés : validez-les pour les programmer.': '{n} not created yet: approve them to schedule them.',
  '1 pas encore créé : validez-le pour le programmer.': '1 not created yet: approve it to schedule it.',
  'Chaque clip devient une publication du planning, avec son titre, sa légende et ses hashtags.':
    'Each clip becomes a post in the planner, with its title, caption and hashtags.',

  'Lecture des comptes…': 'Loading accounts…',
  'Aucun compte vidéo connecté : connectez TikTok, YouTube, Instagram ou une Page Facebook dans « Comptes ».':
    'No video account connected: connect TikTok, YouTube, Instagram or a Facebook Page in “Accounts”.',
  'Autre espace : une publication appartient à un seul espace': 'Other space: a post belongs to a single space',

  'À': 'To',
  'À partir du': 'Starting on',
  'Vidéos par jour': 'Videos per day',
  'Une vidéo de moins par jour': 'One fewer video per day',
  'Une vidéo de plus par jour': 'One more video per day',
  'Ordre': 'Order',
  'Meilleures notes d’abord': 'Best scores first',
  'Ordre de la vidéo': 'Video order',
  'Lecture de ce qui est déjà prévu…': 'Loading what is already scheduled…',
  'Rien n’est encore prévu sur ces comptes.': 'Nothing is scheduled on these accounts yet.',
  'Déjà prévu à partir du {day} : {n} publications.': 'Already scheduled from {day}: {n} posts.',
  'Déjà prévu à partir du {day} : 1 publication.': 'Already scheduled from {day}: 1 post.',
  'Dernière le {day}.': 'Last one on {day}.',
  'Au moins {n} par jour jusqu’au {day}.': 'At least {n} a day until {day}.',
  'Aucun jour n’a encore {n} vidéos.': 'No day has {n} videos yet.',
  'Avec ce qui est déjà prévu': 'With what is already scheduled',
  'À la suite': 'After it',
  'Compléter jusqu’à {n}/jour': 'Fill up to {n}/day',

  'Réglages par réseau (pour toute la série)': 'Settings per network (for the whole series)',
  'Titre, légende et hashtags : ceux de chaque clip, pour tous les réseaux ; les textes saisis ci-dessous ne servent pas. Miniature : choisie par chaque réseau. Reel d’essai : sans version en plus.':
    'Title, caption and hashtags: those of each clip, for every network; texts typed below are not used. Thumbnail: chosen by each network. Trial reel: no extra version.',
  'Une série n’a pas d’image de couverture : chaque réseau la choisit dans chaque clip.':
    'A series has no cover image: each network picks it from each clip.',
  'réglages en cours de lecture…': 'loading the settings…',

  'Aperçu ({n} publications)': 'Preview ({n} posts)',
  'Aperçu (1 publication)': 'Preview (1 post)',
  'note {n}': 'score {n}',
  'déjà programmé le {day}': 'already scheduled on {day}',
  'déjà publié': 'already posted',
  'retiré du planning': 'removed from the planner',
  'en brouillon dans le planning': 'still a draft in the planner',
  'en échec dans le planning': 'failed in the planner',
  'à terminer à la main dans le planning': 'to finish by hand in the planner',
  'Heure de « {title} »': 'Time of “{title}”',
  'pas de créneau': 'no slot',
  'Ne pas programmer « {title} »': 'Do not schedule “{title}”',
  'Du {from} au {to} · heures de votre appareil.': 'From {from} to {to} · times of your device.',
  'Remettre les {n} clips retirés': 'Put back the {n} removed clips',
  'Remettre le clip retiré': 'Put back the removed clip',
  '{account} : {problem}': '{account}: {problem}',

  'Envoi du clip {n} / {total}…': 'Sending clip {n} / {total}…',
  'Programmation…': 'Scheduling…',
  'Programmer {n} clips': 'Schedule {n} clips',
  'Programmer 1 clip': 'Schedule 1 clip',
  'Non envoyé : la place n’a pas été libérée.': 'Not sent: space was not freed.',
}
export default en
