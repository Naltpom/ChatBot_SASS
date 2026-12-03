// Traductions anglaises (clé = texte français exact passé à t()) : menu d'actions des cartes du planning et
// affichage par nature, textes propres à l'app (ceux de core/planning-actions.ts, PLANNING_TEXTS, sont dans le
// dictionnaire commun : core/i18n-en-planning.ts).
const EN: Record<string, string> = {
  // Interface de l'app : feuille d'actions (appui long), accessibilité, nombre de publications, textes neutres
  // (image, texte, carrousel) de la fiche.
  'Actions': 'Actions',
  'Ouvre le détail. Appui long : autres actions.': 'Opens the details. Long press: more actions.',
  '{n} publication(s) pour « {search} »': '{n} post(s) for “{search}”',
  'Voir la publication sur la plateforme': 'View the post on the platform',
  'Lien de la publication {name} (facultatif)': '{name} post link (optional)',
  'Lien de la publication {name} (vide pour le retirer)': '{name} post link (empty to remove it)',
  '« Publié dans l’app » : collez le lien de la publication si vous l’avez.': '“Posted in the app”: paste the post link if you have it.',
  'Prévue le {date} (passée)': 'Planned for {date} (past)',
  'Prévue le {date}': 'Planned for {date}',
  'Supprimer {title}': 'Delete {title}',
  'Choisissez une heure à venir.': 'Pick a time in the future.',
  'Programmée le {date}.': 'Scheduled for {date}.',
  'Il ne partira sur aucun compte. Rien n’est encore publié.': 'It won’t go out on any account. Nothing has been posted yet.',
  'Mes brouillons · {n}': 'My drafts · {n}',
  '« Enregistrer en brouillon » dans Nouvelle publication, ou « Mettre en brouillon » dans le planning : la publication attend ici, à programmer plus tard ou à supprimer. Les brouillons préparés depuis vos dossiers Drive arrivent ici aussi.': '“Save as draft” in New post, or “Save as draft” in the planner: the post waits here, to schedule later or delete. Drafts prepared from your Drive folders land here too.',
  'Rien ne part sans votre validation, dans « Brouillons ».': 'Nothing goes out without your approval, in “Drafts”.',
}
export default EN
