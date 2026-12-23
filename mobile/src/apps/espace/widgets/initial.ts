// Contenu d'un widget tant que l'app ne l'a jamais actualisé : aucun texte (l'app traduit les siens), ni lien (le
// schéma dépend de la build). Aucun import à l'exécution : lu aussi par l'extension du widget.
import type { AllProps } from './logic.ts'

export const INITIAL: AllProps = {
  UpcomingPosts: { title: 'Chapote CM', empty: '…', more: null, items: [], url: '', newUrl: '', newLabel: '+' },
  Comments: { title: 'Chapote CM', count: '—', countLabel: '', countLine: '—', empty: '…', items: [], url: '' },
  Audience: { title: 'Chapote CM', subtitle: '', rows: [], url: '' },
  LastVideo: { title: 'Chapote CM', name: '', account: '', headline: '—', sentence: '', tone: 'neutral', detail: '', url: '' },
  NewPost: { label: 'Chapote CM', hint: '', url: '' },
}
