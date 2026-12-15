# Suppression du compte — contrat

« Supprimer mon compte », dans Réglages → Mon compte du site cm.chapote.fr et de l'app « Chapote CM ». Le compte,
le même sur chapote.fr, cm, music et emails, est fermé partout tout de suite, puis ses données sont supprimées sous 7
jours par le ménage horaire de l'API. Aucun e-mail n'est envoyé dans le cas normal ; l'adresse
rgpd@chapote.fr ne sert qu'en repli.

Code : `DELETE /me` de `api/src/routers/auth.py`, `api/src/services/account_deletion.py` (refus, revérification,
fermeture, Apple), `api/src/services/account_purge.py` (purge), `shared/cm-core/apps/espace/settings/account-deletion.ts` (délais, adresse,
textes et suites d'un échec, communs au site et à l'app), `deleteAccount` de `cm/src/apps/espace/api.ts` et
`mobile/src/lib/api.ts`. Les délais de 7 jours et de 15 minutes sont écrits côté serveur et dans
`shared/cm-core/apps/espace/settings/account-deletion.ts` (`DELETION_DAYS`, `REAUTH_MINUTES`) ; un test de l'API vérifie qu'ils sont égaux.

## 1. Route

`DELETE /api/auth/me`, avec la session de la personne (cookie du site, session de l'app). cm.chapote.fr la laisse
passer (location `me` de `cm/nginx.conf`) ; l'app l'envoie à cm.chapote.fr (`mobile/src/lib/route-logic.ts`).

Corps : `{"password": "…"}` pour un compte à mot de passe ; aucun corps pour un compte Google ou Apple. Mot de passe de
200 caractères au plus (au-delà : 422).

Réponse : `200 {"deleted": true, "purge_within_days": 7}`, cookie de session effacé.

## 2. Refus et ordre des contrôles

Les contrôles se font dans cet ordre ; le premier refus arrête tout et ne change rien au compte. Un refus de la
suppression arrive en `detail = {"code": …, "message": …}` ; le second facteur arrive en `detail` chaîne. Les messages
sont en anglais avec l'en-tête `X-Chapote-Lang: en`.

| ordre | statut | code | cas |
|---|---|---|---|
| 0 | 401 | — | pas de session valide |
| 1 | 429 | — | limite des tentatives d'authentification par adresse IP (`_check_auth_rate`), partagée avec la connexion |
| 2 | 403 | `twofa_session_required` (`detail` chaîne) | session ouverte par un appareil de confiance sans second facteur, pour un compte qui a un facteur : le site ouvre la re-vérification (`POST /api/auth/2fa/step-up`) puis recommence |
| 3 | 403 | `reauth_failed` | compte à mot de passe : mot de passe absent ou faux |
| 3 | 403 | `reauth_required` | compte Google ou Apple : dernière vraie connexion trop ancienne (section 3) |
| 4 | 403 | `account_admin` | superadmin, propriétaire de la plateforme ou admin d'une app Chapote : suppression à la main, par rgpd@chapote.fr |
| 5 | 409 | `subscription_active` | abonnement chapote.fr (`billing_subscriptions`) ou music (`music_subscriptions`) actif, en essai, en retard de paiement, impayé ou en pause chez Stripe (`active`, `trialing`, `past_due`, `unpaid`, `paused`), ou premier paiement en cours (`incomplete`) depuis moins de 24 h ; une ligne dont la résiliation est programmée (`cancel_at_period_end`) ne bloque pas. Message « résiliez-le d'abord », sauf un premier paiement en cours seul (« réessayez au bout de 24 h, ou résiliez l'abonnement une fois le paiement abouti ») et un abonnement music `past_due`, `unpaid` ou `paused`, que music ne laisse pas résilier soi-même : « écrivez à rgpd@chapote.fr pour le résilier » (même code) |
| 6 | 409 | `organization_has_members` | propriétaire d'une équipe chapote.fr qui a un autre membre |

La revérification passe avant les refus 4 à 6 : qui n'a que le cookie n'apprend rien du compte (admin, abonnement,
équipe). Les refus 403 ne déconnectent pas : un 401 voudrait dire « session perdue ».

Lire le code côté client : `deletionErrorCode(e)` et `deletionErrorOutcome(e)` de `shared/cm-core/apps/espace/settings/account-deletion.ts`
prennent l'`ApiError` du site ou de l'app (`data.code`, sinon `message`).

## 3. Revérification

