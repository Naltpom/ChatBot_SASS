// FICHIER COPIÉ depuis shared/cm-core/i18n-en-planning.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Traductions anglaises COMMUNES au site et à l'app (clé = texte français exact passé à t()).
// Ici : planning : menu d’actions des cartes et affichage par nature (core/planning-actions.ts → PLANNING_TEXTS).
// Ne modifiez que shared/cm-core/ (`node shared/sync.mjs` recopie). Une clé ne figure que dans un fichier i18n-en-*.ts,
// et les dictionnaires propres des projets (src/i18n/en/*.ts) ne la répètent pas : `npm run i18n:check` le vérifie.
const EN: Record<string, string> = {
  // Textes de core/planning-actions.ts
  'Ouvrir': 'Open',
  'Marquer comme publiée': 'Mark as published',
  'La vidéo ne partira pas sur {platforms}.': 'The video won’t go out on {platforms}.',
  'L’image ne partira pas sur {platforms}.': 'The image won’t go out on {platforms}.',
  'Le texte ne partira pas sur {platforms}.': 'The text won’t go out on {platforms}.',
  'Le carrousel ne partira pas sur {platforms}.': 'The carousel won’t go out on {platforms}.',
  'La publication ne partira pas sur {platforms}.': 'The post won’t go out on {platforms}.',
  'La vidéo part tout de suite sur {platforms}.': 'The video goes out right away on {platforms}.',
  'L’image part tout de suite sur {platforms}.': 'The image goes out right away on {platforms}.',
  'Le texte part tout de suite sur {platforms}.': 'The text goes out right away on {platforms}.',
  'Le carrousel part tout de suite sur {platforms}.': 'The carousel goes out right away on {platforms}.',
  'La publication part tout de suite sur {platforms}.': 'The post goes out right away on {platforms}.',
  '{list} et {last}': '{list} and {last}',
  'Impossible de l’annuler ensuite.': 'This can’t be undone.',
  'Publier maintenant ?': 'Publish now?',
  'À faire seulement si vous avez déjà publié vous-même sur {platforms}.': 'Only do this if you’ve already posted it yourself on {platforms}.',
  'La publication programmée sur {platforms} est retirée : rien ne partira en double.': 'The scheduled post on {platforms} is removed: nothing will go out twice.',
  'Vous pourrez ajouter le lien dans la fiche.': 'You can add the link in the post details.',
  'Marquer comme publiée ?': 'Mark as published?',
  'Le brouillon reste dans l’app {platforms} : supprimez-le vous-même.': 'The draft stays in the {platforms} app: delete it yourself.',
  'L’envoi déjà commencé sur {platforms} continue.': 'The upload already under way on {platforms} carries on.',
  'Rien ne change sur {platforms} : vous ne pouvez pas modifier ces comptes.': 'Nothing changes on {platforms}: you can’t edit these accounts.',
  'Rien n’est encore publié : la publication est supprimée.': 'Nothing is published yet: the post is deleted.',
  'Le reste de la publication, sur {platforms}, ne change pas.': 'The rest of the post, on {platforms}, stays as it is.',
  'Elle vise aussi des comptes que vous ne gérez pas : rien n’y change.': 'It also targets accounts you don’t manage: nothing changes there.',
  'Supprimer du planning ?': 'Delete from schedule?',
  'Supprimer du planning': 'Delete from schedule',
  'Elle disparaît du planning et des statistiques, pour de bon.': 'It leaves the schedule and the stats for good.',
  'Elle reste en ligne sur {platforms} : rien n’y est supprimé.': 'It stays online on {platforms}: nothing is deleted there.',
  'Retirée du planning (toujours en ligne sur {platforms}).': 'Removed from the schedule (still online on {platforms}).',
  'Publication supprimée du planning.': 'Post deleted from the schedule.',
  'Envoi lancé sur {platforms}.': 'Publishing started on {platforms}.',
  'C’est noté : publié sur {platforms}.': 'Noted: published on {platforms}.',
  'Plus rien ne partira sur {platforms}.': 'Nothing more will go out on {platforms}.',
  'Déjà parti ou en cours d’envoi sur {platforms} : rien n’a changé là.': 'Already sent or being sent on {platforms}: nothing changed there.',
  'Action interrompue : {message}': 'Action stopped: {message}',
  'Carrousel · {n} éléments': 'Carousel · {n} items',

  // Interface du site (menu « ⋯ » du planning, fiche de publication par nature)
  'Actions sur « {title} »': 'Actions for “{title}”',
  'Un instant…': 'One moment…',
  'Cette action n’est plus possible : la publication a changé.': 'This action is no longer possible: the post has changed.',
  'Copiez le texte, publiez vous-même dans {name}, puis revenez ici.': 'Copy the text, post it yourself in {name}, then come back here.',
  'Mettre en brouillon': 'Save as draft',
  'Plus rien ne part sur {platforms} : la publication attend dans Brouillons, à programmer plus tard ou à supprimer.': 'Nothing goes out on {platforms}: the post waits in Drafts, to schedule later or delete.',
  'Mettre en brouillon ?': 'Save as draft?',
  'Mise en brouillon : retrouvez-la dans Brouillons.': 'Saved as draft: find it in Drafts.',
  'À finir dans l’app': 'To finish in the app',

  // Pastilles des plateformes d'une carte (planning-calendar.ts → PILL_LABEL, libellé accessible de l'app)
  'échec': 'failed',
  'brouillon TikTok': 'TikTok draft',
  'à publier à la main': 'to post by hand',
}
export default EN
