// Traductions anglaises (clé = texte français exact passé à t()).
// YouTube dans la fiche de publication : avancement de l'envoi, sous-titres, playlists, premier commentaire, miniature,
// remplacement de la vidéo, « Dépublier » et saisie d'une cible ; étapes, réglage figé et états de core/socle/youtube.ts, messages
// d'état et refus de YouTube écrits par l'API dans `options.youtube_upload` (mêmes textes que api/src/i18n/en_services.py ;
// passés à t() par variable, contrôlés par core/apps/content/composer/youtube-target.test.ts).
const EN: Record<string, string> = {
  'Envoi à YouTube…': 'Uploading to YouTube…',
  'Traitement par YouTube…': 'YouTube is processing…',
  'Prête sur YouTube, sortie le {date}': 'Ready on YouTube, goes live {date}',
  'Publiée sur YouTube': 'Published on YouTube',
  'Fixé à l’envoi de la vidéo : YouTube ne permet plus de le changer.': 'Set when the video was uploaded: YouTube no longer lets you change it.',
  'Ouvrir dans YouTube Studio': 'Open in YouTube Studio',
  '{language} · {name}': '{language} · {name}',
  'Retirer les sous-titres {language}': 'Remove the {language} subtitles',
  'Retirer ces sous-titres ?': 'Remove these subtitles?',
  'Les sous-titres {language} sont supprimés de la vidéo YouTube.': 'The {language} subtitles are deleted from the YouTube video.',
  'Ajout de sous-titres depuis cm.chapote.fr (fichier .srt ou .vtt).': 'Add subtitles from cm.chapote.fr (.srt or .vtt file).',
  'Changer la miniature': 'Change thumbnail',
  'Remplacer la vidéo': 'Replace video',
  'Remplacer la vidéo ?': 'Replace the video?',
  '« {name} » remplace la vidéo de la publication sur toutes ses plateformes. Textes et réglages sont gardés.':
    '“{name}” replaces the post’s video on all its platforms. Texts and settings are kept.',
  'Remplacer': 'Replace',
  'Envoi de la vidéo : {n} %': 'Uploading video: {n}%',
  'Dépublier': 'Unpublish',
  'Dépublier la vidéo ?': 'Unpublish the video?',
  'Elle passe en privée sur YouTube : seule la chaîne la voit. Changez sa visibilité pour la republier.':
    'It becomes private on YouTube: only the channel can see it. Change its visibility to publish it again.',
  'Vide : texte commun de la publication.': 'Empty: the post’s shared text.',
  'Publique à l’heure prévue, privée sur YouTube jusque-là.': 'Public at the scheduled time, private on YouTube until then.',
  'Playlists': 'Playlists',
  'Premier commentaire': 'First comment',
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
}
export default EN
