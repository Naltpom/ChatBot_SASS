# Boutique de partitions — music.chapote.fr

Vente des partitions des vidéos Instagram @ghosthands.music (une vidéo = un morceau sur un instrument).

## Parcours

1. La chaîne de production (dépôt claude-cloud, `scripts/music_sync.py`) envoie chaque partition :
   `POST /api/music/ingest` (Bearer `MUSIC_INGEST_TOKEN`), multipart `meta` (JSON) + `pdf` + `cover`.
   Domaine public (`rights == "domaine public"`) = **en vente d'office** ; sinon **privée** (non diffusée).
   Une mise à jour garde la décision de diffusion prise dans l'admin.
   `meta.origin` : `video` (défaut, partition d'une vidéo des routines) ou `import` (morceau libre importé en masse
   sans vidéo, `scripts/morceaux_libres.py` de claude-cloud, `source_ref` `import/<source>/<id>`) ; `source_url`
   (https, page de l'édition et de sa licence) ; `style` (clé de `STYLES`, posée dans `gh_sheet_traits`).
   Le catalogue de l'app renvoie `origin`.
2. Le serveur rend les aperçus (`pdftoppm` + Pillow) : page 1 nette (bas flouté si la partition n'a qu'une page),
   pages suivantes réduites et floutées. Le PDF complet n'est servi qu'après paiement.
3. L'acheteur (mobile d'abord : il arrive du lien Instagram) choisit un ou plusieurs instruments, voit le prix
   **calculé par le back** (`POST /api/music/quote`), coche le consentement (exécution immédiate, perte du droit
   de rétractation, art. L221-28 13° C. conso.), paie sur Stripe Checkout (`mode=payment`, `price_data`).
4. Webhook **dédié** `POST /api/music/stripe/webhook` (secret `STRIPE_MUSIC_WEBHOOK_SECRET`, événements
   `checkout.session.*`) → commande payée → e-mail avec les liens. La page `/thanks` relit aussi la session
   Stripe si le webhook tarde.
5. Liens de téléchargement : clé HMAC de la commande (rien à stocker), valables `MUSIC_DOWNLOAD_DAYS` (365 j).

## Prix

- `music_settings` (ligne unique) : prix d'une partition (199) et du lot d'un morceau (299, NULL = pas de lot).
- Prix propre par partition (`music_sheets.price_cents`).
- Codes promo (`music_promo_codes`) : pourcentage ou montant, plafond d'utilisations, date de fin. Total 0 =
  commande gratuite livrée sans Stripe. Minimum Stripe : 0,50 €.

## Admin

