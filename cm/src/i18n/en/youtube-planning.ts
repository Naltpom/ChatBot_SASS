// Traductions anglaises (clé = texte français exact passé à t()).
// YouTube dans le planning : carte d'une cible YouTube (pages/YouTubeTargetEdit.tsx) et options de Studio figées après la
// sortie (composer/YouTubeStudioFields.tsx) ; états des sous-titres, playlists et premier commentaire de core/youtube.ts et
// messages d'état de l'API (passés à t() par variable, contrôlés par pages/youtube-target-logic.test.ts).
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
  "Épinglez-le dans YouTube Studio : l'API ne permet pas d'épingler.": 'Pin it in YouTube Studio: the API cannot pin comments.',
  "YouTube : commentaires désactivés sur la vidéo, le premier commentaire n'a pas été posté.":
    'YouTube: comments are turned off on the video, the first comment was not posted.',
}
export default EN
