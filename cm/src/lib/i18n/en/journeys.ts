// Traductions anglaises (clé = texte français exact passé à t()).
// Parcours d'inscription cachés (pages/parcours) et leur entonnoir dans « Bêta et lancement ».
const EN: Record<string, string> = {
  // Cadre, retours de connexion, parcours à venir
  'Choisis la vidéo et l’heure d’abord. Le compte se crée ensuite, en deux minutes.': 'Pick the video and the time first. The account comes next, in two minutes.',
  'Tu as refusé l’accès : rien n’a été connecté.': 'You declined access: nothing was connected.',
  'Connexion interrompue ({reason}).': 'Connection interrupted ({reason}).',
  'Bienvenue ! Votre vidéo part dans votre Google Drive et sera publiée à l’heure prévue.': 'Welcome! Your video is going to your Google Drive and will be published at the planned time.',
  'Connexion en cours…': 'Connecting…',
  'Revenir à ma publication': 'Back to my post',
  'Bientôt ici': 'Coming soon',
  'Ce parcours n’est pas encore ouvert. Vous pouvez déjà créer votre compte.': 'This sign-up path isn’t open yet. You can already create your account.',
  'Créer mon compte': 'Create my account',
  // Étapes
  'Ta vidéo': 'Your video',
  'Où publier': 'Where to post',
  'Ton compte': 'Your account',
  // 1. La vidéo
  'Le texte sous la vidéo, avec tes #hashtags': 'The text under the video, with your #hashtags',
  'Planifie ta vidéo': 'Schedule your video',
  'Sans créer de compte d’abord : choisis la vidéo, écris la légende, choisis l’heure. Le compte se crée juste après.':
    'No account needed first: pick the video, write the caption, choose the time. The account comes right after.',
  'Choisis de nouveau la vidéo : l’envoi précédent n’est pas allé au bout.': 'Pick the video again: the previous upload didn’t finish.',
  'Choisir la vidéo': 'Choose the video',
  'Jour et heure de publication': 'Publishing date and time',
  'Au moins {n} minutes après maintenant : le temps de finaliser ton inscription.': 'At least {n} minutes from now: time to finish signing up.',
  'Choisis une heure au moins {n} minutes après maintenant : le temps de finaliser ton inscription.':
    'Choose a time at least {n} minutes from now: time to finish signing up.',
  'Envoi de la vidéo… {p} %': 'Uploading the video… {p}%',
  'Continuer : choisir où publier': 'Continue: choose where to post',
  'La vidéo est gardée sur les serveurs de Chapote le temps de votre inscription, puis rangée dans votre Google Drive.':
    'The video stays on Chapote’s servers while you sign up, then goes to your Google Drive.',
  'la vidéo': 'the video',
  'le titre': 'the title',
  // 2. Où publier
  'Où publier ?': 'Where to post?',
  'Connecte le compte où la vidéo doit partir. La connexion se fait sur la page officielle du réseau, puis tu reviens ici.':
    'Connect the account the video should go to. You sign in on TikTok, Google or Instagram, then come back here.',
  'Vidéo reçue': 'Video received',
  'Publication impossible pour le moment': 'Can’t post for now',
  'Programmation…': 'Scheduling…',
  'choisis au moins un compte': 'choose at least one account',
  '{account} : lecture des options en cours': '{account}: reading the options',
  '{account} : publication impossible pour le moment': '{account}: can’t post for now',
  '{account} : choisis qui peut voir la vidéo': '{account}: choose who can see the video',
  '{account} : indique si la vidéo est conçue pour les enfants': '{account}: say whether the video is made for kids',
  'une heure au moins {n} minutes après maintenant': 'a time at least {n} minutes from now',
  // 3. Planning et finalisation
  'Temps restant : {t}': 'Time left: {t}',
  'Votre vidéo est prête. Il vous reste {n} minutes pour finaliser votre inscription et connecter un Google Drive.':
    'Your video is ready. You have {n} minutes left to finish signing up and connect a Google Drive.',
  'Ton planning': 'Your schedule',
  'Programmée. Elle partira à l’heure prévue, une fois ton inscription finalisée.': 'Scheduled. It will go out at the planned time, once you’ve finished signing up.',
  'Tout effacer (vidéo, publication et comptes connectés) et recommencer ?': 'Erase everything (video, post and connected accounts) and start over?',
  'Tout effacer et recommencer': 'Erase everything and start over',
  'Finaliser l’inscription': 'Finish signing up',
  'Chapote CM est réservé aux {n} ans et plus : l’inscription ne peut pas être finalisée.': 'Chapote CM is for people aged {n} and over: sign-up can’t be finished.',
  'Continuer : connecter Google Drive': 'Continue: connect Google Drive',
  'Trois informations, puis Google Drive.': 'Three details, then Google Drive.',
  'Compte : {email}': 'Account: {email}',
  'Votre vidéo est prête. Il vous reste moins d’une minute pour finaliser votre inscription et connecter un Google Drive.':
    'Your video is ready. You have less than a minute left to finish signing up and connect a Google Drive.',
  'Ex. : Tuto coiffure en 30 secondes': 'E.g.: 30-second hair tutorial',
  'Il manque : {items}.': 'Still missing: {items}.',
  'Mot de passe trop court : 8 caractères minimum.': 'Password too short: 8 characters minimum.',
  'Vos vidéos sont rangées dans votre Google Drive, dans un dossier « cm.chapote.fr ». Chapote ne voit que ce dossier.':
    'Your videos are stored in your Google Drive, in a “cm.chapote.fr” folder. Chapote only sees that folder.',
  'Le temps est écoulé': 'Time’s up',
  'Ton inscription n’a pas été finalisée à temps': 'Your sign-up wasn’t finished in time',
  'La vidéo, la publication programmée et les comptes connectés ont été effacés. Rien n’a été publié.':
    'The video, the scheduled post and the connected accounts have been erased. Nothing was published.',
  'Recommencer': 'Start over',
  // Bêta et lancement : entonnoir des parcours
  'Parcours d’inscription': 'Sign-up paths',
  'Période': 'Period',
  'Depuis le début': 'Since the start',
  '30 jours': '30 days',
  '7 jours': '7 days',
  'Adresses cachées (à envoyer vous-même), accès bêta direct. Chaque visiteur compte une fois par étape.':
    'Hidden links (send them yourself), direct beta access. Each visitor counts once per step.',
  'Classique': 'Classic',
  'Planifier d’abord': 'Schedule first',
  'Discussion guidée': 'Guided conversation',
  'Parcours ouvert': 'Path opened',
  'Compte créé': 'Account created',
  'Compte connecté': 'Account connected',
  'Publication programmée': 'Post scheduled',
  'Drive connecté': 'Drive connected',
  'Première publication partie': 'First post sent',
  '{n} comptes créés': '{n} accounts created',
  '{n} en cours': '{n} in progress',
  '{n} temps écoulé': '{n} timed out',
  'Zone temporaire des vidéos : {used} utilisés sur {total}.': 'Temporary video area: {used} used of {total}.',
  // Parcours sans Google Drive : fin d'inscription et place des vidéos
  'Dernière étape : crée ton compte pour garder tout ça.': 'Last step: create your account to keep all this.',
  'Avec environ {n} vidéos programmées en même temps, cela représente à peu près {size} ({note}).': 'With about {n} videos scheduled at once, that comes to roughly {size} ({note}).',
  'Chapote garde ces fichiers pour toi, avec tes publications.': 'Chapote keeps these files for you, with your posts.',
  'Elle est gardée par Chapote avec tes publications. {max} au plus.': 'Chapote keeps it with your posts. {max} max.',
  'La vidéo est gardée par Chapote avec tes publications.': 'Chapote keeps the video with your posts.',
  'Il te reste {n} minutes pour finaliser ton inscription.': 'You have {n} minutes left to finish signing up.',
  'Il te reste moins d’une minute pour finaliser ton inscription.': 'You have less than a minute left to finish signing up.',
  'Ta vidéo est prête. Il te reste {n} minutes pour finaliser ton inscription.': 'Your video is ready. You have {n} minutes left to finish signing up.',
  'Ta vidéo est prête. Il te reste moins d’une minute pour finaliser ton inscription.': 'Your video is ready. You have less than a minute left to finish signing up.',
  'Terminer mon inscription': 'Finish signing up',
  'Trois informations, et c’est fini.': 'Three details, and you’re done.',
  'Bienvenue ! Ta vidéo est programmée et sera publiée à l’heure prévue.': 'Welcome! Your video is scheduled and will be published at the planned time.',
  'Bienvenue ! Ton compte est prêt : retrouve ta vidéo de test dans ton planning.': 'Welcome! Your account is ready: find your test video in your planning.',
}
export default EN
