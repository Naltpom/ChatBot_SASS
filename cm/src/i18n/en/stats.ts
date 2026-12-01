// Traductions anglaises (clé = texte français exact passé à t()) : refonte de la page Stats (chiffres clés comparés,
// « À retenir », tableau par groupe / par compte, exports TikTok repliés).
const EN: Record<string, string> = {
  // ---- En-tête et chiffres clés
  '{n} plateformes': '{n} platforms',
  'chiffres relevés plusieurs fois par jour': 'figures collected several times a day',
  'Chiffres clés': 'Key figures',
  'Par rapport à la période d’avant, de même durée': 'Compared with the previous period of the same length',
  'dernier relevé': 'latest reading',
  '{n} j’aime': '{n} likes',
  '{n} vues en moyenne': '{n} views on average',

  // ---- À retenir
  'À retenir': 'Key takeaways',
  'Voir': 'View',
  'Meilleure vidéo :': 'Best video:',
  '({account}), {n} vues.': '({account}), {n} views.',
  'Publiées le': 'Posted on',
  'vos vidéos font {x} fois plus de vues que la moyenne.': 'your videos get {x} times more views than average.',
  'fait {p} de vos vues sur la période.': 'brings {p} of your views over the period.',
  'Plus forte progression :': 'Fastest growth:',
  '{n} abonnés.': '{n} followers.',
  '{n} comptes n’ont rien publié en {d} jours.': '{n} accounts haven’t posted anything in {d} days.',
  '{n} compte n’a rien publié en {d} jours.': '{n} account hasn’t posted anything in {d} days.',

  // ---- Par plateforme, par groupe / par compte
  'publications': 'posts',
  'publication': 'post',
  'groupes': 'groups',
  'Par groupe': 'By group',
  'Détail': 'Breakdown',
  'Gagnés': 'Gained',
  'Afficher ce groupe': 'Show this group',
  'Afficher ce compte': 'Show this account',
  'publ.': 'posts',
  'Voir {n} de plus': 'Show {n} more',
  'Masquer ceux sans publication': 'Hide those without posts',
  '{n} sans publication sur la période': '{n} without posts over the period',
  'abonnés non fournis': 'followers not provided',

  // ---- Replis
  'Exports TikTok Studio': 'TikTok Studio exports',
  'provisoire': 'temporary',
  'Visites du profil et spectateurs, en attendant les statistiques de l’API TikTok.': 'Profile visits and viewers, until the TikTok API provides statistics.',
  'D’où viennent ces chiffres ?': 'Where do these figures come from?',
  'Vues : vues faites chaque jour, toutes vidéos confondues ; engagement et publications : vidéos publiées sur la période.': 'Views: views made each day, across all videos; engagement and posts: videos published during the period.',
}
export default EN
