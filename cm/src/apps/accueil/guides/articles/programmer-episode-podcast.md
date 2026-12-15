# Programmer un épisode de podcast avec un flux RSS gratuit

Pour programmer un épisode de podcast, il te faut un hébergeur qui publie ton flux RSS à l'heure choisie : Spotify, Apple Podcasts et les autres applis d'écoute relisent ce flux et ajoutent l'épisode toutes seules. Chapote CM héberge ce flux gratuitement pendant la bêta : tu programmes un son ou une vidéo vers ton émission, et l'épisode entre dans le flux à sa date. L'inscription sur chaque plateforme se fait une seule fois, à la main.

## Comment marche la diffusion d'un podcast

Un podcast n'est pas « envoyé » à Spotify ou à Apple. Il vit dans un flux RSS, un fichier public qui liste l'émission (titre, image, catégories) et ses épisodes (son, titre, description, date). Les plateformes d'écoute lisent ce flux régulièrement et reprennent chaque nouvel épisode.

Programmer un épisode revient donc à dire à ton hébergeur : « fais entrer ce son dans le flux tel jour, à telle heure ». C'est exactement ce que fait Chapote CM.

## Ce que fait Chapote CM pour ton podcast

- **Un flux RSS par émission**, servi à une adresse du type `https://cm.chapote.fr/podcast/ton-emission.xml`.
- **Des épisodes programmés** depuis la même « Nouvelle publication » que tes vidéos : un fichier MP3 ou M4A est gardé tel quel ; une vidéo (MP4, MOV, WebM) donne un épisode avec son son. Formats et limites : [types de publication](/types-de-publication).
- **Les réglages que demandent Apple et Spotify** : titre, description, auteur, langue, une à trois catégories officielles d'Apple Podcasts, image carrée de 1 400 à 3 000 px, contenu explicite ou non, émission épisodique ou en série.
- **Par épisode** : titre, description, numéro d'épisode et de saison, type (complet, bande-annonce, bonus), image et transcription facultatives (VTT, SRT, TXT ou JSON).
- **Un aperçu du flux** qui liste ce qui manque avant l'inscription.
- **Des écoutes comptées par Chapote CM**, par jour et par application, une par personne et par épisode sur 24 h, robots exclus.

Les fichiers sont hébergés en France (OVHcloud). Le détail des données traitées est dans la [politique de confidentialité des podcasts](/legal/podcast-confidentialite).

## Créer ton émission

1. Crée ton compte sur [Chapote CM](/inscription), puis ouvre Mes réseaux → Connecter un compte → Podcast.
2. Remplis le titre, la description, l'auteur et la langue.
3. Indique l'e-mail du propriétaire. Il sera **public dans le flux** et recevra les codes de vérification des plateformes : prends une adresse dédiée (podcast@ton-domaine.fr), pas ton adresse personnelle.
4. Choisis une à trois catégories et le type d'émission.
5. Ajoute l'image : un carré de 1 400 à 3 000 px, en JPEG ou PNG.
6. Vérifie l'adresse du flux. Elle est tirée du titre et se fige au premier épisode publié : les plateformes suivront cette adresse.
7. Laisse cochée l'option « Verrouiller le flux » si tu ne veux pas qu'un autre hébergeur puisse importer ton émission.

## Programmer un épisode

1. Ouvre Nouvelle publication et choisis ton fichier : un son (MP3, M4A) ou une vidéo.
2. Coche ton émission parmi les comptes. Tu peux cocher en même temps ta chaîne YouTube ou d'autres réseaux pour publier la version vidéo.
3. Dans le panneau Podcast, garde le titre et la légende communs ou écris-en d'autres pour l'épisode, puis ajoute si besoin le numéro, la saison et le type.
4. Choisis la date et l'heure, puis valide.
5. Chapote CM prépare le son. L'épisode n'entre dans le flux qu'une fois son son prêt et son heure passée.

Ensuite, les plateformes relisent le flux toutes les quelques heures : l'épisode apparaît chez elles avec un délai qui dépend de chacune, pas à la minute près.

Si tu publies aussi la vidéo sur YouTube, le guide [programmer un Short YouTube](/guides/programmer-short-youtube) détaille cette partie.

## Inscrire ton flux sur Spotify et Apple Podcasts

L'inscription se fait **une seule fois par plateforme**, avec au moins un épisode déjà publié : les plateformes refusent un flux vide. Dans Chapote CM, le bouton « Inscrire sur les plateformes » de ton émission donne le lien et les étapes de chacune.

