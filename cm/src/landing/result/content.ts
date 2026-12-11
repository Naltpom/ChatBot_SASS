// Textes de l'accueil /accueil/result. Rien d'inventé : pas d'avis, pas de chiffre d'utilisateurs, pas de prix futur.
// Clés françaises à passer à t().
import imgPlanning from '../planning.webp'
import imgStats from '../stats.webp'

export const CTA = 'Planifier mes vidéos gratuitement'
/** Bêta privée (CM_APP_AVAILABLE=false) : l'inscription réserve une place sur la liste. */
export const CTA_BETA = 'Rejoindre la bêta privée'
/** Bouton court de l'en-tête, une fois le bouton du héros sorti de l'écran. */
export const CTA_SHORT = 'Essayer gratuitement'
export const CTA_SHORT_BETA = 'Rejoindre la bêta'
export const FEEDBACK = '/avis'

export interface Feature { k: string; title: string; text: string; img?: string; alt?: string }

export const FEATURES: readonly Feature[] = [
  { k: 'Planning', title: 'Toute ta semaine d’un coup d’œil.', img: imgPlanning,
    text: 'Ce qui est programmé, ce qui est parti et ce qui a échoué, jour par jour et réseau par réseau. Une publication en échec se relance depuis le planning, quand le réseau l’accepte.',
    alt: 'Le planning : la semaine, et les publications du jour sur TikTok, YouTube, LinkedIn et en podcast' },
  { k: 'Statistiques et commentaires', title: 'Tes chiffres et tes commentaires réunis.', img: imgStats,
    text: 'Vues, abonnés et engagement sur 7 jours, 30 jours, 90 jours ou un an, et tes commentaires rangés par étiquettes. YouTube pour l’instant ; les autres réseaux suivent leurs validations.',
    alt: 'Écran Statistiques : vues, abonnés, engagement et publications sur 30 jours' },
  { k: 'En équipe', title: 'Par client, artiste ou chaîne.',
    text: 'Range tes comptes en groupes, puis partage un groupe avec le rôle Admin, Peut publier ou Lecture seule.' },
]

export const FOUNDER: readonly string[] = [
  'J’ai créé un compte Instagram, puis un second. Pour plus de visibilité, j’ai ajouté TikTok et YouTube. Là, une vraie galère : 6 comptes, un planning pour chacun, et les mêmes vidéos à publier partout.',
  'Les outils d’automatisation que j’ai essayés ne me montraient ni le visuel, ni le suivi des statistiques. Alors j’ai fait l’appli pour moi. Puis, au fil des demandes d’accès aux API de TikTok, Meta et YouTube, pour tout le monde.',
  'Je la veux simple, pour celles et ceux qui veulent juste partager leur contenu, au prix le plus bas possible. Pendant la bêta, elle est gratuite. En échange, je te demande tes retours : ce sont eux qui décident de la suite.',
]

/** Questions de l'accueil, la plus décisive d'abord (le prix). Texte brut, sans variable. */
export const FAQ_RESULT: readonly (readonly [question: string, answer: string])[] = [
  ['Combien ça coûte ?',
    'Rien pendant la bêta. Aucun prix n’est décidé pour la suite : ce que les bêta-testeurs en disent fait partie de la décision.'],
  ['Quels réseaux puis-je utiliser aujourd’hui ?',
    'YouTube : tes vidéos et Shorts partent à l’heure choisie. Instagram, Threads et Facebook : tes publications partent à l’heure choisie. Podcast : Chapote héberge le flux RSS de ton émission. LinkedIn : tu publies sur ton profil personnel, sans statistiques pour l’instant. TikTok : ta vidéo arrive dans ton app TikTok, en brouillon ou publiée en privé, et tu valides la publication.'],
  ['Mes comptes sont-ils en sécurité ?',
    'Tu relies chaque réseau par sa page de connexion officielle. Chapote CM ne voit jamais tes mots de passe, et tu peux retirer l’accès à tout moment, depuis Chapote CM ou depuis le réseau.'],
  ['Où sont stockés mes fichiers ?',
    'Chez Chapote, dans un espace privé hébergé en France (OVHcloud). Tu peux faire supprimer tes médias 7, 30 ou 90 jours après leur publication.'],
  ['Puis-je travailler en équipe ?',
    'Oui. Range tes comptes en groupes, par client, artiste ou chaîne, et partage un groupe avec d’autres personnes. Chacune voit son planning et ses statistiques selon son rôle : Admin, Peut publier ou Lecture seule.'],
  ['Faut-il créer un nouveau compte ?',
    'Pas si tu as déjà un compte Chapote : c’est le même sur chapote.fr, music.chapote.fr et cm.chapote.fr. Sinon, tu en crées un avec ton e-mail, avec Google ou avec Apple.'],
  ['Chapote CM, c’est quoi ?',
    'Un outil pour planifier tes vidéos une fois et les publier sur plusieurs comptes et plusieurs réseaux, puis suivre tes statistiques et tes commentaires au même endroit.'],
]
