// Carte de commentaire mise à jour après une action (réponse, « Lu », étiquettes, « Traité MCP ») : règles pures,
// testées sous Node (comment-merge.test.ts).
// Les réponses de ces routes (POST /comments/{id}/…, /flags, /agent-done) rendent le commentaire sans ce que seules
// les listes ajoutent : état du mot-clé (`keyword`, GET /inbox/comments), références de la publication (`video_refs`),
// message rendu et références manquantes de la liste « À contacter » (`message`, `missing_refs`, GET /inbox/keyword).
// On les reprend de la carte d'avant tant qu'ils valent encore, pour que la carte ne retombe pas sur le modèle brut
// ({url_music} non rempli) ni ne perde la ligne « Mot-clé : … ».

/** Champs utiles ici (sous-ensemble de `Comment`, api.ts). */
export interface MergeableComment {
  status: string
  private_replied_at: string | null
  reply_mode?: string | null
  video_refs?: Record<string, string>
  keyword?: { rule_id: number; state: string } | null
  message?: string | null
  missing_refs?: string[]
}

/** `next` (réponse du serveur) complété par les champs de liste de `prev` qu'il n'a pas. Le message et les références
 *  dépendent seulement de la publication et de la règle : toujours repris. L'état du mot-clé dépend aussi du
 *  commentaire : repris seulement si rien de ce qui le change n'a bougé (statut, réponse privée, mode de réponse des
 *  étiquettes) ; sinon la ligne disparaît plutôt que d'afficher un état périmé. */
export function keepListFields<T extends MergeableComment>(prev: T, next: T): T {
  const out: T = { ...next }
  if (next.video_refs === undefined && prev.video_refs !== undefined) out.video_refs = prev.video_refs
  if (next.message === undefined && prev.message !== undefined) out.message = prev.message
  if (next.missing_refs === undefined && prev.missing_refs !== undefined) out.missing_refs = prev.missing_refs
  const same = next.status === prev.status && !next.private_replied_at === !prev.private_replied_at
    && (next.reply_mode ?? null) === (prev.reply_mode ?? null)
  if (next.keyword === undefined && prev.keyword !== undefined && same) out.keyword = prev.keyword
  return out
}