`/admin/music` (superadmin) : vue d'ensemble, toutes les partitions avec diffusion on/off et prix propre,
prix généraux, codes promo, commandes (renvoi de l'e-mail).

## Déploiement

- Service `music` (`music/`, nginx) sur `127.0.0.1:${MUSIC_PORT:-3002}` ; son nginx relaie `/api/music/` vers
  `api` (même origine, pas de CORS). Le reverse proxy de l'hôte envoie `music.chapote.fr` vers ce port.
- Volume `music_files` (`/app/music_files`, privé). L'image API embarque `poppler-utils`.
- Variables : `MUSIC_URL`, `MUSIC_INGEST_TOKEN`, `STRIPE_MUSIC_WEBHOOK_SECRET` (+ `STRIPE_SECRET_KEY`, SMTP).
- Dev : `cd music && npm run dev` (port 3002, proxy `/api/music` vers `localhost:8001`).

## V2 (20/11/2026)

- **Langues** : EN, FR, ES, RU (langue du navigateur par défaut, menu avec drapeaux) ; textes légaux traduits
  (le français fait foi). Thème clair/sombre selon l'appareil ; les partitions restent sur fond blanc.
- **Comptes partagés** : le cookie de session vaut pour `chapote.fr` et ses sous-domaines (domaine parent commun
  d'`APP_URL` et `MUSIC_URL` en production, ou `AUTH_COOKIE_DOMAIN`). Le site music expose seulement
  `/api/auth/(login|register|google|logout|me)` et envoie `X-Chapote-App: music` ; `users.signup_app` garde le
  service d'inscription, `user_apps` les services utilisés. Connexion Google : ajouter `https://music.chapote.fr`
  aux origines JavaScript autorisées du client OAuth.
- **Avis** : 1 à 5 étoiles, seulement par un compte qui a payé la partition (`music_reviews`) ; l'admin peut masquer.
- **Chiffres** : j'aime et commentaires du Reel (`POST /api/music/ingest/stats`, envoyés par la production),
  téléchargements réels.
- **Lecteur** : notes de la vidéo (`notes.json` envoyé à l'ingestion), aperçu de 25 s ; complet et pages nettes
  (`/sheets/{id}/clear/{n}.png`) pour l'acheteur (clé de commande ou compte).
- **Notes compactées** (`/sheets/{id}/notes`, site et app) : `notes = [[t, d, p, v, main, rôle, …]]`. Main : 0 gauche, 1 droite ;
  piano à plusieurs pianistes (`main` `G2`, `D2`… de la production) : 2 gauche et 3 droite du 2e, 4 et 5 du 3e… Batterie :
  `[…, élément, membre]`. Piano, guitare, violon : 7e case = placement, liste d'entiers (−1 si inconnu) : piano
  `[doigt]`, guitare `[corde 1-6, case, doigt, pince (0 p, 1 i, 2 m, 3 a)]`, violon `[corde 0-3, demi-tons, doigt,
  position, archet ±1]`. En plus : `hands` (piano `{RH, LH, RH2, LH2…: [[t, lo, hi]]}` en touches blanches ; guitare et violon
  `[[t, position]]`, seulement aux changements), `strings` (notes à vide), `pedals` (piano, résonance `[[t0, t1]]`).
  Accompagnement (rôle 0) : 7e case = programme General MIDI, 128 pour les percussions ; l'app en tire l'instrument et
  son volume.
  Une partition déjà ingérée reçoit ces champs quand la production renvoie ses notes (`music_sync.py --tous --forcer`).
- **Réseau social de l'app** : [GHOSTHANDS_SOCIAL.md](GHOSTHANDS_SOCIAL.md).
- **Import de partitions** (photo, PDF) : [GHOSTHANDS_IMPORTS.md](GHOSTHANDS_IMPORTS.md).
- **Compositions de l'app** (`/api/music/app/compositions`) : `instrument` = `batterie`, `piano`, `guitare` ou `violon` ;
  case `[pas, piste, vélocité]`, la piste étant l'élément de batterie (0-8) ou la note MIDI dans la tessiture de
  l'instrument (piano 21-108, guitare 40-88, violon 55-103). Aux instruments à hauteur, une 4e valeur facultative
  impose la main (1 gauche, 2 droite, 0 automatique ; piano et guitare) et une 5e la durée en pas. Sinon main droite
  (ou mélodie) à partir du do 60 au piano, du mi 52 à la guitare ; une note sans durée tient jusqu'à la suivante de la
  même main, une mesure au plus (export `notes.json` et app). `sound` : son choisi par l'auteur, `null` pour le son
  par défaut, sinon un des autres sons de l'instrument (`SOUNDS` de `music_compositions.py` : batterie `power`,
  `brush` ; piano `electric`, `harpsichord` ; guitare `steel`, `electric` ; violon `pizzicato`, `strings`) ; repris
  dans les pages partagées, la communauté et les remix. `tracks` : jusqu'à 3 pistes en plus de la principale
  (orchestre), chacune `{instrument, sound, notes}` aux mêmes règles, sur la même grille ; les ajouter ou les changer
  demande le Créateur ; absent d'une écriture, elles restent telles quelles. Le jeu d'une publication classe chaque
  piste à part (`?track=0..3` sur `/community/{id}/game`, ses parties et ses scores) ; les défis portent sur la
  piste principale.
- **Pseudo Instagram** facultatif à la commande : `GET /api/music/ingest/instagram-pending` +
  `POST /api/music/ingest/instagram-done`, traités par la production (message privé si la fenêtre de 24 h est ouverte).
- **IP réelle** : le nginx de music transmet la vraie IP (`X-Music-Client-IP`) signée par la clé partagée `X-Music-Proxy-Key` (= `MUSIC_INGEST_TOKEN`), utilisée par les limiteurs de connexion.
- **E-mails** : expéditeur `MUSIC_EMAIL_FROM` (« Ghost Hands Sheets <music@chapote.fr> »), réponses `MUSIC_REPLY_TO`.

## Devises (20/11/2026)

- **Paiement** : Adaptive Pricing de Stripe sur chaque session (`adaptive_pricing[enabled]=true`, désactivable par
  `MUSIC_ADAPTIVE_PRICING=false`). L'acheteur voit et paie le montant dans sa devise (taux garanti 24 h, frais de
  conversion de 2 à 4 % à sa charge), on reçoit des euros ; la session et le webhook restent en euros
  (`presentment_details` donne la devise payée). Si Stripe refuse l'option, la session est recréée en euros.
  À activer aussi dans le tableau de bord Stripe (Settings → Adaptive Pricing), qui en fixe la valeur par défaut.
- **Site** : prix en euros + équivalent indicatif « ≈ 2,15 $ » dans la devise du pays du navigateur
  (`navigator.languages`), taux BCE du jour (`GET /api/music/rates`, cache 6 h côté API).

## Lecture sur la feuille (20/11/2026)

- La production envoie `curseur.json` avec la partition (`cursor` à l'ingestion) : pour chaque attaque, son temps et sa
  place sur la page du PDF (`[t, page, x, haut, bas du système]`, fractions de la page A4). Stocké en `cursor.json`,
  renvoyé par `GET /sheets/{id}/notes` (`cursor`, coupé à 25 s pour l'aperçu). Un nouveau PDF sans curseur efface l'ancien.
- Le site joue les notes et fait glisser un curseur sur la feuille même (galerie de la fiche, pages empilées pour
  l'acheteur), la galerie suit la page jouée. Plus de rouleau de notes ni de grosse note.

## Fiches privées et dons (20/11/2026)

- Toutes les partitions ont une fiche `/s/<morceau>`. Une partition **privée** (non diffusée) ne s'y voit que par
  qui l'a (achat ou don, compte ou e-mail de la commande) et par un administrateur, avec un bandeau « page privée » ;
  sinon `GET /pieces/{slug}` répond 404 `private` et le site renvoie au catalogue. Elle ne s'achète pas.
- Qui a la partition voit ses pages nettes (`pages_full`) et le lecteur complet sur la fiche.
- Admin, onglet Partitions, colonne « Propriétaires » : achats et dons de chaque partition, **donner** la partition
  à une adresse e-mail (commande à 0 € `granted_by_user_id`, liée au compte s'il existe, e-mail de livraison
  facultatif) et retirer un don. Les dons ne comptent ni dans les ventes ni dans le chiffre.
- `index.html` servi en `no-cache` (un déploiement se voit tout de suite) ; fichiers de `/assets/` gardés un an.

## Aperçu limité à l'extrait et sécurité (20/11/2026)

- Aperçu public de la page 1 : net seulement jusqu'au bas de la dernière ligne jouée par l'extrait audio de 25 s
  (curseur), flouté dessous (`preview_cut`, `render_page1_preview`, refait à chaque ingestion avec curseur).
- Achats faits sans compte : rattachés à un compte par l'adresse e-mail **seulement si elle est vérifiée**
  (lien de confirmation, ou connexion Google) ; « Mes partitions » propose d'envoyer le lien. Un don de l'admin
  n'est lié au compte que si son adresse est vérifiée.
- Codes promo : utilisation réservée à la commande de façon atomique (plus de course entre commandes simultanées),
  rendue si la session expire ou échoue ; réponse unique `promo_invalid` (ne révèle pas qu'un code existe) ;
  devis avec code et commandes limités par IP (30 / 10 min).
- Remboursement complet (`charge.refunded` avec `refunded` vrai) : commande `refunded`, accès coupé ; remboursement partiel : rien.
- Litige (`charge.dispute.created`) : commande `disputed`, accès suspendu ; `charge.dispute.closed` gagné -> `paid` (accès rendu), perdu -> `refunded`.
  **Cochés dans Stripe** pour le webhook de la boutique (live) : `charge.refunded`, `charge.dispute.created`, `charge.dispute.closed` en plus des `checkout.session.*`.
- Droits admin sur la boutique (pages privées, pages nettes) : en production, même règle que l'administration
  (`require_superadmin`) : superadmin avec un 2nd facteur ET session qui l'a franchi (claim `mfa`). Session ouverte par
  un appareil de confiance (« C'est mon appareil » sur cm.chapote.fr, cookie commun) : fiche entièrement privée ->
  403 `twofa_session_required`, fiche en partie privée -> `admin_verify` (bandeau) ; le site ouvre la fenêtre
  « Confirmez que c'est vous » (code de l'application, clé d'accès, code de secours : `/api/auth/2fa/step-up` puis
  `/2fa/login/*`, seules routes 2FA exposées par le nginx de music) et relit la fiche. Sans 2nd facteur :
  `twofa_setup_required` et lien vers `security_url` (chapote.fr/app/profile). music.chapote.fr est une origine
  WebAuthn acceptée (`settings.webauthn_origins`, RP ID chapote.fr). Le jeton de la production (ingest) n'est pas concerné.

## Suivi des liens et INSTA20 (21/11/2026)

- Les liens envoyés après « SHEET » portent `?b=<8 caractères>` (un code par envoi, déclaré par la production avec
  `POST /api/music/ingest/links` : code -> pseudo Instagram) et `&code=INSTA20` (-20 %, créé par la migration).
- Le site garde le code (stockage local, retiré de l'adresse) ; une bannière demande l'accord. Avec l'accord seulement,
  les actions sont envoyées par lots à `POST /api/music/track` (arrivée, pages, lecture, panier, paiement, achat,
  clic vers le Reel, langue) ; la commande garde le code (`track_code`). Conservation 13 mois. Sans accord : rien.
- Admin, onglet « Suivi des liens » : liens envoyés, liens visités, et pour chacun le parcours et les achats.
- Mots-clés de cm.chapote.fr (02/12/2026) : un message privé de règle qui cite un lien de la boutique (`{url_music}`)
  part avec un `?b=` propre à la personne, déclaré au moment de l'envoi par `music_service.register_track_link` (la
  fonction de `/ingest/links`, appelée directement) : `source` = `cm_rule`, `instagram` = pseudo, `sheet_ref` = `ref`
  de la publication cm (vide pour un ancien Reel sans publication) ; tirage A/B comme un lien de la production (même
  groupe pour une personne déjà tirée). `code=…` du lien est gardé tel quel. Échec, ou message qui dépasserait
  1000 caractères : le lien de la vidéo part (son `b=` à elle). Seuls les tiroirs de la boutique déclarent (tiroir
  personnel d'un super-admin, organisations de `MUSIC_CM_ORG_IDS`) ; les données d'un compte cm supprimées, ses liens
  perdent le pseudo. Détail : docs/CM_ROUTINES.md §3 bis.

## Son exact du Reel (22/11/2026)

- La production envoie la piste audio de la vidéo publiée (reprise sur le PC, calée sur `notes.json` en retirant
  `video_debut_s`) : `POST /api/music/ingest/audio` (MP3 complet + extrait de 25 s avec fondu).
- **Vidéo parcours** : `POST /api/music/ingest/ride` `{source_ref, decor}` (jeton d'envoi) ouvre le morceau à tous dans
  l'app Ghost Hands, dans ce décor ; sa vente sur la boutique ne change pas. `decor: null` annule les deux.
- `/sheets/{id}/notes` donne `audio` : `/preview.mp3` pour tous, `/audio.mp3` (clé de commande ou compte) pour qui a la
  partition. Le lecteur joue ce son et le curseur suit `audio.currentTime` ; sans son, synthèse comme avant.
- Admin : titres des partitions, lignes de commande et liens suivis ouvrent la fiche de la boutique.

## Abonnement « toutes les partitions » — test A/B (22/11/2026)

- Chaque lien « SHEET » déclaré (`/ingest/links`) est tiré au sort : A `sheet` (prix par partition, code INSTA20) ou
  B `sub` (abonnement, code ESSAI48), part réglée par `MUSIC_SUB_AB_SHARE` (0,5). `GET /api/music/offer?b=` dit au site
  quoi montrer ; la production met le bon code dans le lien.
- `POST /api/music/subscribe` (compte connecté, accord obligatoire) : Stripe Checkout `mode=subscription`, prix
  `music_settings.sub_weekly_cents` (14 €) par semaine ; essai seulement avec un code `trial` (ESSAI48 = 2 jours), une fois
  par compte ; sans code, premier prélèvement tout de suite. `customer.subscription.*` (metadata `music_sub`) tient l'état.
- Abonné (essai ou payé, période en cours) : toutes les partitions **en vente** (pages nettes, notes et son complets,
  `GET /sheets/{id}/pdf`) ; pendant l'essai, `MUSIC_TRIAL_DOWNLOADS` (3) PDF au plus.
- Résiliation en un clic dans « Mes partitions » (`POST /api/music/subscription/cancel`) : `cancel_at_period_end`,
  plus de prélèvement, accès jusqu'à la fin de la période, sans remboursement. CGV article 7 bis (4 langues).
- **Webhook Stripe de la boutique** : cocher `customer.subscription.created`, `.updated`, `.deleted`.
- Admin : cartes « Abonnés » et « Test A/B des liens », prix de l'abonnement (onglet Prix), codes « Essai abonnement »,
  groupe A/B dans « Suivi des liens ».

### Formules (22/11/2026, soir)

- Trois formules renouvelées automatiquement (résiliation dans « Mes partitions ») : semaine 4,99 €, mois 7,99 €,
  année 49,99 € (`sub_weekly_cents`, `sub_monthly_cents`, `sub_yearly_cents`, onglet Prix) ; `plan` sur l'abonnement.
- Un code de réduction peut aussi ouvrir un essai (`music_promo_codes.trial_days`) : **INSTA20** = -20 % sur une partition
  et 48 h d'essai sur un abonnement ; c'est le code de tous les liens « SHEET ». Test A/B : A partition seule,
  B partition + les trois formules.

## Mon compte (22/11/2026)

- `/account` en onglets : Mes achats, Abonnement, Profil (photo ré-encodée 256 px partagée avec chapote.fr, nom,
  pseudo `users.nickname`), Sécurité (e-mail et sa vérification, mot de passe via `/api/auth/password`, double
  authentification : état + lien vers chapote.fr). Fenêtres modales maison, plus aucun `confirm()`.
- Résiliation : à la première demande d'un abonnement payé, offre unique « -50 % sur le prochain paiement »
  (`GET /subscription/retention`, `POST /subscription/retain` : coupon Stripe `once`) ; refusée -> plus jamais proposée.

## Codes cumulés (22/11/2026)

- Deux codes au plus par commande ou abonnement (`promo_codes`), appliqués l'un après l'autre (-20 % puis -10 % = -28 %) ;
  chacun réservé atomiquement, tous rendus si la commande n'aboutit pas ; `promo_code` de la commande = « A+B ».
- Abonnement : essai = le plus long des codes (une fois par compte) ; remise en % des codes sur le **premier paiement**
  (coupon Stripe `once`) — sans essai, mise sur la souscription ; avec essai, posée sur l'abonnement juste après sa
  création (`first_discount_pct`), pour viser le premier vrai paiement et non la facture d'essai à 0 €.
  INSTA20 = 48 h d'essai + -20 % sur le premier paiement.

## Studio (BETA, 22/11/2026)

- `/studio` (chargé à part : le reste du site n'en porte pas le poids) : instrument (piano, guitare, violon, voix/flûte),
  tempo (saisie ou tapé), calibrage (bruit de la pièce, accordage sur la note de référence), décompte d'une mesure et
  métronome, enregistrement.
- En direct : une voix suivie (YIN, sans IA) ; deux vues : partition qui s'écrit (abcjs) ou notes qui montent depuis le
  clavier. À la fin (piano, guitare) : analyse IA de tout l'enregistrement, accords compris — Basic Pitch de Spotify
  (Apache 2.0, modèle dans `public/basic-pitch/`), TensorFlow.js sur la carte graphique du navigateur (WebGL).
- Exports : MIDI, ABC, impression/PDF. Le son reste dans le navigateur (rien n'est envoyé au serveur) ; mentionné dans
  la politique de confidentialité.
- Compte : menu sur la photo de profil (`/account/achats`, `/abonnement`, `/profil`, `/securite`, studio, déconnexion).

## Journaux et petits durcissements (23/11/2026)

- **Clés hors des journaux** : le nginx du conteneur `music` écrit son journal d'accès sans paramètres d'URL ni page
  d'origine (`log_format music_sans_cles`) ; le journal d'accès d'uvicorn masque `k`, `key`, `token`, `access_token`
  et `session_id` (`***`). Le reverse proxy de l'hôte garde son propre journal : à régler sur le VPS.
- **Fiche privée** : `GET /pieces/{slug}` répond exactement comme pour une fiche inconnue (404 `not_found`), le site affiche
  « introuvable » dans les deux cas : rien ne trahit un titre pas encore diffusé.
- **Empreinte de carte des anciens abonnements** : `python -m scripts.music_card_fingerprints [--essai]` (depuis `api/`,
  ou `docker compose exec api …`) la relit chez Stripe ; idempotent, rien n'est modifié chez Stripe. Les nouveaux
  abonnements l'ont dès leur création.
