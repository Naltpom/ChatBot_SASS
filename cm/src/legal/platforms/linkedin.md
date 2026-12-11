# Politique de confidentialité – LinkedIn (Chapote CM)

Dernière mise à jour : 11 décembre 2026.

Cette page décrit ce que Chapote CM ([cm.chapote.fr](https://cm.chapote.fr)) fait des données obtenues auprès de LinkedIn quand vous y connectez un profil. Elle complète la [Politique de confidentialité de Chapote CM](/privacy), qui reste le texte de référence pour tout le service (compte, stockage, hébergement, sous-traitants).

## 1. Objet

Chapote CM vous permet de connecter votre profil LinkedIn **personnel** et d'y publier les contenus que vous programmez, à l'heure que vous choisissez : textes, une image, plusieurs images, vidéos et documents PDF.

La connexion passe par l'application LinkedIn de Chapote, avec les produits LinkedIn « Sign In with LinkedIn using OpenID Connect » et « Share on LinkedIn ». Chapote CM ne publie que ce que vous ou un membre de votre équipe avez programmé ; il ne publie rien de lui-même.

**Statistiques** : Chapote CM ne lit **aucune statistique** de vos publications LinkedIn pour l'instant. Cet accès demande une validation de LinkedIn, en attente ; aucune date n'est annoncée.

## 2. Autorisations demandées

À la connexion, LinkedIn vous montre les autorisations demandées par l'application de Chapote :

- `openid` et `profile` : vous identifier et lire le nom de votre profil, l'adresse de sa photo et l'identifiant du membre propre à l'application ;
- `email` : LinkedIn transmet l'adresse e-mail de votre profil à la connexion ; Chapote CM ne l'**enregistre jamais** ;
- `w_member_social` : publier en votre nom sur votre profil. Cette autorisation est en écriture seule : elle ne permet de lire ni vos publications, ni leurs commentaires, ni leurs chiffres.

Si vous refusez une autorisation, la fonction qui en dépend ne marche pas pour ce profil (sans `w_member_social`, rien ne peut être publié) ; reconnecter le profil permet de l'accorder.

## 3. Données traitées

- **Profil** : nom, adresse de la photo chez LinkedIn, identifiant du membre propre à l'application (d'où l'auteur des publications, `urn:li:person:…`), autorisations accordées.
- **Jetons** délivrés par LinkedIn (jeton d'accès valable 60 jours ; jeton de renouvellement seulement si LinkedIn en délivre un à l'application), avec leur date d'expiration, **stockés chiffrés** ; ils ne sont jamais affichés, jamais envoyés à votre navigateur ni à l'application mobile, jamais écrits dans les journaux.
- **Contenus que vous publiez** : texte, images (avec leur texte alternatif), vidéo, document PDF et son titre, hashtags, heure prévue, membre de l'équipe à l'origine de la publication, identifiant de la publication renvoyé par LinkedIn. Chapote CM envoie lui-même les fichiers à LinkedIn au moment de publier.

À chaque relevé régulier, Chapote CM relit le nom et la photo de votre profil, ce qui lui permet aussi de voir si l'accès a été retiré. Il ne lit ni vos publications, ni vos commentaires, ni vos statistiques, ni vos relations, ni vos messages.

## 4. Finalités et base légale

Ces données servent **uniquement** à fournir le service que vous demandez : connecter le profil et garder la connexion active, publier vos contenus, et afficher le planning et le statut de vos publications.

Base légale : **exécution du contrat** qui vous lie à Chapote CM (article 6.1.b du RGPD), et l'autorisation que vous donnez vous-même à LinkedIn lors de la connexion. Les données ne sont **ni vendues, ni louées**, ni utilisées pour la publicité, le profilage ou l'entraînement de modèles d'intelligence artificielle. Elles ne sont transmises qu'à **LinkedIn**, destinataire nécessaire de vos publications.

## 5. Conservation

- **Jetons** : tant que le profil est connecté ; supprimés immédiatement à la déconnexion, et dès que Chapote CM constate que l'accès a été retiré depuis LinkedIn.
- **Adresse e-mail** transmise par LinkedIn : jamais enregistrée.
- **Fichiers des publications** : selon les règles de stockage de la [Politique de confidentialité](/privacy#durees-de-conservation) (quota de l'espace et durée choisie dans Réglages → Stockage).
- **Historique des publications** : 12 mois.
- **Profil déconnecté** : gardé, masqué, et retrouvé si vous le reconnectez, jusqu'à « Supprimer les données » (page Comptes) ou la suppression de votre compte Chapote CM.
- **Copies de sauvegarde** de la base de données : 30 jours, puis effacées.

## 6. Retirer l'accès

- **Depuis Chapote CM** : page Comptes → profil LinkedIn → **« Déconnecter »**. Les jetons sont supprimés immédiatement et les publications à venir sur ce profil sont annulées.
- **Depuis LinkedIn** : Préférences → Confidentialité des données → Autres applications → **Services autorisés** → retirer l'application de Chapote. Chapote CM supprime les jetons dès qu'il constate le retrait, et le profil apparaît à reconnecter.

Les publications déjà en ligne restent sur votre profil LinkedIn : vous les gérez depuis LinkedIn.

## 7. Supprimer vos données

- **Depuis Chapote CM** : une fois le profil déconnecté, page Comptes → **« Supprimer les données… »** (confirmé par un code reçu par e-mail) efface le profil et l'historique de ses publications.
- **Tout supprimer** : Réglages → Mon compte → **« Supprimer mon compte »** ; vos données sont supprimées **sous 7 jours**.

## 8. Vos droits

Vous disposez d'un droit d'**accès**, de **rectification**, d'**effacement**, de **limitation**, de **portabilité** et d'**opposition** sur vos données. Pour les exercer : [rgpd@chapote.fr](mailto:rgpd@chapote.fr). Vous pouvez aussi adresser une réclamation à la **CNIL** ([www.cnil.fr](https://www.cnil.fr)).

## 9. Conditions et politique de LinkedIn

En connectant un profil, vous restez soumis aux règles de LinkedIn, qui traite aussi vos données de son côté :

- [Conditions d'utilisation de LinkedIn](https://www.linkedin.com/legal/user-agreement) ;
- [Politique de confidentialité de LinkedIn](https://www.linkedin.com/legal/privacy-policy) ;
- [Conditions d'utilisation des API de LinkedIn](https://www.linkedin.com/legal/l/api-terms-of-use).

## 10. Contact

Chapote CM est édité sous la marque Chapote ([mentions légales](/mentions-legales)). Pour toute question sur cette page ou sur vos données : [rgpd@chapote.fr](mailto:rgpd@chapote.fr).

Voir aussi la [Politique de confidentialité](/privacy) et les [Conditions d'utilisation](/terms) de Chapote CM.
