# Politique de confidentialité – Chapote CM (cm.chapote.fr)

Dernière mise à jour : 11 décembre 2026.

Chapote CM ([cm.chapote.fr](https://cm.chapote.fr)) est l'outil de gestion des réseaux sociaux de Chapote : programmer et publier ses vidéos (et, sur Threads, les Pages Facebook et LinkedIn, ses images et textes) sur TikTok, YouTube, Instagram, Threads, Facebook et LinkedIn, suivre leurs statistiques et leurs commentaires, héberger le flux RSS de ses podcasts et connecter une chaîne Twitch pour que Clip Maker lise ses clips et ses streams. Les fichiers des publications sont stockés par Chapote ; les comptes qui ont déjà relié un Google Drive peuvent continuer d'y archiver leurs contenus. Il partage le compte et l'infrastructure de [chapote.fr](https://chapote.fr). Cette politique décrit les données traitées par Chapote CM, conformément au **RGPD** (Règlement (UE) 2016/679) et à la loi Informatique et Libertés.

## 1. Responsable du traitement

- **Nathan Provost**, personne physique (particulier, non immatriculé au registre national des entreprises), éditeur du service sous la marque Chapote.
- Adresse : 1 rue du Danube, 78990 Élancourt, France.
- Contact : [rgpd@chapote.fr](mailto:rgpd@chapote.fr).

## 2. Données collectées

- **Compte** : nom, adresse e-mail, mot de passe (stocké haché), espace et équipe, rôle des membres.
- **Comptes de réseaux sociaux connectés** (TikTok, YouTube, Instagram, Threads, Pages Facebook) : identifiant, nom, pseudo, image ; pour une Page Facebook, son nom, sa catégorie, le rôle de la personne sur la Page et l'identifiant (propre à l'application) de la personne qui l'a connectée ; **jetons OAuth** délivrés par chaque plateforme (jeton de Page pour Facebook).
- **Profils LinkedIn connectés** (profil personnel) : nom, adresse de la photo du profil chez LinkedIn, identifiant du membre propre à l'application (d'où l'auteur des publications, `urn:li:person:…`), autorisations accordées, **jetons OAuth** délivrés par LinkedIn (jeton d'accès valable 60 jours, et jeton de renouvellement si LinkedIn en délivre un) et leurs dates d'expiration. Chapote CM ne lit ni les publications, ni les commentaires, ni les statistiques, ni les relations, ni les messages du profil.
- **Chaînes Twitch connectées** (Clip Maker) : identifiant et pseudo de la chaîne, nom affiché, image de profil, statut d'affiliée ou de partenaire, autorisations accordées, **jetons OAuth** délivrés par Twitch ; les clips et les rediffusions de la chaîne sont lus chez Twitch et, si la copie des streams est activée, les rediffusions terminées sont copiées sur nos serveurs pour être découpées.
- **Émissions de podcast** : titre, sous-titre, description, auteur, nom et adresse e-mail du propriétaire, langue, catégories, site web, droits d'auteur, image, adresses de l'émission sur les plateformes d'écoute ; pour chaque épisode, son, titre, description, image, transcription, numéros et dates. Ces informations, sauf les adresses sur les plateformes, sont publiées dans le flux RSS public de l'émission (celles d'un épisode, une fois l'épisode publié).
- **Écoutes des podcasts** : pour chaque écoute d'un épisode, l'épisode, la date et l'heure, et l'application d'écoute reconnue (Spotify, Apple Podcasts… ou « autre »). Pour ne compter qu'une fois une même personne sur 24 heures, une **empreinte** (SHA-256) de son adresse IP et de son navigateur est calculée avec un sel aléatoire du jour ; l'adresse IP n'est jamais enregistrée en clair, l'empreinte est effacée au bout de 48 heures et chaque sel au bout de 2 jours.
- **Connexion Google Drive** (facultative, seulement pour les comptes qui en ont déjà relié un) : adresse e-mail du compte Google connecté, **jeton OAuth** d'actualisation, identifiants des dossiers et fichiers créés par Chapote CM.
- **Contenus publiés** : vidéos, images, sons, documents PDF (LinkedIn), couvertures, titres, légendes, hashtags, réglages de publication, dates prévues, liens et identifiants des publications renvoyés par les plateformes, historique.
- **Statistiques et commentaires** des publications des comptes connectés, lorsque la plateforme le permet.
- **Journal des mouvements de stockage** : pour chaque fichier déposé ou supprimé, sa taille, son type (vidéo, image, son, autre), son origine (publication, bibliothèque, brouillon…), l'heure, l'espace concerné et la personne à l'origine du mouvement (section 7).
- **Mesure d'audience** du site et de l'application mobile : section 10.
- **Données techniques** : journaux de connexion et d'erreurs (sans jeton ni mot de passe) ; à la création du compte, relevé de prévention de la fraude (section 3) et données de la vérification anti-robot (section 5).

