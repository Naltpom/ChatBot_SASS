// Textes des onglets Signalements et Morceau du jour (anglais et français).
import type { Lang } from '../../i18n'

const en = {
  repHint: 'Reports from the app. Hide removes the content for everyone (a post is declined); private messages are only shown here once reported.',
  repOpen: 'To review', repHidden: 'Hidden', repDismissed: 'Dismissed',
  repKind: { post: 'Song', comment: 'Comment', message: 'Message', profile: 'Profile' },
  repBy: (who: string | null) => `reported by @${who ?? '?'}`,
  repAuthor: (who: string | null) => `author @${who ?? '?'}`,
  repGone: 'Content deleted',
  repHide: 'Hide', repDismiss: 'Dismiss',
  noReports: 'No report.',
  dayHint: 'Every day, the most liked song of the last 7 days (never twice the same song, never twice the same original) becomes a Ghost Hands video.',
  dayAuto: 'Elect automatically', dayHour: 'at', dayManual: 'Manual: you pick below.',
  dayToday: 'Today’s pick', dayNone: 'No song elected today.',
  dayCandidates: 'Candidates', noCandidates: 'No liked song this week.',
  dayPick: 'Elect today', dayUnpick: 'Cancel', dayNotes: 'Notes (JSON)',
  dayRecent: (n: number) => `${n} like${n > 1 ? 's' : ''} this week`,
  dayHistory: 'Elected', dayVideos: 'Video links (one per line)', daySave: 'Save links', daySaved: 'Saved.',
  dayAutoTag: 'auto',
}
export type SocialText = typeof en

const fr: SocialText = {
  repHint: 'Signalements venus de l’app. Masquer retire le contenu pour tout le monde (une publication est écartée) ; un message privé n’est visible ici que s’il est signalé.',
  repOpen: 'À examiner', repHidden: 'Masqués', repDismissed: 'Classés',
  repKind: { post: 'Morceau', comment: 'Commentaire', message: 'Message', profile: 'Profil' },
  repBy: who => `signalé par @${who ?? '?'}`,
  repAuthor: who => `auteur @${who ?? '?'}`,
  repGone: 'Contenu supprimé',
  repHide: 'Masquer', repDismiss: 'Classer',
  noReports: 'Aucun signalement.',
  dayHint: 'Chaque jour, le morceau le plus aimé des 7 derniers jours (jamais deux fois le même, ni deux fois le même morceau d’origine) devient une vidéo Ghost Hands.',
  dayAuto: 'Élire automatiquement', dayHour: 'à', dayManual: 'Manuel : vous choisissez ci-dessous.',
  dayToday: 'Élu du jour', dayNone: 'Aucun morceau élu aujourd’hui.',
  dayCandidates: 'Candidats', noCandidates: 'Aucun morceau aimé cette semaine.',
  dayPick: 'Élire aujourd’hui', dayUnpick: 'Annuler', dayNotes: 'Notes (JSON)',
  dayRecent: n => `${n} like${n > 1 ? 's' : ''} cette semaine`,
  dayHistory: 'Élus', dayVideos: 'Liens des vidéos (un par ligne)', daySave: 'Enregistrer les liens', daySaved: 'Enregistré.',
  dayAutoTag: 'auto',
}

export const socialText = (lang: Lang): SocialText => (lang === 'fr' ? fr : en)
