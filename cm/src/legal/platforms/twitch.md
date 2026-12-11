# Politique de confidentialité – Twitch (Chapote CM)

Dernière mise à jour : 11 décembre 2026.

Cette page décrit ce que Chapote CM ([cm.chapote.fr](https://cm.chapote.fr)) fait des données obtenues auprès de Twitch quand vous y connectez une chaîne. Elle complète la [Politique de confidentialité de Chapote CM](/privacy), qui reste le texte de référence pour tout le service (compte, stockage, hébergement, sous-traitants).

## 1. Objet

La chaîne Twitch sert à **Clip Maker**, l'app de Chapote CM qui découpe des vidéos en clips courts, ouverte sur invitation. Une fois votre chaîne connectée, Clip Maker liste ses clips et ses rediffusions, et vous pouvez en faire des projets : les meilleurs moments sont repérés, recadrés en vertical et sous-titrés. Les clips obtenus peuvent ensuite être programmés sur vos réseaux depuis Chapote CM, comme toute autre vidéo.

La connexion passe par l'application Twitch de Chapote. **Rien n'est publié sur Twitch** : Chapote CM ne fait que lire votre chaîne.

## 2. Autorisations demandées

À la connexion, Twitch vous montre l'autorisation demandée par l'application de Chapote :

- `channel:manage:clips` : télécharger les clips de votre chaîne pour en faire des projets Clip Maker.

Avec le même jeton, Chapote CM lit aussi les informations publiques de la chaîne (profil, liste des clips, rediffusions, direct en cours). Si vous refusez l'autorisation, la chaîne ne peut pas être connectée.

## 3. Données traitées

- **Chaîne** : identifiant, pseudo, nom affiché, image de profil, statut d'affiliée ou de partenaire, autorisations accordées, heure de la dernière vérification du jeton.
- **Jetons** délivrés par Twitch (jeton d'accès valable quelques heures, jeton de renouvellement), **stockés chiffrés** ; ils ne sont jamais affichés, jamais envoyés à votre navigateur ni à l'application mobile, jamais écrits dans les journaux. Comme Twitch l'exige, chaque jeton est vérifié auprès de Twitch au moins une fois par heure.
- **Listes de clips et de rediffusions** (titre, date, durée, miniature, vues, auteur du clip) : lues chez Twitch quand vous les ouvrez, gardées 2 minutes en mémoire, **jamais enregistrées** en base de données. Les liens de téléchargement des clips donnés par Twitch sont temporaires et ne sont jamais gardés.
- **Projets Clip Maker** : le clip ou le passage de rediffusion choisi, sa transcription (faite sur nos serveurs), les clips produits et leurs réglages.
- **Copies des streams** (seulement si vous activez la copie pour la chaîne) : chaque rediffusion terminée est copiée sur nos serveurs, en 1080p au plus, pour être découpée plus vite.

Pour choisir les meilleurs moments, proposer les textes de publication et la miniature d'un clip, Clip Maker peut envoyer la transcription du passage, les informations de la vidéo et quelques images extraites des clips à **Claude**, le modèle d'intelligence artificielle d'**Anthropic**, quand l'équipe Chapote a activé ce réglage ; sinon, ce choix est fait sur nos serveurs.

Chapote CM ne lit ni vos abonnés, ni votre tchat, ni vos revenus, ni les chaînes d'autres personnes.

## 4. Finalités et base légale

Ces données servent **uniquement** à fournir le service que vous demandez : connecter la chaîne et garder la connexion active, lister ses clips et ses rediffusions, et en faire des clips courts.

Base légale : **exécution du contrat** qui vous lie à Chapote CM (article 6.1.b du RGPD), et l'autorisation que vous donnez vous-même à Twitch lors de la connexion. Les données ne sont **ni vendues, ni louées**, ni utilisées pour la publicité ou le profilage. Elles ne sont transmises qu'à **Twitch**, pour lire votre chaîne, et, si le réglage est activé, à **Anthropic** pour l'analyse décrite ci-dessus.

## 5. Conservation

- **Jetons** : tant que la chaîne est connectée ; supprimés à la déconnexion, et dès que Chapote CM constate que l'accès a été retiré depuis Twitch.
- **Copies des streams** : effacées au bout de quelques jours (7 par défaut), plus tôt si la place réservée est pleine (la plus ancienne d'abord), et aussitôt à la déconnexion de la chaîne.
- **Projets Clip Maker** : les plus récents de chaque personne sont gardés (40 par défaut, 20 pour ceux lancés par une automatisation), les plus anciens effacés automatiquement ; vous pouvez en supprimer à tout moment.
- **Copies de sauvegarde** de la base de données : 30 jours, puis effacées.

## 6. Retirer l'accès

- **Depuis Chapote CM** : page Comptes → rubrique Twitch → **« Déconnecter »**. Le jeton est révoqué auprès de Twitch, la chaîne et ses données sont supprimées de Chapote CM, et les copies de ses streams sont effacées.
- **Depuis Twitch** : [Paramètres → Connexions](https://www.twitch.tv/settings/connections) → application de Chapote → **Déconnecter**. Chapote CM supprime les jetons dès qu'il constate le retrait, et la chaîne apparaît à reconnecter ; déconnectez-la dans Chapote CM pour supprimer le reste.

Vos clips et rediffusions restent sur Twitch : Chapote CM n'y touche pas.

## 7. Supprimer vos données

- **Depuis Chapote CM** : la déconnexion supprime la chaîne, ses jetons et les copies de ses streams ; les projets Clip Maker se suppriment depuis Clip Maker.
- **Tout supprimer** : Réglages → Mon compte → **« Supprimer mon compte »** ; l'autorisation est révoquée auprès de Twitch et vos données sont supprimées **sous 7 jours**.

## 8. Vos droits

Vous disposez d'un droit d'**accès**, de **rectification**, d'**effacement**, de **limitation**, de **portabilité** et d'**opposition** sur vos données. Pour les exercer : [rgpd@chapote.fr](mailto:rgpd@chapote.fr). Vous pouvez aussi adresser une réclamation à la **CNIL** ([www.cnil.fr](https://www.cnil.fr)).

## 9. Conditions et politique de Twitch

En connectant une chaîne, vous restez soumis aux règles de Twitch, qui traite aussi vos données de son côté :

- [Conditions d'utilisation de Twitch](https://www.twitch.tv/p/legal/terms-of-service/) ;
- [Avis de confidentialité de Twitch](https://www.twitch.tv/p/legal/privacy-notice/) ;
- [Contrat développeur de Twitch](https://www.twitch.tv/p/legal/developer-agreement/).

## 10. Contact

Chapote CM est édité sous la marque Chapote ([mentions légales](/mentions-legales)). Pour toute question sur cette page ou sur vos données : [rgpd@chapote.fr](mailto:rgpd@chapote.fr).

Voir aussi la [Politique de confidentialité](/privacy) et les [Conditions d'utilisation](/terms) de Chapote CM.
