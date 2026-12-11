// Traductions anglaises (clé = texte français exact passé à t()).
// Accueil en essai /accueil/result (pages/LandingResultPage.tsx et landing/result/).
const EN: Record<string, string> = {
  'Planificateur de vidéos gratuit en bêta · Chapote CM': 'Video scheduler, free during the beta · Chapote CM',
  'Essayer gratuitement': 'Try it free',
  'Rejoindre la bêta': 'Join the beta',

  // Héros
  'Planificateur de vidéos multi-comptes': 'Multi-account video scheduler',
  'Ta vidéo part sur {list}.': 'Your video goes out on {list}.',
  'Ta vidéo part sur tes {n} réseaux.': 'Your video goes out on your {n} networks.',
  'ton podcast': 'your podcast',
  'Envoie le fichier une seule fois, choisis tes comptes et l’heure. Chapote CM publie, même ordinateur éteint.':
    'Upload the file once, pick your accounts and the time. Chapote CM posts it, even with your computer off.',
  'Gratuit pendant la bêta': 'Free during the beta',
  'Tes fichiers hébergés en France (OVHcloud)': 'Your files hosted in France (OVHcloud)',
  'Les autres réseaux': 'The other networks',
  '{names} : {etat}': '{names}: {etat}',
  '{names} : {etat}, {raison}': '{names}: {etat}, {raison}',
  'Le point réseau par réseau': 'Network by network',
  'Fais-le avec tes vrais comptes': 'Do it with your real accounts',

  // Problème
  'Six comptes, six plannings, les mêmes vidéos.': 'Six accounts, six schedules, the same videos.',
  'Chaque réseau a son appli, son planning et ses statistiques. Avec Chapote CM, tu envoies ta vidéo une fois, tu suis un seul planning et tu retrouves tes chiffres au même endroit.':
    'Every network has its own app, schedule and stats. With Chapote CM, you upload your video once, follow one schedule and find your numbers in one place.',
  '« 6 comptes, un planning pour chacun, et les mêmes vidéos à publier partout. Alors j’ai fait l’appli pour moi. »':
    '“6 accounts, a schedule for each, and the same videos to post everywhere. So I built the app for myself.”',
  'Son histoire': 'His story',

  // Étapes
  'Chapote CM te guide jusqu’à ta première vidéo.': 'Chapote CM walks you through to your first video.',
  'Crée ton compte': 'Create your account',
  'Par e-mail, Google ou Apple, puis ton prénom, ton nom et ta date de naissance, qui sert seulement à vérifier l’âge minimum.':
    'With email, Google or Apple, then your first name, last name and date of birth, used only to check the minimum age.',
  'Relie tes comptes': 'Connect your accounts',
  'Par la page de connexion officielle de chaque réseau. Chapote CM ne voit jamais tes mots de passe.':
    'Through each network’s official sign-in page. Chapote CM never sees your passwords.',
  'Envoie ta vidéo une fois': 'Upload your video once',
  'Choisis les comptes, une légende commune ou une par réseau, et l’heure.': 'Pick the accounts, one caption for all or one per network, and the time.',
  'Elle part à l’heure': 'It goes out on time',
  'Même ordinateur éteint. Le planning te montre ce qui est parti, programmé ou en échec, réseau par réseau.':
    'Even with your computer off. The schedule shows what went out, what is scheduled and what failed, network by network.',

  // Réseaux
  'Ce qui marche aujourd’hui, réseau par réseau': 'What works today, network by network',
  'Chaque réseau doit valider Chapote CM avant d’ouvrir la publication. Quand une validation arrive, cette liste change.':
    'Each network has to approve Chapote CM before posting opens. When an approval comes through, this list changes.',

  // Fonctionnalités
  'Ce que tu gagnes': 'What you get',
  'Tout ce qu’il faut pour publier régulièrement, sans jongler entre les applis de chaque réseau.':
    'Everything you need to post regularly, without juggling each network’s app.',
  'Ce qui est programmé, ce qui est parti et ce qui a échoué, jour par jour et réseau par réseau. Une publication en échec se relance depuis le planning, quand le réseau l’accepte.':
    'What is scheduled, what went out and what failed, day by day and network by network. A failed post can be retried from the schedule when the network allows it.',
  'Statistiques et commentaires': 'Stats and comments',
  'Tes chiffres et tes commentaires réunis.': 'Your numbers and comments together.',
  'Vues, abonnés et engagement sur 7 jours, 30 jours, 90 jours ou un an, et tes commentaires rangés par étiquettes. YouTube pour l’instant ; les autres réseaux suivent leurs validations.':
    'Views, subscribers and engagement over 7 days, 30 days, 90 days or a year, and your comments sorted by labels. YouTube for now; the other networks follow as they approve us.',
  'En équipe': 'As a team',
  'Par client, artiste ou chaîne.': 'By client, artist or channel.',
  'Range tes comptes en groupes, puis partage un groupe avec le rôle Admin, Peut publier ou Lecture seule.':
    'Sort your accounts into groups, then share a group with the Admin, Can post or Read only role.',

  // Fondateur
  'Pourquoi Chapote CM': 'Why Chapote CM',
  'J’ai créé un compte Instagram, puis un second. Pour plus de visibilité, j’ai ajouté TikTok et YouTube. Là, une vraie galère : 6 comptes, un planning pour chacun, et les mêmes vidéos à publier partout.':
    'I created an Instagram account, then a second one. For more reach, I added TikTok and YouTube. That’s when it got painful: 6 accounts, a schedule for each, and the same videos to post everywhere.',
  'Les outils d’automatisation que j’ai essayés ne me montraient ni le visuel, ni le suivi des statistiques. Alors j’ai fait l’appli pour moi. Puis, au fil des demandes d’accès aux API de TikTok, Meta et YouTube, pour tout le monde.':
    'The automation tools I tried showed me neither the visuals nor the stats. So I built the app for myself. Then, as I applied for API access with TikTok, Meta and YouTube, for everyone.',
  'Je la veux simple, pour celles et ceux qui veulent juste partager leur contenu, au prix le plus bas possible. Pendant la bêta, elle est gratuite. En échange, je te demande tes retours : ce sont eux qui décident de la suite.':
    'I want it simple, for people who just want to share their content, at the lowest possible price. During the beta, it’s free. In return, I ask for your feedback: it decides what comes next.',

  // Questions
  'Rien pendant la bêta. Aucun prix n’est décidé pour la suite : ce que les bêta-testeurs en disent fait partie de la décision.':
    'Nothing during the beta. No price has been set for later: what beta testers say is part of the decision.',
  'YouTube : tes vidéos et Shorts partent à l’heure choisie. Podcast : Chapote héberge le flux RSS de ton émission. LinkedIn : tu publies sur ton profil personnel, sans statistiques pour l’instant. TikTok : tes vidéos partent en brouillon ou en privé tant que l’audit de TikTok est en cours. Instagram, Threads et Facebook arrivent dès que Meta valide l’application.':
    'YouTube: your videos and Shorts go out at the time you choose. Podcast: Chapote hosts your show’s RSS feed. LinkedIn: you post on your personal profile, without stats for now. TikTok: your videos go out as drafts or private while TikTok’s audit is under way. Instagram, Threads and Facebook arrive as soon as Meta approves the app.',
  'Tu relies chaque réseau par sa page de connexion officielle. Chapote CM ne voit jamais tes mots de passe, et tu peux retirer l’accès à tout moment, depuis Chapote CM ou depuis le réseau.':
    'You connect each network through its official sign-in page. Chapote CM never sees your passwords, and you can revoke access at any time, from Chapote CM or from the network.',
  'Chez Chapote, dans un espace privé hébergé en France (OVHcloud). Tu peux faire supprimer tes médias 7, 30 ou 90 jours après leur publication.':
    'With Chapote, in a private space hosted in France (OVHcloud). You can have your media deleted 7, 30 or 90 days after they are posted.',
  'Un outil pour planifier tes vidéos une fois et les publier sur plusieurs comptes et plusieurs réseaux, puis suivre tes statistiques et tes commentaires au même endroit.':
    'A tool to schedule your videos once and post them to several accounts and networks, then follow your stats and comments in one place.',

  // Fin
  'Ta prochaine vidéo part à l’heure sur {list}.': 'Your next video goes out on time on {list}.',
  'Ta prochaine vidéo part à l’heure, sur tes {n} réseaux.': 'Your next video goes out on time, on your {n} networks.',
  'Gratuit pendant la bêta. Tu retires l’accès d’un réseau quand tu veux.': 'Free during the beta. Revoke a network’s access whenever you like.',
}
export default EN