- Compte à mot de passe (`auth_source` autre que `google` ou `apple`) : le mot de passe du compte.
- Compte Google ou Apple, sans mot de passe utilisable : la dernière vraie connexion doit dater de moins de 15 minutes.
  - Navigateur : heure d'ouverture de la session de la requête.
  - Téléphone : un téléphone se crée depuis n'importe quelle session, même ancienne ; son heure ne prouve rien. On
    prend l'heure de la dernière session ouverte par une connexion avant la création du téléphone (l'app se connecte
    juste avant de créer son téléphone).
  - Une session ouverte sans connexion (lien de l'app vers le navigateur, compte provisoire) ne compte pas.
  - Trop ancienne : `reauth_required`, « déconnectez-vous puis reconnectez-vous, et recommencez dans les 15 minutes ».

## 4. Fermé tout de suite

En une transaction, avant la réponse :

- compte inactif (`is_active = false`) et `deletion_requested_at` posé : connexion par mot de passe, Google, Apple, clé
  d'accès, empreinte, rafraîchissement du téléphone et défi de second facteur refusés ; inscription avec la même
  adresse refusée jusqu'à la purge ;
- toutes les sessions des navigateurs, tous les téléphones et tous les appareils de confiance fermés ;
- comptes réseau du tiroir de la personne et des équipes dont elle est propriétaire : déconnectés (`revoked_at`), plus
  aucune publication, relevé, synchronisation des commentaires ni réponse automatique ; publications à venir annulées.
  Leurs jetons restent chiffrés en base jusqu'à la purge, qui en a besoin pour révoquer l'accès chez TikTok et
  YouTube ; Instagram, Facebook et Threads n'ont pas de révocation par l'API (`revoke_remote` par défaut) : leurs
  jetons sont effacés et l'accès de « Chapote Publisher » se retire dans l'app de Meta ;
- son tiroir n'est plus ouvert aux personnes à qui elle l'avait partagé.

Après le commit, sans tenir de verrou pendant l'appel : révocation du jeton « Se connecter avec Apple » chez Apple.
Acceptée : le jeton est effacé. En échec (Apple injoignable, variables Apple absentes) : la suppression réussit quand
même, le jeton est gardé et la purge retente la révocation.

## 5. Purge

Au ménage horaire (`cm_jobs.housekeeping`, `account_purge.purge_due`) qui suit la demande, donc en général dans
l'heure. Échéance : 7 jours après la demande.

- Les comptes à purger sont parcourus par ordre d'identifiant, dans un budget de temps par passage (le ménage passe
  dans la boucle des tâches planifiées). Un passage qui manque de temps s'arrête ; le suivant reprend au compte
  d'après, puis revient au début de la liste : un compte repoussé ou en échec en tête n'empêche jamais d'atteindre
  les autres.
- La purge d'un compte avance par étapes validées une à une (révocations, chaque compte réseau, puis le reste et la
  ligne `users` ensemble). Un échec annule l'étape en cours, les autres comptes continuent ; le passage suivant reprend
  ce qui reste.
- Un verrou par compte, entre processus : un compte qu'un autre processus purge déjà est laissé à celui-ci.

1. Révocations chez les plateformes, jetons déchiffrés en mémoire seulement : Apple, TikTok et YouTube (chaque compte
   réseau), Google Drive, y compris les liens Drive que la personne a connectés dans le tiroir d'une autre personne ;
   ces liens-là sont marqués déconnectés, ce tiroir doit reconnecter son Drive. Une révocation TikTok, YouTube ou
   Drive en échec est journalisée et n'arrête pas la purge.
2. Effacement : tout ce que cm garde sur ses comptes réseau et ceux de ses équipes, ses lignes dans les tables de
   l'API, les fichiers des publications (les objets du magasin des médias, une fois leur publication supprimée, sont
   effacés par le ménage du registre au plus tard 24 h après : docs/STOCKAGE_MEDIAS.md), la photo de profil, les images de ses bots (sauf celles qu'un autre compte
   montre encore), les photos de ses groupes, les invitations, partages de groupe et transferts de compte en attente
   envoyés à son adresse, ses équipes dont elle est seule membre, ses abonnements chapote.fr
   (`billing_subscriptions`), puis la ligne `users`. L'adresse e-mail est libre ensuite : une inscription, Google ou
   Apple avec la même adresse créent un compte neuf.

Apple, exigé par l'App Store : tant que le jeton n'est pas révoqué, la purge est repoussée d'heure en heure jusqu'à 6
jours après la demande ; ensuite elle se fait quand même (jeton effacé avec le compte) et un e-mail part à
rgpd@chapote.fr (id du compte, date de la demande, motif, jamais de jeton) pour finir la révocation à la main.

Purge en échec 5 jours ou plus après la demande : un e-mail à rgpd@chapote.fr, au plus un par compte et par 24 h
(`users.deletion_alerted_at`). Une équipe dont la personne est propriétaire et qu'un autre membre a rejointe après la
fermeture bloque la purge : c'est un échec comme un autre.