## 3. Finalités et base légale

Ces données servent **uniquement** à fournir le service demandé par l'utilisateur : se connecter, relier ses comptes, programmer et publier ses contenus, afficher leur suivi (statut, statistiques, commentaires), stocker les fichiers de ses publications, publier le flux de ses podcasts, lire les clips et les streams de sa chaîne Twitch et, s'il a relié un Google Drive, y archiver ses contenus.

Base légale : **exécution du contrat** (article 6.1.b du RGPD) conclu avec l'utilisateur, et l'autorisation qu'il donne lui-même à chaque plateforme (TikTok, Google, Meta, LinkedIn, Twitch) lors de la connexion. Les journaux techniques, la prévention de la fraude à l'inscription (ci-dessous) et la vérification anti-robot (section 5) reposent sur l'**intérêt légitime** (sécurité du service, article 6.1.f). Le journal des mouvements de stockage repose aussi sur l'**intérêt légitime** : dimensionner le stockage, appliquer les quotas et préparer une éventuelle facturation. Le comptage des écoutes des podcasts repose sur l'**intérêt légitime** de l'auteur de l'émission à connaître son audience, les plateformes d'écoute ne donnant pas de statistiques : il garde une ligne par écoute (épisode, date et heure, application), sans adresse IP ni empreinte au-delà de 48 heures. La mesure d'audience du site et de l'application est décrite, avec sa base légale, à la section 10.

### Prévention de la fraude à l'inscription

Pour repérer les faux comptes et les inscriptions automatisées, un relevé est fait **une seule fois par compte** : à sa création par e-mail, Google ou Apple **depuis Chapote CM** (site cm.chapote.fr ou son application mobile), ou, pour un compte créé ailleurs (chapote.fr, music.chapote.fr) ou plus tôt, à son arrivée sur la liste d'attente de Chapote CM. Rien n'est relevé aux connexions suivantes.

