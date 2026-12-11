# Politique de confidentialité – TikTok (Chapote CM)

Dernière mise à jour : 11 décembre 2026.

Cette page décrit ce que Chapote CM ([cm.chapote.fr](https://cm.chapote.fr)) fait des données obtenues auprès de TikTok quand vous y connectez un compte. Elle complète la [Politique de confidentialité de Chapote CM](/privacy), qui reste le texte de référence pour tout le service (compte, stockage, hébergement, sous-traitants).

## 1. Objet

Chapote CM vous permet de connecter vos propres comptes TikTok et d'y envoyer les vidéos que vous programmez, à l'heure que vous choisissez, depuis un seul écran avec vos autres réseaux.

La connexion passe par l'application TikTok **« Chapote Publisher »**, éditée pour Chapote CM, avec TikTok Login Kit et la Content Posting API. Chapote CM n'envoie que ce que vous ou un membre de votre équipe avez programmé ; il ne publie rien de lui-même.

**Avant l'audit de TikTok.** La publication directe et publique demande un audit de TikTok ; son état est indiqué en haut de cette page. Tant qu'il n'est pas validé :

- en **brouillon**, la vidéo arrive dans la boîte de réception de votre app TikTok : vous y ajoutez la légende (Chapote CM vous la donne à copier) et vous la publiez depuis l'app ;
- en **publication directe**, TikTok n'accepte que la visibilité « Moi uniquement » : la vidéo est publiée **en privé**. Si vous l'avez demandé, une publication directe refusée par TikTok part en brouillon à la place.

Une vidéo programmée par une automatisation, sans personne pour choisir sa visibilité au moment de publier, part toujours en brouillon, comme le demandent les règles de partage de contenu de TikTok. Chapote CM ne promet aucune date pour la fin de l'audit.

## 2. Autorisations demandées

À la connexion, TikTok vous montre les autorisations demandées par « Chapote Publisher » :

- `user.info.basic` : lire l'identifiant du compte propre à l'application, son nom affiché et sa photo de profil ;
- `video.upload` : envoyer une vidéo en brouillon dans la boîte de réception de votre app TikTok ;
- `video.publish` : publier directement une vidéo, avec la visibilité et les réglages que vous choisissez (commentaires, duos, collages, contenu de marque, contenu généré par IA).

Trois autorisations de lecture ne sont demandées qu'une fois validées par TikTok ; tant qu'elles ne le sont pas, Chapote CM ne lit aucun chiffre de votre compte :

- `user.info.profile` : lire le nom d'utilisateur, la biographie, le badge de compte vérifié et le lien du profil ;
- `user.info.stats` : lire les nombres d'abonnés, d'abonnements, de j'aime et de vidéos du compte ;
- `video.list` : lire la liste de vos vidéos publiques récentes avec leurs vues, j'aime, commentaires et partages.

Si vous refusez une autorisation, la fonction qui en dépend ne marche pas pour ce compte (par exemple, sans `video.upload`, aucun brouillon ne peut être envoyé) ; reconnecter le compte permet de l'accorder.

## 3. Données traitées

- **Compte** : identifiant propre à l'application (`open_id`), nom affiché, nom d'utilisateur (renvoyé par TikTok au moment de publier), photo de profil, autorisations accordées.
- **Jetons d'accès** délivrés par TikTok (jeton d'accès valable 24 heures, jeton de renouvellement valable un an), **stockés chiffrés** ; ils ne sont jamais affichés, jamais envoyés à votre navigateur ni à l'application mobile, jamais écrits dans les journaux.
- **Informations de publication** lues chez TikTok avant chaque envoi : visibilités proposées pour le compte, durée maximale de vidéo, réglages désactivés par le créateur, et si le compte peut publier à ce moment.
- **Contenus que vous publiez** : vidéo, légende, hashtags, réglages, heure prévue, membre de l'équipe à l'origine de la publication, statut renvoyé par TikTok et identifiant de la vidéo publiée. Pour l'envoi, TikTok télécharge la vidéo depuis Chapote CM par un **lien privé**, valable seulement pendant l'envoi, ou la reçoit en morceaux ; la copie temporaire préparée pour TikTok est effacée une fois l'envoi fini.
- **Chiffres** (seulement si `user.info.stats` ou `video.list` est accordée) : abonnés, j'aime et nombre de vidéos du compte ; vues, j'aime, commentaires et partages de ses vidéos publiques récentes, relevés régulièrement.

Chapote CM ne lit ni vos commentaires ni vos messages TikTok (TikTok n'y donne pas accès aux applications comme Chapote CM), ni la liste de vos abonnés, ni les comptes d'autres personnes.

## 4. Finalités et base légale

Ces données servent **uniquement** à fournir le service que vous demandez : connecter le compte et garder la connexion active, envoyer vos vidéos selon les règles de TikTok, afficher le planning et le statut de vos publications et, si TikTok l'a validé, leurs chiffres.

Base légale : **exécution du contrat** qui vous lie à Chapote CM (article 6.1.b du RGPD), et l'autorisation que vous donnez vous-même à TikTok lors de la connexion. Les données ne sont **ni vendues, ni louées**, ni utilisées pour la publicité, le profilage ou l'entraînement de modèles d'intelligence artificielle. Elles ne sont transmises qu'à **TikTok**, destinataire nécessaire de vos publications.

## 5. Conservation

- **Jetons** : tant que le compte est connecté ; supprimés immédiatement à la déconnexion, et dès que Chapote CM constate que l'accès a été retiré depuis TikTok.
- **Fichiers des publications** : selon les règles de stockage de la [Politique de confidentialité](/privacy#durees-de-conservation) (quota de l'espace et durée choisie dans Réglages → Stockage).
- **Historique des publications** : 12 mois.
- **Compte déconnecté** : ses publications et ses chiffres relevés sont gardés, masqués, et retrouvés si vous le reconnectez, jusqu'à « Supprimer les données » (page Comptes) ou la suppression de votre compte Chapote CM.
- **Copies de sauvegarde** de la base de données : 30 jours, puis effacées.

## 6. Retirer l'accès

- **Depuis Chapote CM** : page Comptes → compte TikTok → **« Déconnecter »**. L'autorisation est révoquée auprès de TikTok, les jetons sont supprimés immédiatement et les publications à venir sur ce compte sont annulées.
- **Depuis TikTok** : dans l'app, Paramètres et confidentialité → **Sécurité** → **Apps et services autorisés** → « Chapote Publisher » → **Supprimer l'accès**. Chapote CM supprime les jetons dès qu'il constate le retrait, et le compte apparaît à reconnecter.

Les vidéos déjà publiées et les brouillons déjà arrivés dans votre app TikTok y restent : vous les gérez depuis TikTok.

## 7. Supprimer vos données

- **Depuis Chapote CM** : une fois le compte déconnecté, page Comptes → **« Supprimer les données… »** (confirmé par un code reçu par e-mail) efface le compte, ses publications et ses chiffres.
- **Tout supprimer** : Réglages → Mon compte → **« Supprimer mon compte »** ; l'autorisation est révoquée auprès de TikTok et vos données sont supprimées **sous 7 jours**.

## 8. Vos droits

Vous disposez d'un droit d'**accès**, de **rectification**, d'**effacement**, de **limitation**, de **portabilité** et d'**opposition** sur vos données. Pour les exercer : [rgpd@chapote.fr](mailto:rgpd@chapote.fr). Vous pouvez aussi adresser une réclamation à la **CNIL** ([www.cnil.fr](https://www.cnil.fr)).

## 9. Conditions et politique de TikTok

En connectant un compte, vous restez soumis aux règles de TikTok, qui traite aussi vos données de son côté :

- [Conditions d'utilisation de TikTok](https://www.tiktok.com/legal/terms-of-service) ;
- [Politique de confidentialité de TikTok](https://www.tiktok.com/legal/privacy-policy) ;
- [Règles de la communauté de TikTok](https://www.tiktok.com/community-guidelines).

## 10. Contact

Chapote CM est édité sous la marque Chapote ([mentions légales](/mentions-legales)). Pour toute question sur cette page ou sur vos données : [rgpd@chapote.fr](mailto:rgpd@chapote.fr).

Voir aussi la [Politique de confidentialité](/privacy) et les [Conditions d'utilisation](/terms) de Chapote CM.