### Comptes jamais confirmés de la liste d'attente de cm

Sans demande de la personne : au même ménage horaire, juste avant la purge des comptes fermés,
`api/src/services/cm_waitlist_purge.py` supprime les comptes inscrits sur cm par e-mail qui n'ont jamais confirmé leur
adresse et dont l'échéance de confirmation est passée (`cm_waitlist.confirm_deadline`, sinon 7 jours après la plus
récente des deux créations, du compte et de sa ligne `cm_waitlist`). Aucun e-mail de la purge, ni à la personne ni à
rgpd@chapote.fr, dans le cas normal ; le journal donne le nombre de comptes, jamais d'adresse. 50 comptes au plus et
30 secondes au plus par passage, les suivants au passage d'après. Les deux purges partagent le budget de temps du
ménage (60 secondes au plus pour les deux) : celle-ci passe d'abord, la purge des comptes fermés a le reste.

Seulement si tout est vrai :

- cm en bêta privée (`CM_APP_AVAILABLE` faux et `CM_APP_OPEN_AT` pas atteint) et pas en maintenance ;
- inscrit depuis cm (`signup_app`), par e-mail et mot de passe (`auth_source` « local »), adresse jamais confirmée
  (`email_verified` faux), compte actif (`is_active`), ni fermé ni accès donné (`cm_access` vide), ni accès bêta
  donné un jour par un admin, même retiré depuis (`cm_waitlist.invited_at` vide) : un tel compte n'est ni prévenu ni
  supprimé ;
- une seule adhésion (`user_apps`) : cm, en liste d'attente, rôle « member » ; ni équipe de cm (admins,
  `CM_ACCESS_EMAILS`, compte de la routine), ni admin d'une app, ni superadmin, ni propriétaire de la plateforme ;
  `cm_launch.access_for` rend la liste d'attente (une personne invitée par un partage de groupe est gardée) ;
- une ligne `cm_waitlist` : un compte sans ligne n'est jamais supprimé ;
- prévenu : un compte qui a commencé le questionnaire (`cm_waitlist.step` ≥ 1) n'est supprimé que deux jours au moins
  après le rappel « ton compte et ta place seront supprimés » (`confirm_reminded_at`, voir docs/CM.md) ; sans rappel,
  jamais. Un compte qui n'a répondu à aucune question (`step` 0, le profil des robots) est supprimé à l'échéance sans
  rappel : il a reçu l'e-mail de confirmation à l'inscription ;
- aucune donnée qui montre un usage réel ou une attente : équipe possédée ou rejointe, invitation dans une équipe (à
  son adresse), bot, commande ou abonnement music (lié au compte ou à son adresse), abonnement chapote.fr, client
  Stripe (`stripe_customer_id`), compte réseau cm possédé ou connecté, transfert de compte réseau en attente vers son
  adresse, partage de groupe pas refusé (à son compte ou à son adresse), publication cm, groupe, Google Drive relié,
  compte provisoire d'un parcours d'inscription, clé d'accès (passkey), empreinte de l'app, double authentification,
  identité Apple ou Google reliée, avis envoyé depuis l'app, exception de fonctionnalité posée par un admin, extension
  WordPress reliée (jeton ou domaine), client MCP relié.

Chaque compte retenu est fermé comme par la route (`close_account`, §4), sans e-mail, relu (accès donné ou adresse
confirmée pendant la fermeture : le compte est rouvert, sessions fermées), puis purgé aussitôt comme ci-dessus
(`account_purge.purge_user` : même verrou, mêmes cascades). Une purge en échec laisse le compte fermé : la purge des
comptes fermés, qui suit dans le même ménage, le reprend, puis chaque heure, avec la même alerte de repli à
rgpd@chapote.fr au bout de 5 jours ; l'alerte dit que le compte a été fermé à la demande de la personne ou comme compte
jamais confirmé de la liste d'attente.

### « Retirer » depuis l'administration de la bêta

