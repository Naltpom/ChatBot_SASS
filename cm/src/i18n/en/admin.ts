// Traductions anglaises (clé = texte français exact passé à t()) : refonte « admin » (administration de la
// plateforme, textes légaux et bandeau d'acceptation, « Quoi de neuf »).
const EN: Record<string, string> = {
  // ---- Menu de l'avatar, coque
  '{n} nouveauté': '{n} update',
  '{n} nouveautés': '{n} updates',
  'Retour à l’administration': 'Back to administration',

  // ---- Bandeau « Nos conditions évoluent » et pages légales
  'Nos conditions évoluent': 'Our terms are changing',
  '{title} : nouvelle version le {date}': '{title}: new version on {date}',
  '{title} : nouvelle version en vigueur depuis le {date}': '{title}: new version in effect since {date}',
  'Lire': 'Read',
  'Lire : {title}': 'Read: {title}',
  'J’accepte': 'I accept',
  'Enregistrement…': 'Saving…',
  'Merci, votre accord est enregistré.': 'Thank you, your agreement is recorded.',
  'Cette version demande votre accord.': 'This version needs your agreement.',
  'Retour à Chapote CM': 'Back to Chapote CM',
  'Version {n}, en vigueur depuis le {date}.': 'Version {n}, in effect since {date}.',
  'Version {n}, en vigueur à partir du {date}.': 'Version {n}, in effect from {date}.',
  'Ce qui change : {summary}': 'What changes: {summary}',
  'Une nouvelle version s’applique à partir du {date}.': 'A new version applies from {date}.',
  'Lire la nouvelle version': 'Read the new version',
  'Aucune version n’est publiée pour l’instant.': 'No version is published yet.',

  // ---- Quoi de neuf
  'Les nouveautés de Chapote CM, les plus récentes d’abord.': 'What’s new in Chapote CM, most recent first.',
  'Rien de nouveau pour l’instant': 'Nothing new yet',
  'Les nouveautés de Chapote CM s’afficheront ici dès leur sortie.': 'New Chapote CM features will show up here as soon as they are out.',
  'Nouveau': 'New',

  // ---- Administration : accès et re-vérification
  'Vérifiez que c’est bien vous': 'Confirm it’s you',
  'L’administration demande votre second facteur, même sur un appareil de confiance.':
    'Administration asks for your second factor, even on a trusted device.',
  'Utiliser une clé d’accès': 'Use a passkey',
  'Clé d’accès non utilisée. Réessayez ou saisissez un code.': 'Passkey not used. Try again or enter a code.',
  'Vérification annulée.': 'Verification cancelled.',
  'L’administration demande la vérification en deux étapes : activez-la dans Réglages → Sécurité et connexion.':
    'Administration requires two-step verification: turn it on in Settings → Security and sign-in.',

  // ---- Administration : tableau de bord
  'Réglages de la plateforme : ils valent pour tous les utilisateurs de Chapote CM.': 'Platform settings: they apply to every Chapote CM user.',
  'Rubriques de l’administration': 'Administration sections',
  'Niveaux des notifications': 'Notification levels',
  'Textes légaux': 'Legal documents',
  'Nouveautés': 'Updates',
  '{n} types modifiés sur {total}': '{n} of {total} types changed',
  '1 type modifié sur {total}': '1 of {total} types changed',
  'Niveaux par défaut ({total} types)': 'Default levels ({total} types)',
  'Textes d’origine du site': 'Original texts of the site',
  '{n} textes publiés ici': '{n} documents published here',
  '1 texte publié ici': '1 document published here',
  '{n} versions à venir': '{n} upcoming versions',
  '1 version à venir': '1 upcoming version',
  '{n} publiées': '{n} published',
  '1 publiée': '1 published',
  'dernière le {date}': 'latest on {date}',
  '{n} brouillons': '{n} drafts',
  '1 brouillon': '1 draft',
  'Aucune nouveauté publiée': 'No published update',

  // ---- Administration : niveaux des notifications
  'Le niveau de chaque type fixe ses réglages par défaut pour tous les utilisateurs. Chacun garde le dernier mot dans ses réglages.':
    'Each type’s level sets its default settings for every user. Everyone keeps the last word in their own settings.',
  'Critique et Important : téléphone, navigateur et e-mail (pour les types qui ont un e-mail). Info : téléphone et navigateur, sans e-mail.':
    'Critical and Important: phone, browser and email (for types that have an email). Info: phone and browser, no email.',
  'Par défaut : {list}': 'Default: {list}',
  '{a} et {b}': '{a} and {b}',
  'téléphone': 'phone',
  'navigateur': 'browser',
  'e-mail': 'email',
  'cloche et e-mail toujours actifs': 'bell and email always on',
  'niveau du catalogue : {level}': 'catalog level: {level}',
  'Niveau de « {type} »': 'Level of “{type}”',
  'Rétablir': 'Restore',

  // ---- Administration : textes légaux
  'Publiez une nouvelle version : les utilisateurs sont prévenus par e-mail et, si vous le demandez, donnent leur accord depuis un bandeau.':
    'Publish a new version: users are told by email and, if you ask for it, give their agreement from a banner.',
  'Voir la page': 'View page',
  'En vigueur : version {n}, depuis le {date}': 'In effect: version {n}, since {date}',
  'À venir : version {n}, à partir du {date}': 'Upcoming: version {n}, from {date}',
  'Aucune version publiée : le site n’a pas de page de conditions de vente.': 'No published version: the site has no terms of sale page.',
  'Texte d’origine du site (aucune version publiée ici).': 'Original text of the site (no version published here).',
  'Brouillon': 'Draft',
  'modifié le {date}': 'edited on {date}',
  'Reprendre le brouillon': 'Resume draft',
  'Rédiger une nouvelle version': 'Write a new version',
  '{n} versions précédentes': '{n} previous versions',
  '1 version précédente': '1 previous version',
  'Version {n}, du {date}': 'Version {n}, from {date}',
  'Accords : {n} sur {total} ({pct} %)': 'Agreements: {n} of {total} ({pct}%)',
  'E-mails : {n} envoyés sur {total}': 'Emails: {n} of {total} sent',
  'E-mails : {n} envoyés sur {total}, envoi en cours': 'Emails: {n} of {total} sent, sending',
  '{n} échecs': '{n} failed',
  '1 échec': '1 failed',
  'Sans e-mail': 'No email',
  '{title} : version {n}': '{title}: version {n}',
  'Brouillon enregistré : invisible des utilisateurs jusqu’à la publication.': 'Saved draft: hidden from users until it is published.',
  'Partez de la version actuelle et modifiez ce qui change.': 'Start from the current version and edit what changes.',
  'Ce qui change': 'What changes',
  'Résumé pour les utilisateurs': 'Summary for users',
  'Ex. : nouvelle rubrique sur l’assistant IA, durée de conservation des vidéos réduite à 30 jours.':
    'E.g. new section on the AI assistant, video retention cut to 30 days.',
  'Repris dans l’e-mail et le bandeau. Deux ou trois phrases.': 'Shown in the email and the banner. Two or three sentences.',
  'Résumé en anglais (facultatif)': 'Summary in English (optional)',
  'Date d’entrée en vigueur': 'Effective date',
  'Vide : dès la publication. Prévenez au moins 30 jours avant un changement important.':
    'Empty: as soon as it is published. Give at least 30 days’ notice for a major change.',
  'Prévenir chaque utilisateur par e-mail': 'Tell every user by email',
  'Demander l’accord de chacun (bandeau sur le site et l’app, jusqu’à son accord)':
    'Ask everyone to agree (banner on the site and the app, until they agree)',
  'Texte': 'Text',
  'Aperçu': 'Preview',
  'Français (Markdown)': 'French (Markdown)',
  '# Titre, ## Rubrique, **gras**, - liste, [lien](https://…). Les ancres des rubriques ne changent pas si leur titre reste le même.':
    '# Title, ## Section, **bold**, - list, [link](https://…). Section anchors stay the same if their title does not change.',
  'Anglais (Markdown, facultatif)': 'English (Markdown, optional)',
  'Vide : les visiteurs en anglais lisent le français.': 'Empty: English-speaking visitors read the French text.',
  'Ajoutez un résumé de ce qui change pour pouvoir publier.': 'Add a summary of what changes to be able to publish.',
  'Publier la version {n}': 'Publish version {n}',
  'Enregistrer le brouillon': 'Save draft',
  'Supprimer le brouillon': 'Delete draft',
  'Supprimer ce brouillon ?': 'Delete this draft?',
  'Publier la version {n} ? Elle ne pourra plus être modifiée.': 'Publish version {n}? It can no longer be edited.',
  'Chaque utilisateur inscrit recevra un e-mail (envoi progressif, 50 par minute).': 'Every registered user will get an email (sent gradually, 50 per minute).',
  'Aucun e-mail ne sera envoyé.': 'No email will be sent.',
  'Un bandeau demandera l’accord de chacun.': 'A banner will ask everyone to agree.',
  'Version {n} publiée.': 'Version {n} published.',
  'Les e-mails partent par lots de 50 par minute ; le suivi se met à jour ici.': 'Emails go out in batches of 50 per minute; progress updates here.',

  // ---- Administration : nouveautés
  'Ce que les utilisateurs lisent dans « Quoi de neuf », sur le site et dans l’app.': 'What users read in “What’s new”, on the site and in the app.',
  'Ajouter une nouveauté': 'Add an update',
  'Aucune nouveauté': 'No updates',
  'Annoncez ce qui change pour les utilisateurs : ils le verront dans « Quoi de neuf », avec une pastille tant qu’ils ne l’ont pas lu.':
    'Announce what changes for users: they will see it in “What’s new”, with a badge until they read it.',
  'Chercher une nouveauté': 'Search updates',
  'Filtrer par état': 'Filter by status',
  'Aucune nouveauté ne correspond.': 'No update matches.',
  'Modifier la nouveauté': 'Edit update',
  'Ce que la personne peut faire maintenant, en deux ou trois phrases. **gras**, - liste et [lien](/partage) possibles.':
    'What people can do now, in two or three sentences. **bold**, - list and [link](/partage) allowed.',
  'Brouillons': 'Drafts',
  'Programmées': 'Scheduled',
  'Publiées': 'Published',
  'Pour': 'For',
  'Site et app': 'Site and app',
  'Site': 'Site',
  'App': 'App',
  'Date future : la nouveauté apparaîtra à cette date.': 'Future date: the update will appear on that date.',
  'Affichée avec la nouveauté ; les plus récentes passent en premier.': 'Shown with the update; the most recent come first.',
  'Ajouter une version anglaise': 'Add an English version',
  'Titre en anglais': 'Title in English',
  'Texte en anglais': 'Text in English',
  'Vide : les utilisateurs en anglais lisent le français.': 'Empty: English-speaking users read the French text.',
  'Repasser en brouillon': 'Back to draft',
  'Supprimer': 'Delete',
  'Supprimer cette nouveauté ?': 'Delete this update?',
}

export default EN