| Plateforme | Où inscrire le flux | Vérification |
|---|---|---|
| Spotify | Spotify for Creators : « Find an existing show », puis « Somewhere else », coller l'adresse du flux ([aide de Spotify](https://support.spotify.com/us/creators/article/claiming-your-podcast-on-spotify-for-creators/)) | Code à 8 chiffres envoyé à l'e-mail du flux |
| Apple Podcasts | Apple Podcasts Connect : « + », « New Show », « Add a show with an RSS feed » ([aide d'Apple](https://podcasters.apple.com/support/submit-a-show)) | Validation technique du flux, puis revue par Apple |
| YouTube Music | YouTube Studio : Créer → Nouveau podcast → Envoyer un flux RSS ([aide de YouTube](https://support.google.com/youtube/answer/13525207?hl=fr)) | Ouvert dans une liste de pays, dont la France ([liste](https://support.google.com/youtube/answer/14106258?hl=fr)) |
| Deezer, Amazon Music | Leur espace podcasteurs, adresse du flux à coller | Selon la plateforme |
| Podcast Index | Page « Add », sans compte | Aucune |

Apple demande un flux public, sans mot de passe, et des fichiers servis par un serveur qui accepte les requêtes par plages d'octets ([exigences d'Apple](https://podcasters.apple.com/support/829-validate-your-podcast)) : c'est le cas du flux de Chapote CM. Une fois l'émission acceptée, tu peux noter son adresse sur chaque plateforme dans Chapote CM pour la retrouver.

Une émission ne peut être revendiquée qu'une fois sur Spotify for Creators : si quelqu'un de ton équipe l'a déjà fait, demande-lui de t'inviter.

## Ce que Chapote CM ne fait pas

- **Il ne se connecte pas à tes comptes Spotify ou Apple.** Il n'y a aucun jeton : tu inscris le flux toi-même, et tu retires l'émission chez eux toi-même si besoin.
- **Pas de podcast vidéo dans le flux.** D'une vidéo, Chapote CM ne garde que le son pour l'épisode. Pour la vidéo, publie-la à côté sur YouTube.
- **Pas les statistiques des plateformes.** Les écoutes affichées sont celles que Chapote CM compte lui-même quand une appli télécharge le son. Les chiffres propres à Spotify ou à Apple restent dans leurs espaces.
- **Pas de monétisation ni de publicité insérée.**
- **Pas d'import d'une émission existante** depuis un autre hébergeur, ni de redirection automatique du flux vers un autre hébergeur si tu pars.
- **Pas d'épisode par l'assistant IA** : le [connecteur MCP](/connecteur-mcp) programme des vidéos et des posts, mais le son d'un podcast passe par l'app. Voir [publier sur les réseaux depuis une IA](/guides/publier-reseaux-sociaux-depuis-une-ia).

Côté stockage, les fichiers de tes publications comptent dans le quota de ton espace (20 Go par défaut). Le son d'un épisode reste sur les serveurs tant que l'épisode existe, puisque le flux doit le servir.

## Chapote CM ou un hébergeur de podcast dédié ?

D'autres solutions hébergent un podcast gratuitement. Spotify for Creators, par exemple, crée un flux RSS au premier épisode, qu'il faut ensuite activer pour s'inscrire sur Apple Podcasts et ailleurs ([aide de Spotify](https://support.spotify.com/us/creators/article/your-rss-feed/)).

Chapote CM a du sens si tu programmes déjà tes vidéos ailleurs à la main : un même planning pour tes Shorts, tes Reels, tes posts et tes épisodes, et une vidéo d'interview qui devient aussi un épisode audio. Si tu veux un podcast vidéo, de la monétisation ou les statistiques détaillées d'un hébergeur spécialisé, un outil dédié te servira mieux. La liste à jour de ce que fait Chapote CM, réseau par réseau, est sur la page [fonctionnalités](/fonctionnalites).

Pour essayer avec ta prochaine émission : [crée ton compte](/inscription).

## Questions fréquentes

### Est-ce que l'hébergement de podcast de Chapote CM est gratuit ?

Oui, Chapote CM est gratuit pendant la bêta, flux RSS compris. Les fichiers de tes publications comptent dans le quota de stockage de ton espace, de 20 Go par défaut.

### Faut-il refaire l'inscription sur Spotify à chaque épisode ?

Non. Tu inscris l'adresse du flux une seule fois sur chaque plateforme ; elles relisent ensuite le flux toutes seules et ajoutent chaque nouvel épisode à sa date.

### Puis-je programmer un épisode à partir d'une vidéo ?

Oui. Choisis une vidéo MP4, MOV ou WebM dans Nouvelle publication et coche ton émission : Chapote CM garde le son de la vidéo pour l'épisode. La vidéo elle-même n'entre pas dans le flux.

### Pourquoi mon épisode n'apparaît pas tout de suite sur Spotify ou Apple Podcasts ?

L'épisode entre dans le flux à son heure, puis chaque plateforme relit le flux à son rythme, en général toutes les quelques heures. Le délai dépend de la plateforme, pas de Chapote CM.

### Mon adresse e-mail sera-t-elle visible ?

Oui, l'e-mail du propriétaire est public dans le flux, car les plateformes s'en servent pour vérifier que l'émission t'appartient. Utilise une adresse dédiée à l'émission plutôt que ton adresse personnelle.
