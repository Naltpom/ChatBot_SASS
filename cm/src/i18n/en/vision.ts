// Traductions anglaises (clé = texte français exact passé à t()).
// Page publique « Notre vision » (pages/Vision.tsx), page d'administration (pages/admin/Vision.tsx), liens depuis
// l'accueil et /fonctionnalites, et libellés des états de core/vision.ts (contrôlés par vision-i18n.test.ts, puisqu'ils
// passent à t() par variable). Les lignes de la feuille de route sont des données : leur anglais est en base (`*_en`).
const EN: Record<string, string> = {
  // --- États (core/vision.ts → VISION_STATUT_LABEL ; « Idée » et « En cours » sont déjà traduits ailleurs)
  'Prévu': 'Planned',
  'Fait': 'Done',
  'Écarté': 'Ruled out',

  // --- Page publique et liens
  'Notre vision : les réseaux qui arrivent sur Chapote CM': 'Roadmap: the social networks coming next to Chapote CM',
  'Notre vision': 'Our vision',
  'Vision': 'Vision',
  'Les réseaux qui arrivent': 'The networks coming next',
  'Chapote CM publie aujourd’hui sur YouTube, LinkedIn et en podcast, sur TikTok en brouillon ou en privé pendant l’audit de TikTok, et sur Instagram, Threads et Facebook en bêta Meta. Voici les réseaux que nous voulons ajouter ensuite : notre ordre de priorité, sans date promise. Il peut changer avec vos retours et les validations des plateformes.':
    'Chapote CM publishes today to YouTube, LinkedIn and podcasts, to TikTok as drafts or private posts during TikTok’s audit, and to Instagram, Threads and Facebook in Meta beta. Here are the networks we want to add next: our order of priority, with no promised dates. It may change with your feedback and the platforms’ approvals.',
  'Notre ordre : d’abord l’audience et ce que les créateurs attendent, puis la facilité d’accès à l’API de chaque réseau.':
    'Our order: audience and what creators expect come first, then how easy it is to access each network’s API.',
  'Ce qui est déjà disponible, réseau par réseau': 'What is already available, network by network',
  'Réseaux, par ordre de priorité': 'Networks, in order of priority',
  'Légende des états': 'Status legend',
  'Rang {n} :': 'Rank {n}:',
  'Audience': 'Audience',
  'Chez les autres outils': 'In other tools',
  'Côté plateforme': 'On the platform side',
  'Rien d’annoncé pour l’instant : revenez bientôt.': 'Nothing announced yet: come back soon.',
  'Un réseau vous manque ?': 'Missing a network?',
  'Dites-le-nous : vos retours décident de l’ordre de cette liste.': 'Tell us: your feedback decides the order of this list.',
  'Audiences : ordres de grandeur publics. « Chez les autres outils » : relevé de 11 outils de programmation, détaillé sur la page Fonctionnalités.':
    'Audiences: public orders of magnitude. “In other tools”: survey of 11 scheduling tools, detailed on the Features page.',
  'Audiences : ordres de grandeur publics. « Chez les autres outils » : relevé de 11 outils de programmation, détaillé sur la page Fonctionnalités. Mise à jour : {date}.':
    'Audiences: public orders of magnitude. “In other tools”: survey of 11 scheduling tools, detailed on the Features page. Updated: {date}.',
  'Les réseaux qui arrivent : notre ordre de priorité': 'The networks coming next: our order of priority',

  // --- Administration (/admin/vision et tuile du tableau de bord)
  'Notre vision : réseaux à venir': 'Our vision: upcoming networks',
  'réseaux': 'networks',
  '{n} sur la page publique': '{n} on the public page',
  'Les réseaux qui arrivent, par ordre de priorité': 'The networks coming next, in order of priority',
  'Les réseaux que cm va ajouter, par ordre de priorité. Les lignes affichées au public forment la page /vision, sans les champs internes (effort, user story, note).':
    'The networks cm will add, in order of priority. Rows shown to the public make up the /vision page, without the internal fields (effort, user story, note).',
  'Ajouter un réseau': 'Add a network',
  'Feuille de route vide': 'Empty roadmap',
  'Par ordre de priorité': 'In order of priority',
  'Affichées au public': 'Shown to the public',
  'Glissez une ligne sur une autre pour la déplacer, ou utilisez les flèches.': 'Drag a row onto another to move it, or use the arrows.',
  'Rang {n}': 'Rank {n}',
  'Masqué au public': 'Hidden from the public',
  'Affiché sur la page publique': 'Shown on the public page',
  '« {reseau} » sur la page publique': '“{reseau}” on the public page',
  'Public': 'Public',
  'Monter': 'Move up',
  'Descendre': 'Move down',
  'Monter « {reseau} »': 'Move “{reseau}” up',
  'Descendre « {reseau} »': 'Move “{reseau}” down',
  'Modifier « {reseau} »': 'Edit “{reseau}”',
  'Supprimer « {reseau} »': 'Delete “{reseau}”',
  'Supprimer « {reseau} » de la feuille de route ? Pour seulement le cacher, masquez-le au public.':
    'Delete “{reseau}” from the roadmap? To only hide it, hide it from the public.',
  'Effort : {effort}': 'Effort: {effort}',
  'User story {n}': 'User story {n}',
  '1 texte sans anglais': '1 text without English',
  '{n} textes sans anglais': '{n} texts without English',
  'Sur la page publique': 'On the public page',
  '{champ} en anglais': '{champ} in English',
  'Réseau': 'Network',
  'Précision': 'Detail',
  'Audience (ordre de grandeur)': 'Audience (order of magnitude)',
  'Accès à l’API': 'API access',
  'Vide : la page en anglais montre le français.': 'Empty: the English page shows the French text.',
  'Rang': 'Rank',
  '{n} (à la fin)': '{n} (at the end)',
  'Interne (jamais affiché au public)': 'Internal (never shown to the public)',
  'Effort': 'Effort',
  'User story n°': 'User story no.',
  'Un numéro, sans lettres.': 'A number, without letters.',
  'Note': 'Note',
}
export default EN
