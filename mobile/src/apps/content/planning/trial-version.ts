// Version d'essai affichée dans la fiche de publication : choix fait dans l'encart des versions, puis publication et
// fichier de cette version pour l'aperçu et Télécharger. Règle du choix : core/trial-compare (shownVersion).
import { useState } from 'react'
import { getAsset, getPost } from '../../../lib/api'
import { useLoad } from '../../../lib/session'
import { showTrialCompare, shownVersion } from '../../../core/apps/content/composer/trial-compare.ts'
import { loadedFor } from './sheet'
import { getTrialStats } from './trials'

/** `id` : publication ouverte, affichée par défaut. Mêmes clés de chargement que la fiche : une version déjà chargée,
 *  ici ou ouverte comme fiche, revient de la mémoire sans attendre. */
export function useShownVersion(id: number, org: number | null) {
  const [selected, setSelected] = useState<number | null>(null)
  // Route absente ou en erreur : pas d'encart ; un encart déjà affiché reste (le chargeur garde ses données).
  const stats = useLoad(() => getTrialStats(id), [id], 'post-sheet-trials')
  const trials = stats.data && showTrialCompare(stats.data) ? stats.data : null
  const shownId = shownVersion(trials?.versions ?? [], selected, id) ?? id
  const other = shownId === id ? null : shownId
  const post = useLoad(() => (other ? getPost(other) : Promise.resolve(null)), [other], 'post-sheet')
  const otherPost = loadedFor(post.data, other)
  const assetId = otherPost?.asset_id ?? null
  const asset = useLoad(() => (assetId ? getAsset(org, assetId).catch(() => null) : Promise.resolve(null)), [assetId], 'post-sheet-asset')
  return {
    trials,
    shownId,
    trial: trials?.versions.find(v => v.post_id === shownId) ?? null,
    /** Publication et fichier de la version choisie ; null pour la publication ouverte ou pendant le chargement. */
    post: otherPost,
    asset: loadedFor(asset.data, assetId),
    error: other && !otherPost && !post.loading ? post.error : null,
    select: setSelected,
    reload: () => { stats.reload(); if (other) { post.reload(); asset.reload() } },
  }
}
