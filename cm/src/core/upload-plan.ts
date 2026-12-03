// FICHIER COPIÉ depuis shared/cm-core/upload-plan.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Envoi d'un fichier par morceaux (vidéo, image, élément d'un carrousel), commun au site (cm/) et à l'app (mobile/) :
// découpage. L'envoi lui-même reste propre à chaque projet (Blob.slice et fetch sur le site,
// expo-file-system et expo/fetch dans l'app), comme ses reprises (3 sur le site ; 4 dans l'app, 401 compris : la
// session du téléphone se renouvelle). Chemins : partPath, coverPath (api-paths.ts). Source unique : shared/cm-core/.

/** Un morceau : son numéro (PUT …/parts/{index}), son début et sa longueur en octets. */
export interface Part { index: number; start: number; length: number }

/** Morceaux d'un fichier, même règle que le serveur (part_count = ⌈taille / part_size⌉) : `partSize` octets, le
 *  dernier plus court. Taille ou morceau nuls : rien à envoyer. Le repli quand l'API ne donne pas `part_size`
 *  (`part_size || taille`) reste à l'appelant. */
export function partPlan(size: number, partSize: number): Part[] {
  if (!(size > 0) || !(partSize > 0)) return []
  const out: Part[] = []
  for (let i = 0, start = 0; start < size; i++, start += partSize) out.push({ index: i, start, length: Math.min(partSize, size - start) })
  return out
}

/** Couverture personnalisée : 8 Mo au plus (refus du serveur au-delà). L'app refuse avant l'envoi ; le site laisse
 *  le serveur répondre. */
export const COVER_MAX_BYTES = 8 * 1024 * 1024
