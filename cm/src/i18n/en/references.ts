// Traductions anglaises (clé = texte français exact passé à t()).
// Références des publications et mots-clés qui les citent (components/KeywordRules.tsx, pages/PlanningParts.tsx →
// ReferencesBox), état d'un commentaire face à un mot-clé et « Traité MCP » (components/keyword-text.ts,
// CommentCard.tsx), case « Masquer les traités MCP » (pages/Comments.tsx).
const EN: Record<string, string> = {
  // Bloc « Références »
  'Références': 'References',
  'Ajouter une référence': 'Add a reference',
  'Une valeur par publication (par exemple le lien de la partition de chaque vidéo), citée dans les messages : {url_music}. Sans valeur, rien n’est envoyé pour cette publication. La valeur se pose dans la fenêtre de la publication, sur le Planning.':
    'One value per post (for example the sheet music link of each video), used in messages: {url_music}. Without a value, nothing is sent for that post. Set the value in the post window, on the Schedule.',
  'Aucune référence.': 'No reference.',
  'Citée par : {rules}': 'Used by: {rules}',
  'Citée par aucun mot-clé': 'Used by no keyword',
  '{n} publications sans valeur': '{n} posts without a value',
  '1 publication sans valeur': '1 post without a value',
  'toutes les publications ont une valeur': 'every post has a value',
  'Supprimer cette référence et toutes ses valeurs ?': 'Delete this reference and all its values?',
  'Des mots-clés citent cette référence : retirez-la de leurs messages d’abord.': 'Keywords use this reference: remove it from their messages first.',
  'La référence « {key} » existe déjà.': 'The reference “{key}” already exists.',
  'Clé attendue : une lettre puis 1 à 39 lettres, chiffres ou « _ » (ex. url_music).': 'Key expected: a letter then 1 to 39 letters, digits or “_” (e.g. url_music).',
  '« pseudo » est réservé (la personne qui commente).': '“pseudo” is reserved (the person who comments).',
  'Clé': 'Key',
  'Citée dans les messages entre accolades : {url_music}. Elle ne pourra plus changer.': 'Used in messages between braces: {url_music}. It can’t be changed later.',
  'Lien de la partition': 'Sheet music link',
  'Type de valeur': 'Value type',
  // Formulaire d'un mot-clé
  'Référence inconnue : {key}. Créez-la dans « Références » ou corrigez le message.': 'Unknown reference: {key}. Create it in “References” or fix the message.',
  'Étiquette inconnue pour ce mot-clé : {key}.': 'Unknown label for this keyword: {key}.',
  'Écrivez au moins un mot ou choisissez une étiquette.': 'Write at least one word or choose a label.',
  'facultatif avec une étiquette': 'optional with a label',
  'Le commentaire doit': 'The comment must',
  'Contenir le mot': 'Contain the word',
  '« Le SHEET svp ! », mais aussi « la sheet est fausse ».': '“SHEET pls!”, but also “the sheet is wrong”.',
  'N’être que le mot': 'Be only the word',
  'Sans compter les @mentions, émojis, ponctuation, « please », « svp », « por favor », « お願いします »… ni « send me », « mándame »… (langues courantes) : « SHEET 🙏 please » oui, « la sheet est fausse » non.':
    'Not counting @mentions, emojis, punctuation, “please”, “svp”, “por favor”, “お願いします”… or “send me”, “mándame”… (common languages): “SHEET 🙏 please” yes, “the sheet is wrong” no.',
  '{n} mots au plus par mot-clé.': 'At most {n} words per keyword.',
  'Déclencher aussi sur les étiquettes': 'Also trigger on labels',
  'Le message part aussi pour un commentaire qui porte l’une de ces étiquettes, même sans le mot (par exemple une demande posée par la routine).':
    'The message is also sent for a comment that has one of these labels, even without the word (for example a request labelled by the routine).',
  'Aucune étiquette pour l’instant.': 'No label yet.',
  'Insérer dans le message': 'Insert into the message',
  'Insérer :': 'Insert:',
  'La personne qui commente': 'The person who comments',
  'Pas encore de référence : créez-en une dans « Références » ci-dessus (par exemple le lien de chaque vidéo).': 'No reference yet: create one in “References” above (for example the link of each video).',
  '{pseudo} = la personne ; {url_music}… = valeur de la publication (Références) : sans valeur, rien n’est envoyé. Plusieurs variantes : une est tirée au hasard pour chaque personne.':
    '{pseudo} = the person; {url_music}… = the post’s value (References): without a value, nothing is sent. Several variants: one is picked at random for each person.',
  'Une fois par personne et par publication': 'Once per person and per post',
  'Sinon une seule fois par personne pour ce mot-clé, quelle que soit la vidéo. Cochée d’office quand un message cite une référence.':
    'Otherwise only once per person for this keyword, whatever the video. Ticked by default when a message uses a reference.',
  // Aperçu
  'Aperçu du mot-clé': 'Keyword preview',
  '{n} message(s) partiraient maintenant': '{n} message(s) would be sent now',
  'Aucun message ne partirait maintenant.': 'No message would be sent now.',
  'Relire l’aperçu': 'Reload the preview',
  'Aperçu de la version enregistrée : enregistrez d’abord vos changements pour les voir ici.': 'Preview of the saved version: save your changes first to see them here.',
  'Mot-clé sans « Auto » : rien ne part tout seul ; voici ce qui partirait si vous l’activiez.': 'Keyword without “Auto”: nothing is sent on its own; here is what would be sent if you turned it on.',
  'Écartés': 'Skipped',
  'Étiquette qui déclenche aussi ce mot-clé': 'Label that also triggers this keyword',
  'commentaire exact': 'exact comment',
  'par publication': 'per post',
  // État d'un commentaire face à un mot-clé
  'Mot-clé : {state}': 'Keyword: {state}',
  'partira au prochain passage': 'will be sent on the next run',
  'à envoyer depuis la liste (mot-clé sans « Auto »)': 'to send from the list (keyword without “Auto”)',
  'référence « {key} » sans valeur pour cette publication : rien n’est envoyé': 'reference “{key}” has no value for this post: nothing is sent',
  'étiquette « personne ne répond » : rien n’est envoyé': '“nobody replies” label: nothing is sent',
  'déjà envoyé à cette personne': 'already sent to this person',
  'en file pour la routine': 'queued for the routine',
  'message privé envoyé': 'private message sent',
  'envoi refusé : {error}': 'sending refused: {error}',
  'message trop long une fois rempli : rien n’est envoyé': 'message too long once filled in: nothing is sent',
  'Rien à envoyer : la publication n’a pas de valeur pour {keys}.': 'Nothing to send: the post has no value for {keys}.',
  // « Traité MCP »
  'Traité MCP ({by})': 'Handled by MCP ({by})',
  'Traité MCP (une personne)': 'Handled by MCP (a person)',
  'étiqueté': 'labelled',
  'répondu': 'replied',
  'réponse privée': 'private reply',
  'masqué': 'hidden',
  'rien à faire': 'nothing to do',
  'Masquer les traités MCP': 'Hide MCP-handled',
  '« Traité MCP » : un agent (routine, assistant) a déjà traité le commentaire, sans changer son statut.': '“Handled by MCP”: an agent (routine, assistant) has already handled the comment, without changing its status.',
  // Fenêtre d'une publication (Planning)
  'Références :': 'References:',
  'aucune valeur': 'no value',
  '« {label} » : lien attendu (https://…).': '“{label}”: link expected (https://…).',
  '« {label} » : valeur trop longue.': '“{label}”: value too long.',
  'Vide : pas de valeur, un mot-clé qui la cite n’envoie rien pour cette publication.': 'Empty: no value, a keyword that uses it sends nothing for this post.',
  // Étiquettes système neutres (core/flags.ts → SYSTEM_FLAGS)
  'Avis ou remarque': 'Opinion or remark',
  'Répond à la vidéo': 'Answers the video',
  // Relecture du site (02/12/2026)
  'Rien à envoyer : message trop long une fois rempli.': 'Nothing to send: message too long once filled in.',
  'archivée': 'archived',
  'plus utilisable': 'no longer usable',
  'héritée de la version principale': 'inherited from the main version',
  'Vide : la valeur de la version principale (si elle en a une) ; sinon un mot-clé qui la cite n’envoie rien pour cette publication.':
    'Empty: the main version’s value (if it has one); otherwise a keyword that cites it sends nothing for this post.',
}
export default EN