Un superadmin peut retirer un compte de la liste d'attente depuis `/admin/beta` (`POST /api/cm/launch/admin/{user_id}/remove`,
après confirmation ; `cm_waitlist_purge.remove`). Mêmes conditions que ci-dessus, sauf celles qui visent un compte
jamais confirmé : quel que soit le site d'inscription et la méthode (e-mail, Google ou Apple), adresse confirmée ou non,
sans échéance ni rappel, et une identité Apple reliée ne l'empêche pas. Il faut toujours : compte actif, une seule
adhésion (cm, en liste d'attente), une ligne `cm_waitlist`, ni accès donné un jour, ni équipe de cm, ni aucune des
données d'usage réel listées plus haut ; sinon 409 `not_removable` et rien ne change. Le compte est fermé comme par la
route (`close_account`, §4), sans aucun e-mail, puis purgé au ménage horaire suivant (`account_purge.purge_due`, §5).
Pas de bannissement : la personne peut se réinscrire avec la même adresse une fois le compte purgé.

### Relevé anti-fraude de l'inscription

La ligne `signup_signals` d'un compte (relevé fait à sa création ou à son arrivée sur la liste d'attente de cm, voir
docs/CM.md « Relevé anti-fraude » ; jamais l'adresse IP en clair) part avec le compte (ON DELETE CASCADE, à la purge).
Elle est aussi supprimée au ménage horaire 6 mois après sa création (`SIGNUP_SIGNALS_RETENTION_DAYS`, 180 jours), le
compte restant : aucune version réduite n'est gardée.

## 6. Gardé, et pourquoi

| quoi | pourquoi |
|---|---|
| commandes music (`music_orders`), détachées du compte | pièces comptables, 10 ans (article L123-22 du Code de commerce) |
| abonnements music (`music_subscriptions`) : lien vers le compte vidé, adresse e-mail et identifiants Stripe gardés | pièces comptables, 10 ans (article L123-22 du Code de commerce) |
| publications qu'elle a créées dans l'équipe d'une autre personne, sans auteur (`user_id` vide) | elles appartiennent à cette équipe |
| comptes réseau qu'elle a connectés dans le tiroir d'une autre personne | ils appartiennent à ce tiroir |
| journaux d'audit (assistant, accès MCP…), lien vers le compte vidé (`SET NULL`) | traces d'usage et de sécurité du service, qui ne désignent plus personne |
| fichiers rangés dans son propre Google Drive, si elle en avait relié un | ils sont à elle ; seul l'accès de Chapote est révoqué |
| journal des mouvements de stockage (`cm_media_events`, puis `cm_media_daily`), anonymisé dans la transaction de la purge (`cm_media_store.forget_person`) : personne effacée de toutes les lignes, son tiroir et ceux de ses équipes deviennent un tiroir anonyme ; registre `cm_media_objects` anonymisé de même (objets effacés par le ménage, clé remplacée ensuite), états du tiroir supprimés | totaux de l'ensemble du service (docs/STOCKAGE_MEDIAS.md) ; 24 mois en détail, puis des totaux par jour, supprimés au bout de 5 ans (`cm_media_quota.compact_journal`) |
| copies de la base (docs/SAUVEGARDES.md) | effacées par la règle de cycle de vie du bucket au bout de 30 jours |

Les abonnements chapote.fr (`billing_subscriptions`) sont effacés avec le compte ; leurs factures restent chez Stripe,
pièces comptables gardées 10 ans (article L123-22 du Code de commerce).
Un abonnement à résiliation programmée (`cancel_at_period_end`) ne bloque pas la suppression : il vit chez Stripe
jusqu'à la fin de sa période, sans remboursement de ce qui reste. Une fois le compte purgé, ses événements
`customer.subscription.*` sont ignorés (`_payer_account_deleted` de `api/src/services/stripe_webhook_service.py` :
aucune ligne recréée, réponse 200) ; un abonnement music détaché du compte suit encore Stripe, sans compte lié.
Hors de cette route : suppression dans PostHog et Clarity.

## 7. Repli par e-mail (site et app)

`deletionFallsBackToEmail` : réseau injoignable (statut 0), route inconnue du serveur (404, 405) ou panne (5xx). Le
site et l'app affichent alors « Écrivez à rgpd@chapote.fr depuis … » (l'adresse du compte), avec un lien (site,
« Écrire l’e-mail ») ou un bouton (app, « Envoyer la demande par e-mail ») vers un e-mail prérempli (`deletionRequest`) ;
rien ne s'ouvre tout seul. Un refus (403, 409) ou trop de tentatives (429) affichent le message du serveur, sans
e-mail : un e-mail ne les contournerait pas. Un 401 veut dire « session perdue » : le site le dit dans la fenêtre
(« reconnectez-vous puis recommencez »), sans renvoi automatique à la connexion ; l'app oublie sa session et revient à
la connexion. Pas d'e-mail non plus.

## 8. Limites connues

- Une session volée d'un compte Google ou Apple peut enrôler un second facteur, puis passer la re-vérification depuis
  un client neuf et obtenir ainsi une session récente. Suivi à part.
- Une vieille session peut créer un téléphone dans les 15 minutes qui suivent une vraie connexion faite ailleurs : ce
  téléphone passe alors la revérification.
- Le délai de 7 jours suppose que le ménage horaire tourne.
- Aucune purge n'efface encore `music_orders` et `music_subscriptions` au bout des 10 ans.
