// Clip Maker : page d'un projet, ses cartes de clips et ses feuilles (Retoucher, Nouvelle sélection, Clip à la main).
const en: Record<string, string> = {
  'Projet': 'Project',
  'Projets de Clip Maker': 'Clip Maker projects',
  'Sélection de Claude': 'Claude’s selection',
  'Sélection automatique (sans IA)': 'Automatic selection (no AI)',
  '{model} · {input} jetons lus, {output} écrits': '{model} · {input} tokens read, {output} written',
  '{model} · {input} jetons lus ({cache} en cache), {output} écrits': '{model} · {input} tokens read ({cache} cached), {output} written',
  'Consigne : « {text} »': 'Instruction: “{text}”',
  'Nombre de clips automatique : {max} au plus pour cette durée, {n} retenu.': 'Automatic number of clips: up to {max} for this length, {n} kept.',
  'Nombre de clips automatique : {max} au plus pour cette durée, {n} retenus.': 'Automatic number of clips: up to {max} for this length, {n} kept.',
  '{n} clip': '{n} clip',
  '{n} clips': '{n} clips',
  'Nouvelle sélection': 'New selection',
  'Clip à la main': 'Manual clip',
  'Supprimer le projet': 'Delete project',
  'Supprimer ce projet, sa vidéo et ses clips ?': 'Delete this project, its video and its clips?',
  'Supprimer le clip': 'Delete clip',
  'Supprimer le clip « {title} » ?': 'Delete the clip “{title}”?',

  'Relancer là où ça s’est arrêté': 'Resume where it stopped',
  'terminée': 'done',
  'en cours': 'in progress',
  'en échec': 'failed',
  'à venir': 'to do',

  'Rendu…': 'Rendering…',
  'Rendu raté': 'Rendering failed',
  '{n} s': '{n} s',
  'Copier la légende et les hashtags': 'Copy caption and hashtags',
  'Copier': 'Copy',
  'Copié': 'Copied',
  'Retoucher': 'Edit',

  'Retoucher le clip': 'Edit clip',
  'Début': 'Start',
  '{label} : 2 s plus tôt': '{label}: 2 s earlier',
  '{label} : 0,5 s plus tôt': '{label}: 0.5 s earlier',
  '{label} : 0,5 s plus tard': '{label}: 0.5 s later',
  '{label} : 2 s plus tard': '{label}: 2 s later',
  'Durée : {n} s': 'Length: {n} s',
  'Accroche (3 premières secondes)': 'Hook (first 3 seconds)',
  'Bornes, accroche, style ou cadrage changés : le clip est rendu à nouveau (quelques dizaines de secondes).':
    'Bounds, hook, style or framing changed: the clip is rendered again (a few dozen seconds).',

  'Les clips actuels sont remplacés. La transcription est gardée : seule la sélection et le rendu recommencent.':
    'The current clips are replaced. The transcript is kept: only the selection and the rendering start over.',
  'Relancer la sélection': 'Run the selection again',

  'Touchez la première phrase, puis la dernière.': 'Tap the first sentence, then the last one.',
  'Déjà dans un clip': 'Already in a clip',
  'Choisissez les phrases': 'Choose the sentences',
  'Créer le clip ({n} s)': 'Create the clip ({n} s)',
  '3 minutes au plus.': '3 minutes at most.',
  '3 secondes au moins.': '3 seconds at least.',
}
export default en