- **Données relevées** : méthode d'inscription (e-mail, Google, Apple) et application utilisée ; **préfixe tronqué de l'adresse IP** (par exemple 203.0.113.x) et **empreintes hachées avec une clé secrète** de l'adresse et de son sous-réseau (elles permettent de reconnaître une même adresse sans la conserver en clair) ; **pays et ville** déduits de l'adresse IP au moment du relevé ; **user-agent** (chaîne d'identification du navigateur ou de l'application, dont sont déduits navigateur, système et type d'appareil) ; **langues** préférées de l'appareil et en-tête de langues envoyé par le navigateur ; **fuseau horaire** de l'appareil ; page d'origine (inscription, connexion, application) ; pour Google, la façon dont le compte a été choisi et le client Chapote (site ou application) auquel Google a délivré le jeton ; **résultat de la vérification anti-robot** ; **délai de saisie** du formulaire ; un score et ses raisons (adresse jetable, plusieurs comptes depuis le même réseau, pays différent du fuseau horaire…). L'adresse IP complète n'est jamais enregistrée, et aucune empreinte de l'appareil (polices, écran, rendu graphique…) n'est calculée.
- **Géolocalisation** : pays et ville sont lus dans une base installée sur nos serveurs (DB-IP IP to City Lite, [db-ip.com](https://db-ip.com), licence CC BY 4.0) : l'adresse IP n'est envoyée à aucun tiers pour cela.
- **Finalité** : sécuriser la création de compte et la liste d'attente, repérer les comptes créés par des robots ou en série.
- **Base légale** : **intérêt légitime** (sécurité du service et prévention de la fraude, article 6.1.f du RGPD). Le fuseau horaire et les langues sont lus dans votre navigateur ou votre appareil sans consentement préalable, car cette lecture sert uniquement à sécuriser l'inscription (article 82 de la loi Informatique et Libertés).
- **Pas de décision automatique** : le score est un simple repère. Aucun compte n'est refusé, bloqué ou supprimé sur sa base : seul l'administrateur de Chapote consulte le relevé et décide, après vérification humaine, de marquer un compte comme suspect ou de le retirer de la liste d'attente (article 22 du RGPD). Sa notification d'inscription indique la méthode, le pays et le niveau de risque, jamais l'adresse IP ni la ville. La vérification anti-robot de l'inscription par e-mail sur le site (section 5) peut, elle, refuser un formulaire rempli par un robot ou envoyé trop vite : il suffit alors de réessayer.
- **Durée** : **6 mois** après le relevé, puis suppression automatique ; supprimé plus tôt avec le compte.
- **Vos droits** : droit d'**accès** à ce relevé et droit d'**opposition** (article 21 du RGPD), à exercer à [rgpd@chapote.fr](mailto:rgpd@chapote.fr) (voir aussi la section 9).

## 4. Google Drive

La connexion Google Drive est **facultative** et réservée aux comptes qui en ont déjà relié un : un nouveau compte ne peut plus en relier, et n'en a pas besoin pour publier, car les fichiers des publications sont stockés par Chapote (sections 6 et 7). Elle utilise uniquement l'autorisation `https://www.googleapis.com/auth/drive.file`.

- **Accès limité** : Chapote CM n'accède **qu'aux fichiers et dossiers qu'il a lui-même créés ou que vous avez ouverts avec lui**. Il ne voit pas le reste de votre Drive.
- **Usage** : **archiver vos propres contenus dans votre propre Drive**. Chapote CM crée le dossier « cm.chapote.fr » à la racine de votre Drive et y range, pour chaque publication, la vidéo, la légende, la couverture et un fichier `infos.json` (titre, date, statut et liens de la publication). Ces fichiers peuvent être relus par Chapote CM pour retenter une publication qui a échoué.
- **Bibliothèque (facultative, mêmes comptes)** : si vous partagez vous-même un dossier Google Drive avec l'adresse de Chapote, Chapote accède à ce dossier, et seulement à lui, avec le droit que vous lui donnez (lecture ou modification), pour vous proposer ses vidéos à publier. Retirez ce partage dans Google Drive pour arrêter.
- **Aucune revente, aucun partage avec des tiers**, aucun usage publicitaire ou de profilage, et **aucun usage pour entraîner des modèles d'intelligence artificielle**.
- Aucune personne n'accède à ces données, sauf avec votre accord exprès, pour la sécurité (enquête sur un abus) ou pour respecter la loi.

L'utilisation et le transfert vers toute autre application des informations reçues des API Google par cm.chapote.fr respecteront le [Règlement sur les données utilisateur des services d'API Google](https://developers.google.com/terms/api-services-user-data-policy), y compris les exigences d'utilisation limitée.

## 5. Destinataires

Les données ne sont transmises qu'aux plateformes nécessaires à ce que l'utilisateur demande : **TikTok**, **Google / YouTube**, **Meta (Instagram, Threads, Facebook)** et **LinkedIn** pour les publications, **Twitch** pour lire les clips et les streams d'une chaîne connectée, et **Google Drive** pour l'archivage si vous en avez relié un. Le flux d'une émission de podcast est public : les plateformes d'écoute (Spotify, Apple Podcasts, Deezer, Amazon Music, YouTube Music, Podcast Index) et les applications de leurs auditeurs le lisent, avec ses épisodes. Pour qu'Instagram, Threads et Facebook récupèrent le fichier d'une publication, Chapote leur transmet un lien d'accès temporaire, valable 2 heures. Aucune donnée n'est vendue ni louée.

**Sous-traitant d'hébergement et de stockage** : **OVHcloud** (OVH SAS, 2 rue Kellermann, 59100 Roubaix, France) héberge les serveurs de Chapote CM en France et stocke, dans son service **Object Storage** (région de Gravelines, France), les fichiers des publications et les copies de sauvegarde de la base de données. Ces données restent dans l'Union européenne.

**Intelligence artificielle** : **Anthropic** (Anthropic Ireland, Limited, fournisseur des modèles Claude) agit en sous-traitant, par son API, pour deux fonctions :

- **Clip Maker** (sur invitation) : pour choisir les meilleurs moments d'une vidéo, monter, régler et relire ses clips, et écrire les textes et choisir la miniature d'un clip programmé automatiquement, Chapote envoie à Anthropic la transcription horodatée de la vidéo (faite sur nos serveurs), sa fiche (titre, chaîne, description, chapitres, mots-clés, nombre de vues, miniature), les consignes que vous saisissez et des images tirées de la vidéo et des clips. Cela vaut pour une vidéo importée, un lien donné, ou un clip ou un stream d'une chaîne Twitch connectée. Base légale : **exécution du contrat** (article 6.1.b).
- **Assistant Chapote CM** (la bulle d'aide du site) : vos questions, l'adresse de la page consultée et les pages vues avant d'ouvrir l'assistant passent par chapote.fr (même éditeur, serveurs OVH en France), puis sont envoyées à Anthropic pour rédiger la réponse. Base légale : **intérêt légitime** (répondre aux questions que vous posez, article 6.1.f). Si vous l'activez (Réglages → IA & MCP → Chatbot), l'assistant lit aussi vos statistiques, votre planning et, si vous cochez la case, vos titres et légendes, sous des noms de comptes remplacés par des alias, uniquement avec votre **consentement** (article 6.1.a), retirable à tout moment : détail dans la [Politique IA](/politique-ia).

Anthropic traite ces données sur des serveurs aux États-Unis ; ce transfert est encadré par les clauses contractuelles types de la Commission européenne. Anthropic n'utilise pas ces données pour entraîner ses modèles et les supprime sous 30 jours (sauf contenu signalé comme contraire à ses règles d'usage, gardé jusqu'à 2 ans).

**Notifications** : pour envoyer les notifications de l'application mobile (publication faite ou en échec, nouveaux commentaires…), Chapote transmet à **Expo** (États-Unis), le service d'envoi de l'application, le jeton de notification de votre téléphone, le titre et le texte de la notification, et l'identifiant de ce qu'elle ouvre dans l'application. Expo les relaie à Firebase Cloud Messaging de Google (Android) ou au service de notification d'Apple (iPhone), qui les affichent sur le téléphone. Les notifications du navigateur, si vous les activez sur le site, passent par le service de notification de votre navigateur (Google, Mozilla, Microsoft ou Apple, selon le navigateur) : le message lui est remis chiffré, et il le garde au plus 24 heures si le navigateur n'est pas joignable.

**Mesure d'audience** : **PostHog** mesure l'audience du site et de l'application mobile, en sous-traitant, sur ses serveurs de Francfort (Union européenne). **Microsoft Clarity** ne sert que sur le site, et seulement si vous l'acceptez ; Microsoft Ireland Operations Limited en est responsable de traitement, avec un transfert vers Microsoft Corporation (États-Unis) encadré par des clauses contractuelles types. Détail : section 10.

**Vérification anti-robot** : la page d'inscription du site cm.chapote.fr (inscription par e-mail ; avec Google ou Apple, le résultat est joint s'il est déjà prêt), la création de compte dans l'application mobile et le formulaire « Donner mon avis » sans compte sont protégés par **Cloudflare Turnstile**, service de **Cloudflare, Inc.** (États-Unis). Votre navigateur transmet à Cloudflare votre **adresse IP** et des **caractéristiques techniques de votre navigateur et de votre appareil** (en-têtes, empreinte de connexion) ; nos serveurs lui envoient le jeton de vérification avec votre adresse IP pour en obtenir le résultat. Finalité : empêcher les inscriptions et les envois automatisés ; base légale : **intérêt légitime** (sécurité du service, article 6.1.f). Aucun cookie publicitaire, aucun profilage. Cloudflare agit en sous-traitant pour cette vérification, et en responsable de traitement pour améliorer sa détection des robots ([Turnstile Privacy Addendum](https://www.cloudflare.com/turnstile-privacy-policy/)). Le transfert vers les États-Unis est encadré par l'adhésion de Cloudflare au **cadre de protection des données UE–États-Unis** (Data Privacy Framework) et, à défaut, par les clauses contractuelles types de la Commission européenne. Dans l'application mobile, la vérification se fait dans une page web de cm.chapote.fr intégrée à l'application.

## 6. Hébergement et protection des données

- **Hébergement** : **OVH SAS** (2 rue Kellermann, 59100 Roubaix), serveurs situés **en France**.
- **Stockage des fichiers** : les fichiers des publications (vidéos, images, sons, documents, couvertures) sont stockés par Chapote dans un espace privé d'**OVH Object Storage**, région de **Gravelines (France)**.
- **Sauvegardes** : une copie de la base de données est faite chaque nuit dans un autre espace privé d'OVH Object Storage (Gravelines, France), hors du serveur ; les jetons y restent chiffrés.

Ces mesures protègent toutes vos données, y compris celles obtenues via les API Google (jeton OAuth Google Drive, adresse e-mail du compte Google connecté, identifiants des dossiers et fichiers Drive créés par Chapote CM) :

- **Chiffrement en transit** : le site et l'application mobile n'échangent avec nos serveurs qu'en HTTPS (TLS) ; le navigateur est tenu de toujours utiliser HTTPS (HSTS) et le cookie de session n'est envoyé qu'en HTTPS. Nos serveurs appellent les API de Google, TikTok, Meta, LinkedIn, Twitch et Anthropic, et le stockage OVH Object Storage, uniquement en HTTPS.
- **Chiffrement au repos** : les jetons OAuth (Google Drive, TikTok, YouTube, Instagram, Threads, Facebook, LinkedIn, Twitch) sont chiffrés en base de données (chiffrement symétrique authentifié). La clé de chiffrement est conservée hors de la base et hors du code. Les jetons ne sont jamais affichés, jamais transmis au navigateur ni à l'application mobile, et jamais écrits dans les journaux.
- **Mots de passe** : stockés uniquement sous forme hachée et salée (bcrypt), jamais en clair.
- **Contrôle d'accès** : chaque demande est vérifiée par le serveur. Un utilisateur n'accède qu'à ses propres comptes et aux groupes de comptes qu'on lui a partagés, selon le rôle donné (Admin, Peut publier, Lecture seule).
- **Cloisonnement** : les fichiers envoyés sont stockés dans un espace de stockage privé, jamais publié sur Internet. Ils ne sont lus que par les utilisateurs autorisés, ou par la plateforme qui publie, grâce à un lien temporaire valable 2 heures. La base de données n'est pas exposée sur Internet : seule l'application y accède.
- **Journaux** : les jetons, les mots de passe et le contenu de vos fichiers ne sont jamais écrits dans les journaux. Les journaux d'accès de l'application et de ses serveurs web n'enregistrent aucun paramètre d'adresse (codes d'autorisation OAuth, liens signés), et les liens temporaires du stockage ne sont jamais écrits dans les journaux. Seule exception : si l'application est momentanément injoignable (par exemple pendant une mise à jour), le journal d'erreurs du serveur web peut noter l'adresse complète d'une requête. Ces journaux sont conservés 14 jours au plus, et un code d'autorisation OAuth ne sert qu'une fois et expire rapidement.
- **Minimisation** : Chapote CM ne demande que les autorisations nécessaires au service. Pour Google Drive, uniquement `https://www.googleapis.com/auth/drive.file`. Les données ne sont conservées que pendant les durées de la section 7.
- **Incident** : en cas de violation de données à caractère personnel, l'éditeur notifie la CNIL dans les 72 heures et informe les personnes concernées lorsque la loi l'exige (articles 33 et 34 du RGPD).

Les données obtenues via les API Google ne sont **jamais vendues**, ni utilisées pour la publicité ou le profilage, ni pour **entraîner des modèles d'intelligence artificielle ou d'apprentissage automatique**. Elles sont utilisées conformément au [Règlement sur les données utilisateur des services d'API Google](https://developers.google.com/terms/api-services-user-data-policy), y compris les exigences d'utilisation limitée.

## 7. Durées de conservation

- **Jetons OAuth** (réseaux sociaux et Google Drive) : tant que le compte ou le Drive est connecté ; supprimés **immédiatement** à la déconnexion depuis Chapote CM, et dès que l'accès retiré depuis la plateforme est constaté.
- **Fichiers des publications** (vidéos, images, sons, documents, couvertures) stockés par Chapote : gardés tant que la publication est un brouillon, est programmée, en cours, ou peut être relancée après un échec (30 jours après l'échec). Une fois publiés, ils restent jusqu'à ce que le **quota de stockage** de l'espace qui détient les comptes l'impose (20 Go par défaut, réglable par Chapote), ou jusqu'à la fin de la **durée de conservation** choisie dans Réglages → Stockage : 7, 30 ou 90 jours après publication, ou jamais. La personne qui détient cet espace est prévenue quand il est presque plein (90 %), puis plein.
- **Quand le quota est atteint** : pour faire la place d'un nouveau fichier, les fichiers des publications parties depuis plus de 72 heures sont supprimés, **les plus anciens d'abord**. Sur le site et l'application à jour, la liste de ces publications est montrée avant le dépôt, et rien n'est supprimé sans votre confirmation ; pour une publication faite par une automatisation, un outil connecté par jeton ou une version plus ancienne de l'application, la place est faite automatiquement. Si Chapote baisse le quota et que l'espace le dépasse alors, ces suppressions n'ont lieu qu'après un **préavis de 30 jours** à compter de la notification « plein » ; en attendant, un nouveau dépôt qui ne trouve pas de place est refusé. La couverture, la légende, les statistiques, les liens et le planning de ces publications sont gardés. Un brouillon, une publication programmée, en cours ou encore relançable n'est jamais supprimé : s'il n'y a pas d'autre place, le nouveau dépôt est refusé.
- **Espace qui a relié un Google Drive** : les fichiers sont effacés du stockage de Chapote une fois rangés dans votre Drive et toutes leurs publications terminées (48 heures de plus en cas d'échec, pour pouvoir réessayer), et 7 jours au plus en attendant leur archivage. Les fichiers archivés dans votre Drive vous appartiennent et y restent : vous les gérez vous-même.
- **Durée de conservation choisie** : les fichiers des publications parties depuis plus longtemps sont supprimés automatiquement, avec les mêmes garanties : un brouillon, une publication programmée, en cours ou encore relançable n'est jamais supprimé. La couverture, la légende, les statistiques, les liens et le planning restent.
- **Podcasts** : le son et les images d'un épisode sont gardés sur nos serveurs, en France, tant que l'épisode existe, car le flux doit les servir ; un épisode supprimé sort du flux et ses fichiers sont effacés. Les écoutes, une ligne par écoute (épisode, date et heure, application), sont gardées tant que l'émission et l'épisode existent ; l'empreinte d'une écoute est effacée au bout de 48 heures.
- **Copies des streams Twitch** (si la copie est activée) : effacées au bout de quelques jours (7 par défaut), et aussitôt à la déconnexion de la chaîne.
- **Fichiers qui n'appartiennent plus à aucune publication** (publication supprimée) : effacés du stockage dans les 24 heures.
- **Journal des mouvements de stockage** (section 2) : 24 mois en détail, puis seulement des totaux par jour, supprimés au bout de 5 ans (il ne reste alors qu'un solde d'octets par espace, sans date ni personne). À la suppression de votre compte, ses lignes perdent tout lien avec vous et avec votre espace : elles ne servent plus qu'aux totaux de l'ensemble du service.
- **Copies de sauvegarde de la base de données** : gardées 30 jours, puis effacées automatiquement. Une donnée supprimée de Chapote CM disparaît donc des copies au plus tard 30 jours après.
- **Historique des publications** : 12 mois.
- **Commentaires relevés** : 12 mois au plus.
- **Statistiques, vidéos et commentaires relevés d'un compte déconnecté** : gardés, masqués, et retrouvés si vous le reconnectez, jusqu'à « Supprimer les données » (page Comptes) ou la suppression de votre compte. Deux exceptions : pour une chaîne YouTube, ils sont supprimés dans l'heure qui suit la déconnexion (les règles de Google imposent 7 jours au plus) ; une demande de suppression des données faite chez Meta les supprime aussitôt.
- **Relevé de prévention de la fraude à l'inscription** (section 3) : 6 mois, puis supprimé automatiquement ; supprimé plus tôt avec le compte.
- **Compte** : jusqu'à sa suppression ; les données associées sont alors supprimées **sous 7 jours**, et les fichiers stockés par Chapote pour ses publications dans les 24 heures qui suivent, sauf les pièces comptables (commandes et abonnements music.chapote.fr, gardés 10 ans, article L123-22 du Code de commerce) et ce qui appartient à l'équipe d'une autre personne (publications créées dans son équipe, comptes connectés dans son espace).
- **Compte créé par e-mail depuis Chapote CM et jamais confirmé** (liste d'attente, tant que Chapote CM est en bêta privée) : si l'adresse n'est pas confirmée **dans les 7 jours** qui suivent l'inscription et que le compte n'a aucune autre activité (équipe, compte connecté, publication, Drive, achat ou abonnement, autre moyen de connexion…), le compte et sa place sur la liste d'attente sont **supprimés automatiquement**, comme par « Supprimer mon compte ». Si vous avez commencé le questionnaire de la liste d'attente, un e-mail de rappel avec le lien de confirmation vous est envoyé **au moins 2 jours avant**.

## 8. Révoquer l'accès et supprimer ses données

- **Google Drive** (si vous en avez relié un) : dans Chapote CM, Réglages → « Stockage » → **« Retirer »** : le jeton est supprimé, et l'autorisation est révoquée auprès de Google dès qu'aucun autre stockage de votre espace n'utilise ce compte Google. Vous pouvez aussi retirer l'accès depuis votre compte Google : [myaccount.google.com/permissions](https://myaccount.google.com/permissions). Les fichiers déjà archivés restent dans votre Drive.
- **Réseaux sociaux** : page Comptes → « Déconnecter », ou depuis les réglages de la plateforme.
- **Twitch** : page Comptes → rubrique Twitch → **« Déconnecter »** : le jeton est révoqué auprès de Twitch, la chaîne et ses données sont supprimées de Chapote CM, et les copies de ses streams sont effacées. Vous pouvez aussi retirer l'accès depuis Twitch (Paramètres → Connexions) : Chapote CM supprime alors les jetons dès qu'il constate le retrait, et la chaîne apparaît à reconnecter ; déconnectez-la pour supprimer le reste.
- **Podcasts** : page Comptes → émission → **« Déconnecter »** : les épisodes à venir sont annulés, mais le flux et les épisodes déjà publiés restent servis, comme une vidéo reste en ligne chez une plateforme. Une fois l'émission déconnectée, **« Supprimer les données… »** (propriétaire de l'émission, confirmé par un code reçu par e-mail) supprime l'émission, ses épisodes, leurs fichiers et ses écoutes : le flux n'est plus servi. Les plateformes d'écoute peuvent garder leur propre copie : retirez l'émission chez elles si besoin.
- **Suppression de toutes vos données** : Réglages → Mon compte → **« Supprimer mon compte »**, dans l'application ou sur le site : le compte est fermé tout de suite et vos données sont supprimées **sous 7 jours** ([détail](https://chapote.fr/suppression-compte.html)). Vous pouvez aussi écrire à [rgpd@chapote.fr](mailto:rgpd@chapote.fr) ; la suppression est alors faite **sous 7 jours**.

**Page de chaque réseau** : autorisations demandées, données traitées, conservation, retrait de l'accès et suppression, réseau par réseau : [TikTok](/legal/tiktok-confidentialite), [YouTube](/legal/youtube-confidentialite), [Instagram](/legal/instagram-confidentialite), [Threads](/legal/threads-confidentialite), [Facebook](/legal/facebook-confidentialite), [Podcasts](/legal/podcast-confidentialite), [LinkedIn](/legal/linkedin-confidentialite) et [Twitch](/legal/twitch-confidentialite).

### Instagram

La connexion à Instagram passe par l'application Meta **« Chapote Publisher »**. Pour retirer l'accès et supprimer les données liées à un compte Instagram :

- **Depuis Chapote CM** : page Comptes → compte Instagram → **« Déconnecter »**. Le jeton d'accès est supprimé immédiatement et les publications à venir sur ce compte sont annulées.
- **Depuis Instagram** : Paramètres → **Applications et sites web** → « Chapote Publisher » → **Supprimer**. Meta prévient Chapote CM, qui supprime aussitôt le jeton d'accès et déconnecte le compte.
- **Demande de suppression des données** : depuis Instagram ou Facebook, vous pouvez demander la suppression des données transmises à « Chapote Publisher ». Meta vous donne alors un **code de confirmation** et un lien pour suivre l'état de la demande. Le jeton, le nom et la photo du compte, ainsi que les vidéos, commentaires et statistiques relevés, sont supprimés immédiatement.

Sans demande de suppression, les vidéos, commentaires et statistiques du compte déconnecté sont gardés, masqués, jusqu'à « Supprimer les données » ou la suppression de votre compte (section 7). Les publications déjà en ligne sur Instagram restent sur votre compte : vous les gérez depuis Instagram.

### Threads et Pages Facebook

La connexion à Threads et aux Pages Facebook passe par la même application Meta **« Chapote Publisher »**. Chapote CM publie les contenus que vous programmez, relit leurs statistiques, les réponses et commentaires reçus, et (Pages Facebook) les messages Messenger de la Page, pour que vous puissiez y répondre depuis Chapote CM.

- **Depuis Chapote CM** : page Comptes → profil Threads ou Page Facebook → **« Déconnecter »**. Le jeton est supprimé immédiatement et les publications à venir sur ce compte sont annulées.
- **Depuis Threads** : Paramètres → Compte → **Autorisations de sites web** → « Chapote Publisher » → **Supprimer**. **Depuis Facebook** : Paramètres et confidentialité → Paramètres → **Intégrations professionnelles** → « Chapote Publisher » → **Supprimer**. Meta prévient Chapote CM, qui supprime aussitôt les jetons et déconnecte les comptes.
- **Demande de suppression des données** : depuis Threads ou Facebook, Meta vous donne un **code de confirmation** et un lien de suivi (`cm.chapote.fr/api/cm/threads/data-deletion/…` ou `…/facebook/data-deletion/…`). Les jetons, la photo et le profil, ainsi que les publications relevées, commentaires, messages et statistiques, sont supprimés immédiatement.

Les messages Messenger ne sont pas conservés par Chapote CM : ils sont relus chez Meta à l'ouverture de la conversation.

### LinkedIn

La connexion à un profil LinkedIn personnel passe par l'application LinkedIn de Chapote, avec les produits LinkedIn « Sign In with LinkedIn using OpenID Connect » et « Share on LinkedIn ». Chapote CM publie seulement les contenus que vous programmez.

- **Depuis Chapote CM** : page Comptes → profil LinkedIn → **« Déconnecter »**. Les jetons sont supprimés immédiatement de Chapote CM et les publications à venir sur ce profil sont annulées. L'autorisation reste accordée chez LinkedIn : retirez-la aussi depuis LinkedIn.
- **Depuis LinkedIn** : Préférences → Confidentialité des données → Autres applications → **Services autorisés** → retirer l'application de Chapote. Chapote CM supprime les jetons dès qu'il constate le retrait, et le profil apparaît à reconnecter.

Le profil déconnecté est gardé, masqué, jusqu'à « Supprimer les données » ou la suppression de votre compte (section 7). Les publications déjà en ligne sur LinkedIn restent sur votre profil : vous les gérez depuis LinkedIn.

## 9. Vos droits

Vous disposez d'un droit d'**accès**, de **rectification**, d'**effacement**, de **limitation**, de **portabilité** et d'**opposition** sur vos données. Pour les exercer : [rgpd@chapote.fr](mailto:rgpd@chapote.fr). Vous pouvez aussi adresser une réclamation à la **CNIL** ([www.cnil.fr](https://www.cnil.fr)).

Voir aussi les [Conditions d'utilisation](/terms).

## 10. Cookies

Le site cm.chapote.fr mesure son audience pour voir comment Chapote CM est utilisé et l'améliorer. Aucun de ces outils ne sert à la publicité : Microsoft Clarity est chargé avec la publicité refusée.

### Sans votre accord : mesure anonyme

Tant que vous n'avez pas fait de choix, et si vous refusez, le site envoie à **PostHog** une mesure anonyme : pages vues et départ de la page, clics sur les boutons et les liens, erreurs du site, vitesse d'affichage des pages, et quelques étapes du parcours (inscription, connexion d'un réseau, programmation d'une publication…). Rien n'est écrit sur votre appareil : l'identifiant anonyme reste en mémoire et change à chaque chargement de page, les visites ne sont ni reliées à votre compte ni enregistrées. Ce que vous saisissez, votre adresse e-mail, votre nom et votre pseudo ne sont jamais envoyés, et les zones sensibles (jetons, secrets) ne sont jamais captées.

Ces données passent par un relais de cm.chapote.fr (adresse `/ingest`), qui les remet à PostHog, sur ses serveurs de Francfort (Union européenne). Le relais lui transmet votre adresse IP, jamais les cookies du site.

Cette mesure anonyme ne lit ni n'écrit rien sur votre appareil : elle n'entre donc pas dans l'accord que demande l'article 82 de la loi Informatique et Libertés pour les cookies et traceurs. Elle repose sur notre **intérêt légitime** à améliorer le service (article 6.1.f du RGPD).

### Avec votre accord : cookies de mesure

Si vous cliquez sur **Accepter** :

- **PostHog** garde un identifiant sur votre appareil (cookie `ph_…_posthog`, gardé 365 jours, et stockage du navigateur) pour reconnaître vos visites suivantes. Une fois que vous êtes connecté, vos visites sont reliées à votre compte par son numéro, jamais par votre adresse e-mail. PostHog enregistre aussi vos visites, pour voir où l'on décroche : les champs de saisie et les zones sensibles sont masqués.
- **Microsoft Clarity** est chargé : cartes de clics et enregistrement des visites, zones sensibles masquées. Il dépose ses propres cookies (`_clck`, `_clsk`, `CLID`, `MUID`, `ANONCHK`, `SM`), dont Microsoft fixe la durée ([liste de Microsoft](https://learn.microsoft.com/en-us/clarity/setup-and-installation/cookie-list)). Microsoft garde les enregistrements 30 jours et les cartes de clics jusqu'à 9 mois. Pour Clarity, Microsoft Ireland Operations Limited agit en responsable de traitement ; les données sont stockées dans le cloud Azure et transférées à Microsoft Corporation (États-Unis) sous clauses contractuelles types.

Base légale : votre **consentement** (article 6.1.a du RGPD et article 82 de la loi Informatique et Libertés).

### Application mobile

L'application Chapote CM mesure son audience avec **PostHog**, sur ses serveurs de Francfort (Union européenne), toujours de façon anonyme : écrans ouverts (sans identifiant), ouverture, mise en arrière-plan et retour dans l'application, et les mêmes étapes de parcours que le site, avec le système (Android ou iOS) et la version de l'application. Rien n'est écrit sur le téléphone (un nouvel anonyme à chaque ouverture) ni relié à votre compte. Pas de capture des touches, pas d'enregistrement des écrans, pas de suivi des erreurs ni des notifications par PostHog ; jamais de texte saisi, d'adresse e-mail, de pseudo, de nom ni de jeton. L'application ne vous demande donc pas d'accord : cette mesure repose sur notre **intérêt légitime** (article 6.1.f du RGPD).

### Votre choix

À votre arrivée sur le site, une fenêtre vous demande votre choix, sauf sur les pages légales : **Refuser** ou **Accepter**, deux boutons de même taille. Elle ne se ferme que par l'un des deux, et refuser ne vous prive de rien.

Votre choix est gardé dans ce navigateur, sur cet appareil, sans date d'expiration : la fenêtre ne revient pas tant que vous ne l'effacez pas. Vous pouvez changer d'avis à tout moment avec le réglage **Cookies de mesure**, juste en dessous. Retirer votre accord efface de cet appareil les cookies de PostHog et de Clarity, puis recharge la page : seule la mesure anonyme reste.
