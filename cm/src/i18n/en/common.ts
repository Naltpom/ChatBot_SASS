// Traductions anglaises du site (réglage Langue, composants partagés). Clé = texte français exact passé à t().
// Les textes affichés aussi par l'app sont dans le dictionnaire commun (core/i18n-en*.ts, shared/cm-core/).
const EN: Record<string, string> = {
  'Comme l’appareil': 'Same as device',
  'Programmation': 'Scheduling',
  'Programmation du brouillon…': 'Scheduling the draft…',
  'C’est programmé. Vous pouvez la vérifier ou la modifier dans le planning jusqu’à l’heure de publication.': 'It’s scheduled. You can check or edit it in the schedule until it goes out.',
  'Dossiers': 'Folders',
  // Planning : filtre par état
  'Rien pour ce filtre sur cette période': 'Nothing for this filter in this period',
  // Demandes de confirmation (components/confirm.tsx) : le bouton du geste
  'Donner le compte': 'Give the account',
  'Tout effacer': 'Erase everything',
  'Ranger en archive': 'Archive',
  'Déconnecter les autres': 'Sign out the others',
  // Bulle de l'assistant (ChapoteAssistant) : info-bulle
  'Une question ? Demandez à l’assistant': 'A question? Ask the assistant',
}
export default EN
