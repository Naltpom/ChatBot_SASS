// FICHIER COPIÉ depuis shared/cm-core/i18n-en.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Dictionnaire anglais COMMUN au site et à l'app : les textes affichés des deux côtés, une seule traduction.
// Ne modifiez que shared/cm-core/ (`node shared/sync.mjs` recopie ce fichier dans cm/src/core/ et mobile/src/core/).
// Chaque projet le place SOUS son dictionnaire propre : cm/src/i18n/index.ts et mobile/src/lib/i18n.ts font
// `{ ...EN_SHARED, ...propres }`. Un seul point d'entrée : l'app n'a qu'un import à ne pas oublier (stats.ts, importé
// un par un, ne s'affichait jamais). Une surcharge propre doit être déclarée (`// propre : <raison>`), sinon
// `npm run i18n:check` la refuse, comme une clé propre qui répète la commune.
import commun from './i18n-en-commun.ts'
import publication from './i18n-en-publication.ts'
import planning from './i18n-en-planning.ts'
import bibliotheque from './i18n-en-bibliotheque.ts'
import comptes from './i18n-en-comptes.ts'
import commentaires from './i18n-en-commentaires.ts'
import stats from './i18n-en-stats.ts'
import reglages from './i18n-en-reglages.ts'
import lancement from './i18n-en-lancement.ts'
import notifications from './i18n-en-notifications.ts'

export const EN_SHARED: Readonly<Record<string, string>> = {
  ...commun, ...publication, ...planning, ...bibliotheque, ...comptes, ...commentaires, ...stats, ...reglages, ...lancement,
  ...notifications,
}
