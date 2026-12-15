// Règles de mot-clé réglées sur le site : ce que l'app sait modifier, et leur nom (testé avec Node).
import type { KeywordRule } from '../../../lib/api'

/** Règle avec des réglages que l'app ne sait pas modifier (étiquettes qui déclenchent, une fois par publication, mot
 *  exact) : en lecture seule ici (« à modifier sur le site »), pour que la fiche de l'app ne les perde ni ne bloque
 *  (une règle déclenchée par étiquette peut n'avoir aucun mot). Auto et Supprimer restent permis. */
export const ruleWebOnly = (r: Pick<KeywordRule, 'words' | 'flags' | 'per_post' | 'match'>) =>
  !!(r.flags?.length || r.per_post || (r.match && r.match !== 'word') || !r.words?.length)

/** Nom d'une règle (titre de la confirmation de suppression…) : ses mots, sinon ses étiquettes. */
export const ruleName = (r: Pick<KeywordRule, 'words' | 'flags'>) =>
  (r.words?.length ? r.words : (r.flags || []).map(f => `#${f}`)).join(', ')
