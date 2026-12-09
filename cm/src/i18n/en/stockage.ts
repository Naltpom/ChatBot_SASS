// Traductions anglaises (clé = texte français exact passé à t()) : stockage Chapote (textes de
// shared/cm-core/storage.ts, STORAGE_TEXTS, puis interface du site : Réglages → Stockage, bandeau, dépôt refusé).
const EN: Record<string, string> = {
  'Pendant la bêta, le stockage est sans limite pour tout ce que vous programmez.': 'During the beta, storage is unlimited for everything you schedule.',
  '{used} utilisés': '{used} used',
  '{used} utilisés sur {quota}': '{used} used of {quota}',
  'Presque plein': 'Almost full',
  'Plein': 'Full',
  'Si la place manque, ces médias partiront en premier': 'If space runs out, these media will go first',
  'Seuls les médias publiés depuis plus de 72 h partent, les plus anciens d’abord. Couverture, légende, statistiques et liens restent.': 'Only media published more than 72 hours ago are removed, oldest first. Cover, caption, stats and links stay.',
  'Publication sans titre': 'Untitled post',
  'Espace plein : les médias les plus anciens déjà publiés pourront être supprimés à partir du {date}.': 'Storage full: the oldest media already published may be deleted from {date}.',
  'Espace plein : les médias les plus anciens déjà publiés peuvent être supprimés dès maintenant.': 'Storage full: the oldest media already published may be deleted now.',
  '1 tiroir dépasse ce quota ({over} en trop). Les médias les plus anciens publiés pourront être supprimés après un préavis de {days} jours. Confirmer ?': '1 drawer exceeds this quota ({over} over). The oldest published media may be deleted after a {days}-day notice. Confirm?',
  '{n} tiroirs dépassent ce quota ({over} en trop). Les médias les plus anciens publiés pourront être supprimés après un préavis de {days} jours. Confirmer ?': '{n} drawers exceed this quota ({over} over). The oldest published media may be deleted after a {days}-day notice. Confirm?',

  'Stockage Chapote': 'Chapote storage',
  'Où sont gardés les fichiers de vos publications.': 'Where the files of your posts are kept.',
  'Aucun Google Drive relié.': 'No Google Drive linked.',
  'Stockage plein : les nouveaux fichiers sont refusés tant que de la place n’est pas libérée.': 'Storage full: new files are refused until space is freed.',
  'Stockage presque plein (plus de 90 %).': 'Storage almost full (over 90%).',
  'Faire de la place ?': 'Make room?',
  'Pour faire de la place, ces publications déjà publiées perdront leur média (la légende, les chiffres et les liens restent). Supprimer et publier ?': 'To make room, these already published posts will lose their media (the caption, stats and links stay). Delete and publish?',
  'Supprimer et continuer': 'Delete and continue',
  '{title} · {kind} · {size} · publiée le {date}': '{title} · {kind} · {size} · published on {date}',
  '{title} · {kind} · {size}': '{title} · {kind} · {size}',
  'Ce fichier fait {needed}, plus que tout votre espace de stockage ({quota}) : réduisez-le ou demandez plus d’espace.': 'This file is {needed}, more than your whole storage space ({quota}): make it smaller or ask for more space.',
  'Quota de stockage atteint : ce fichier fait {needed}, il reste {free}. Vos publications programmées et en cours occupent toute la place et rien ne peut être supprimé pour la libérer : supprimez des publications dont vous n’avez plus besoin.': 'Storage quota reached: this file is {needed} and {free} is left. Your scheduled and in-progress posts take up all the space and nothing can be deleted to free it: delete posts you no longer need.',
  'Supprimer mes médias publiés': 'Delete my published media',
  '{n} jours après publication': '{n} days after publishing',
  'Les vidéos programmées, en cours ou en échec récent ne sont jamais supprimées.': 'Scheduled, in-progress or recently failed videos are never deleted.',
  'Conservation enregistrée.': 'Retention saved.',
  'Capacité de stockage temporairement atteinte : réessayez plus tard.': 'Storage capacity temporarily reached: try again later.',

  'Un e-mail et un mot de passe. Ensuite, trois étapes rapides : tes informations, tes comptes, ta première vidéo.': 'An email and a password. Then three quick steps: your details, your accounts, your first video.',
  'Choisissez une vidéo sur votre ordinateur.': 'Pick a video on your computer.',
}
export default EN
