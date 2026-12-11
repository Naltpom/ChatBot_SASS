# Politique de confidentialité – YouTube (Chapote CM)

Dernière mise à jour : 11 décembre 2026.

Cette page décrit ce que Chapote CM ([cm.chapote.fr](https://cm.chapote.fr)) fait des données obtenues auprès de Google et de YouTube quand vous y connectez une chaîne. Elle complète la [Politique de confidentialité de Chapote CM](/privacy), qui reste le texte de référence pour tout le service (compte, stockage, hébergement, sous-traitants).

**Chapote CM utilise les services d'API de YouTube (YouTube API Services).** En connectant une chaîne, vous acceptez aussi les [Conditions d'utilisation de YouTube](https://www.youtube.com/t/terms), et vos données sont également traitées selon les [Règles de confidentialité de Google](https://policies.google.com/privacy).

## 1. Objet

Chapote CM vous permet de connecter vos propres chaînes YouTube, d'y publier les Shorts et les vidéos que vous programmez, à l'heure que vous choisissez, et de suivre leurs chiffres depuis un seul écran.

La connexion passe par la connexion Google (OAuth 2.0) et par l'API YouTube Data v3. Chapote CM ne publie que ce que vous ou un membre de votre équipe avez programmé ; il ne publie rien de lui-même.

## 2. Autorisations demandées

À la connexion, Google vous montre les autorisations demandées par Chapote CM :

- `https://www.googleapis.com/auth/youtube.upload` : envoyer les vidéos que vous avez programmées, avec leurs réglages, et poser la miniature d'une vidéo longue ;
- `https://www.googleapis.com/auth/youtube.readonly` : lire le nom, l'identifiant, le pseudo et l'image de la chaîne, l'état de traitement des vidéos envoyées par Chapote CM, et les chiffres publics de la chaîne et de ses vidéos récentes.

Une fois validée par Google, l'autorisation `https://www.googleapis.com/auth/youtube.force-ssl` est **demandée seule**, à la place des deux précédentes, qu'elle couvre (minimum nécessaire). Elle sert en plus à lire les commentaires de vos vidéos récentes, y publier vos réponses et masquer ceux que vous choisissez ; ajouter une vidéo à vos playlists et poster son premier commentaire ; envoyer ses sous-titres ; et, pour une vidéo envoyée par Chapote CM avant sa sortie, reporter vos changements ou la retirer si vous annulez la publication. Une chaîne connectée avec les deux autorisations précédentes les garde jusqu'à ce que vous la reconnectiez.

Une autorisation facultative n'est demandée que si Chapote CM l'active :

- `https://www.googleapis.com/auth/yt-analytics.readonly` : lire les statistiques détaillées d'une vidéo (rétention, durée moyenne regardée, sources de trafic) quand vous les ouvrez.

Si vous refusez une autorisation, la fonction qui en dépend ne marche pas pour cette chaîne (par exemple, sans `youtube.upload`, rien ne peut être publié) ; reconnecter la chaîne permet de l'accorder.

## 3. Données traitées

- **Chaîne** : identifiant, nom, pseudo (@), adresse de son image, autorisations accordées, droit d'envoyer des vidéos longues.
- **Jetons** délivrés par Google (jeton d'accès valable une heure, jeton de renouvellement), **stockés chiffrés** ; ils ne sont jamais affichés, jamais envoyés à votre navigateur ni à l'application mobile, jamais écrits dans les journaux.
- **Contenus que vous publiez** : vidéo, couverture, titre, description, mots-clés, catégorie, langues, visibilité, heure de sortie, réglages de YouTube (vidéo conçue pour les enfants, contenu modifié ou synthétique, notification des abonnés, licence, intégration, placement de produit…), playlists, premier commentaire, sous-titres, membre de l'équipe à l'origine de la publication, identifiant et lien de la vidéo renvoyés par YouTube.
- **Chiffres** : abonnés, vues et nombre de vidéos de la chaîne ; pour ses vidéos récentes, titre, lien, miniature, date, durée, vues, j'aime et nombre de commentaires, relevés régulièrement, y compris pour les vidéos publiées hors de Chapote CM.
- **Commentaires** (avec `youtube.force-ssl`) : pour les vidéos des 30 derniers jours, texte, nom et identifiant de chaîne de l'auteur, date, nombre de j'aime, réponses, et ce que vous en faites dans Chapote CM (réponse, masquage, étiquettes).
- **Statistiques détaillées** (avec `yt-analytics.readonly`) : lues chez YouTube quand vous les ouvrez, gardées 30 minutes en mémoire, **jamais enregistrées** en base de données.

Chapote CM ne lit ni la liste de vos abonnés, ni vos autres services Google, ni les chaînes d'autres personnes.

## 4. Finalités, base légale et utilisation limitée

Ces données servent **uniquement** à fournir le service que vous demandez : connecter la chaîne et garder la connexion active, publier vos vidéos, afficher le planning, le statut et les chiffres de vos publications, et traiter leurs commentaires.

Base légale : **exécution du contrat** qui vous lie à Chapote CM (article 6.1.b du RGPD), et l'autorisation que vous donnez vous-même à Google lors de la connexion.

L'utilisation et le transfert vers toute autre application des informations reçues des API Google par Chapote CM respectent le [Règlement sur les données utilisateur des services d'API Google](https://developers.google.com/terms/api-services-user-data-policy) (Google API Services User Data Policy), **y compris les exigences d'utilisation limitée** (Limited Use). En particulier, ces données ne sont **ni vendues, ni louées**, ni utilisées pour la publicité, le profilage ou l'entraînement de modèles d'intelligence artificielle ; elles ne sont transmises qu'à **Google / YouTube**, destinataire nécessaire de vos publications ; et personne ne les lit, sauf avec votre accord exprès, pour la sécurité (enquête sur un abus) ou pour respecter la loi.

## 5. Conservation

- **Jetons** : tant que la chaîne est connectée ; supprimés immédiatement à la déconnexion, et dès que Chapote CM constate que l'accès a été retiré depuis votre compte Google.
- **Fichiers des publications** : selon les règles de stockage de la [Politique de confidentialité](/privacy#durees-de-conservation) (quota de l'espace et durée choisie dans Réglages → Stockage).
- **Historique des publications** : 12 mois. **Commentaires relevés** : 12 mois au plus.
- **Chaîne déconnectée** : ses vidéos, commentaires et chiffres relevés sont **supprimés dans l'heure** qui suit la déconnexion (les règles de Google imposent 7 jours au plus).
- **Copies de sauvegarde** de la base de données : 30 jours, puis effacées.

## 6. Retirer l'accès

- **Depuis Chapote CM** : page Comptes → chaîne YouTube → **« Déconnecter »**. Les vidéos envoyées à l'avance et pas encore sorties sont retirées de YouTube, l'autorisation est révoquée auprès de Google, les jetons sont supprimés immédiatement et les publications à venir sur cette chaîne sont annulées.
- **Depuis votre compte Google** : page des [applications tierces ayant accès à votre compte](https://myaccount.google.com/permissions) → Chapote → **Supprimer l'accès**. Chapote CM supprime les jetons dès qu'il constate le retrait, et la chaîne apparaît à reconnecter ; déconnectez-la dans Chapote CM pour que ses données relevées soient supprimées.

Les vidéos déjà sorties restent sur votre chaîne : vous les gérez depuis YouTube Studio.

## 7. Supprimer vos données

- **Depuis Chapote CM** : la déconnexion supprime déjà les vidéos, commentaires et chiffres relevés de la chaîne ; page Comptes → **« Supprimer les données… »** (confirmé par un code reçu par e-mail) efface ensuite la chaîne et l'historique de ses publications.
- **Tout supprimer** : Réglages → Mon compte → **« Supprimer mon compte »** ; l'autorisation est révoquée auprès de Google et vos données sont supprimées **sous 7 jours**.

## 8. Vos droits

Vous disposez d'un droit d'**accès**, de **rectification**, d'**effacement**, de **limitation**, de **portabilité** et d'**opposition** sur vos données. Pour les exercer : [rgpd@chapote.fr](mailto:rgpd@chapote.fr). Vous pouvez aussi adresser une réclamation à la **CNIL** ([www.cnil.fr](https://www.cnil.fr)).

## 9. Conditions et politique de YouTube et de Google

En connectant une chaîne, vous restez soumis aux règles de YouTube et de Google, qui traitent aussi vos données de leur côté :

- [Conditions d'utilisation de YouTube](https://www.youtube.com/t/terms) ;
- [Règles de confidentialité de Google](https://policies.google.com/privacy) ;
- [Révoquer l'accès de Chapote CM à votre compte Google](https://myaccount.google.com/permissions) ;
- [Règlement sur les données utilisateur des services d'API Google](https://developers.google.com/terms/api-services-user-data-policy).

## 10. Contact

Chapote CM est édité sous la marque Chapote ([mentions légales](/mentions-legales)). Pour toute question sur cette page ou sur vos données : [rgpd@chapote.fr](mailto:rgpd@chapote.fr).

Voir aussi la [Politique de confidentialité](/privacy) et les [Conditions d'utilisation](/terms) de Chapote CM.
