// Traductions anglaises (clé = texte français exact passé à t()).
// YouTube dans le planning : carte d'une cible YouTube (apps/content/composer/YouTubeTargetEdit.tsx) et options de Studio figées après la
// sortie (apps/content/composer/YouTubeStudioFields.tsx) ; états des sous-titres, playlists et premier commentaire de core/socle/youtube.ts et
// messages d'état et refus de YouTube écrits par l'API dans `options.youtube_upload` (mêmes textes que
// api/src/i18n/en_services.py ; passés à t() par variable, contrôlés par core/apps/content/composer/youtube-target.test.ts).
const EN: Record<string, string> = {
  'Remplacer la vidéo de cette publication ? Le nouveau fichier part sur chacune de ses plateformes, à la même heure et avec les mêmes textes.':
    'Replace this post’s video? The new file goes to each of its platforms, at the same time and with the same texts.',
  'Remplacer la vidéo': 'Replace the video',
  'Rendre la vidéo privée sur YouTube ? Elle reste sur la chaîne, visible de vous seul ; changez sa visibilité pour la republier.':
    'Make the video private on YouTube? It stays on the channel, visible only to you; change its visibility to publish it again.',
  'Dépublier': 'Unpublish',
  'Restriction d’âge posée dans YouTube Studio.': 'Age restriction set in YouTube Studio.',
  'Ouvrir dans YouTube Studio': 'Open in YouTube Studio',
  'Modifier sur YouTube': 'Edit on YouTube',
  'Changer la miniature': 'Change the thumbnail',
  'Aucun fichier de sous-titres.': 'No subtitle file.',
  'Retirer les sous-titres « {language} » de la vidéo ?': 'Remove the “{language}” subtitles from the video?',
  'Langue des sous-titres': 'Subtitle language',
  '.srt ou .vtt, 2 Mo au plus. Un nouveau fichier remplace celui de sa langue.': '.srt or .vtt, 2 MB at most. A new file replaces the one for its language.',
  'Publié à la sortie de la vidéo : il ne se modifie plus ici.': 'Posted when the video was released: it can no longer be changed here.',
  'Privée sur YouTube jusqu’à l’heure de la publication, puis publique.': 'Private on YouTube until the post time, then public.',
  'En attente d’envoi à YouTube': 'Waiting to be sent to YouTube',
  'Envoyés à YouTube': 'Sent to YouTube',
  'Refusés par YouTube': 'Rejected by YouTube',
  'Ajout en attente': 'Waiting to be added',
  'Vidéo ajoutée': 'Video added',
  'Refusée par YouTube': 'Rejected by YouTube',
  'Posté à la sortie de la vidéo': 'Posted when the video goes live',
  'Premier commentaire posté': 'First comment posted',
  'Premier commentaire non posté': 'First comment not posted',
  'YouTube : reconnectez la chaîne pour ajouter ou retirer des sous-titres.': 'YouTube: reconnect the channel to add or remove subtitles.',
  'YouTube : reconnectez la chaîne pour ajouter la vidéo à une playlist ou poster un commentaire.':
    'YouTube: reconnect the channel to add the video to a playlist or post a comment.',
  'Fichier de sous-titres introuvable : ajoutez-le de nouveau.': 'Subtitle file not found: add it again.',
  "Épinglez-le dans YouTube Studio : l'API ne permet pas d'épingler.": "Pin it in YouTube Studio: the API can't pin comments.",
  "YouTube : commentaires désactivés sur la vidéo, le premier commentaire n'a pas été posté.":
    "YouTube: comments are turned off on the video, so the first comment wasn't posted.",
  'YouTube : reconnectez la chaîne pour que cm reporte vos changements sur la vidéo déjà envoyée.':
    'YouTube: reconnect the channel so cm can apply your changes to the video already uploaded.',
  "L'autorisation Google a expiré ou a été révoquée : reconnectez la chaîne.":
    'Google authorization expired or was revoked. Reconnect the channel.',
  "Le quota quotidien de l'API YouTube est épuisé. Réessayez demain, après 9 h (minuit, heure du Pacifique).":
    'The daily YouTube API quota is used up. Try again tomorrow after midnight Pacific Time.',
  'Trop de requêtes vers YouTube. Patientez une minute puis réessayez.': 'Too many requests to YouTube. Wait a minute, then try again.',
  "YouTube a refusé l'envoi pour cette chaîne.": 'YouTube refused the upload for this channel.',
  "Chapote n'a pas reçu l'autorisation d'envoyer des vidéos : reconnectez la chaîne.":
    "Chapote wasn't allowed to upload videos. Reconnect the channel.",
  'Erreur temporaire chez YouTube. Réessayez plus tard.': 'Temporary YouTube error. Try again later.',
  "L'heure choisie est déjà passée.": 'The chosen time has already passed.',
}
export default EN
