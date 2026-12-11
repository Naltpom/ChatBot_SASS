// Questions fréquentes : toutes sur /old-accueil ; l'accueil « / » en reprend une partie (accueil/accueil-logic.ts →
// FAQ_ACCUEIL), publiée telle quelle en données structurées FAQPage (scripts/prerender.mjs, par prerender.tsx). Texte
// brut, sans variable ni balise : le texte déclaré aux moteurs est exactement celui de la page. Clés françaises à passer
// à t().
export const FAQ: readonly (readonly [question: string, answer: string])[] = [
  ['Chapote CM, c’est quoi ?',
    'Un outil pour planifier et publier tes contenus sur tes réseaux sociaux, sur tous tes comptes en une fois, puis suivre tes statistiques et tes commentaires au même endroit. Il est pensé pour les community managers, les créateurs, les agences et les marques.'],
  ['Quels réseaux puis-je utiliser aujourd’hui ?',
    'Sept réseaux. YouTube : tes vidéos et Shorts partent à l’heure choisie. Instagram, Threads et Facebook : tes publications partent à l’heure choisie. Podcast : Chapote héberge le flux RSS de ton émission. LinkedIn : tu publies sur ton profil personnel, sans statistiques pour l’instant. TikTok : ta vidéo arrive dans ton app TikTok, en brouillon ou publiée en privé, et tu valides la publication. Le détail, réseau par réseau, est sur la page Fonctionnalités.'],
  ['Content, Community, Clip et Chain, c’est quoi ?',
    'Les apps de Chapote CM, sous un seul compte et dans un même menu. Content Manager (planning, publication, statistiques) et Community Manager (commentaires) sont incluses dans chaque compte. Clip Maker, qui découpe une vidéo longue en clips courts, est ouvert sur invitation. Chain Maker, pour les automatisations, est réservé à l’équipe Chapote pour l’instant.'],
  ['Faut-il créer un nouveau compte ?',
    'Pas si tu as déjà un compte Chapote : c’est le même sur chapote.fr, music.chapote.fr et cm.chapote.fr. Sinon, tu en crées un avec ton e-mail, avec Google ou avec Apple.'],
  ['Mes comptes sont-ils en sécurité ?',
    'Tu relies chaque réseau par sa page de connexion officielle. Chapote CM ne voit jamais tes mots de passe, et tu peux retirer l’accès à tout moment, depuis Chapote CM ou depuis le réseau. Chaque réseau a sa page de confidentialité, en bas de cette page.'],
  ['Où sont stockés mes fichiers ?',
    'Chez Chapote, dans un espace privé hébergé en France (OVHcloud). Tu n’as pas besoin de Google Drive : il reste facultatif, pour les comptes qui en avaient déjà relié un. Tes fichiers restent dans la limite du quota de ton espace ; quand il est plein, Chapote te demande ton accord avant de retirer le média des publications les plus anciennes déjà parties, jamais celui d’une publication programmée. Tu peux aussi faire supprimer tes médias 7, 30 ou 90 jours après leur publication.'],
  ['Combien ça coûte ?',
    'Rien pendant la bêta. Si un abonnement arrive un jour, les bêta-testeurs garderont une certaine liberté.'],
  ['Puis-je travailler en équipe ?',
    'Oui. Range tes comptes en groupes, par client, artiste ou chaîne, et partage un groupe avec d’autres personnes. Chacune voit son planning et ses statistiques selon son rôle : Admin, Peut publier ou Lecture seule.'],
]
