# cm.chapote.fr : un seul code pour le site et l'app (audit et proposition, 03/12/2026)

> Statut : **décidé le 03/12/2026 : piste C (app Expo universelle), essayée en v2 à côté du site actuel** (§0).
> Le reste du document garde l'audit et la comparaison des pistes, pour mémoire.

## 0. Décisions de Nathan (03/12/2026)

- **Cible : C, l'app Expo universelle.** `mobile/` devient la source des écrans connectés pour Android, iOS et le web,
  parce que **le ressenti natif de l'app prime** : la coque WebView (piste A) est écartée.
- **Les pages qu'Expo gère mal restent sur le site Vite actuel** : landing, SEO, pages légales, admin, Proto Cut, Promo.
- **Essai côte à côte, sans toucher cm.chapote.fr** : la version Expo web est servie sur une **adresse séparée (v2)**, pour
  comparer le web d'aujourd'hui et le web Expo avant toute bascule. Il n'y a ni redirection ni cohabitation sous le même
  domaine pendant l'essai.
- **Gel des écrans du site** (nouvelles fonctions dans `mobile/` seulement) **après l'essai**, pas avant.
- **Ajouts à l'API autorisés** : session web créée depuis le jeton d'appareil, `POST /api/auth/apple`, suppression de compte dans l'app.
- **iOS** : rendre le site installable (PWA) tout de suite.

Points de vigilance de la critique, à mesurer pendant l'essai v2 :
- **poids du premier chargement** (≈ 750 Ko gzip estimés, contre ≈ 200 Ko pour le site) ;
- **mise en page desktop** : des briques de mise en page responsives plutôt que des copies `*.desktop.tsx` d'écrans ;
- « tirer pour actualiser » et clavier sur le web ;
- variantes `.web` à écrire : transport HTTP par cookie, stockage, envoi par morceaux, sélecteur de date, notifications.

**Adresse de la v2** : le cookie de session est posé sur le domaine `chapote.fr` (`AUTH_COOKIE_DOMAIN`). Une v2 sur un
sous-domaine de chapote.fr (ex. `v2.cm.chapote.fr`) se connecte donc sans rien changer à l'API. Une v2 sur un autre
domaine (ex. `cm.naltpom.fr`) ne recevrait pas ce cookie : elle demanderait une connexion par jeton et du CORS dans l'API.

## 0 bis. Essai v2 (v2.cm.chapote.fr)

### Ce qui est servi

- **L'app Expo (`mobile/`) exportée pour le web** (`npx expo export -p web`) : une seule page `index.html`, les
  paquets JS dans `/_expo/static/` et les polices et images dans `/assets/`. Les noms de ces fichiers contiennent leur
  empreinte, donc ils sont gardés un an (`immutable`). `index.html` est en `no-cache`.
- **Le même relais `/api` que cm.chapote.fr** : mêmes routes (`/api/cm|tiktok|youtube/`, liste blanche de
  `/api/auth/…`, `/api/version`), mêmes en-têtes (`X-Cm-Proxy-Key`, `X-Cm-Client-IP`, `X-Forwarded-Proto`,
  `X-Real-IP`), même cible (`api:8000`) et même limite de 10 Mo par morceau.
  - Le navigateur appelle la v2 elle-même. Le cookie de session (`Domain=chapote.fr`, `SameSite=Lax`) est donc envoyé
    comme sur le site.
  - L'app envoie `X-Chapote-App: cm`, comme le site, et en plus `X-Chapote-Client: cm-v2`. L'API ne lit pas ce
    dernier en-tête.
- **Repli SPA** : toute adresse qui n'est pas un fichier renvoie `index.html`, puis expo-router affiche l'écran.
  - Un fichier absent de `/_expo/` ou de `/assets/` répond 404, jamais la page de l'app.
  - Une erreur n'est jamais mise en cache.
- **Pas d'indexation** : en-tête `X-Robots-Tag: noindex, nofollow` sur toutes les réponses, et `robots.txt` qui
  répond `Disallow: /`.
- **CSP aussi stricte que celle du site** :
  - `script-src 'self'` : aucun script en ligne et aucun `eval` dans l'export ;
  - `style-src 'self' 'unsafe-inline'` : react-native-web et expo-font créent des feuilles de style à l'exécution ;
  - `blob:` dans `img-src`, `media-src` et `connect-src` : la vidéo choisie a une adresse `blob:` ;
  - `frame-src 'none'` : pas de Google (GSI), pas de Turnstile, pas d'Assistant, pas de lecteur intégré ;
  - les autres en-têtes sont ceux du site (HSTS, `X-Frame-Options`, `nosniff`, `Referrer-Policy`).
  - Contrôle fait dans Chromium avec cette CSP : 0 violation sur la connexion, le planning, les stats et
    « Nouvelle publication » (`?demo=full`), en 390 et 1 280 px. Les polices se chargent, et l'aperçu et la relecture
    d'une adresse `blob:` passent.
- **Pas de `sw-push.js`** : le Web Push n'est pas repris sur la v2 (voir `mobile/src/lib/push.web.ts`).
- **Fichiers** :
  - `mobile/Dockerfile.web` : node:22-alpine pour `npm ci` (avec `mobile/.npmrc`) et `expo export -p web`, puis
    nginx:1.27-alpine ;
  - `mobile/.dockerignore` ;
  - `mobile/nginx.web.conf` : modèle dont `${CM_PROXY_KEY}` est remplacé au démarrage, comme `cm/nginx.conf`.
    **Le relais `/api` y est recopié** : une route ajoutée à `cm/nginx.conf` pendant l'essai doit l'être aussi ici ;
  - le service compose `cm-v2` (profil `v2`, `chatbot-cm-v2`, `127.0.0.1:${CM_V2_PORT:-3013}`, `CM_PROXY_KEY`,
    démarre après l'API).
- **Le service `cm`, cm.chapote.fr et l'app Android/iOS ne changent pas.**

### Construire et essayer en local

```bash
docker build -f mobile/Dockerfile.web -t chatbot-cm-v2 mobile        # contexte = ./mobile (src/core y est déjà)
docker run --rm -p 127.0.0.1:3013:80 -e CM_PROXY_KEY=essai --add-host api:host-gateway chatbot-cm-v2
# http://127.0.0.1:3013/?demo=full : fausse API (captures). Sans ?demo, la vraie API répond via api:8000.
```

Sans le service `api`, `/api/…` répond 502. nginx a besoin que le nom `api` se résolve au démarrage : en dehors de
compose, il faut donc garder `--add-host`.
Mesures du 03/12/2026 :
- build en ~50 s, dont `npm ci` ~25 s et l'export ~25 s ;
- image de 79 Mo, export de 4,1 Mo (dont 3,3 Mo de JS non compressé).

### Ce que Nathan doit faire sur le serveur

1. **DNS** : un enregistrement `A` (et `AAAA` s'il y a de l'IPv6) `v2.cm.chapote.fr`, qui pointe vers le VPS comme
   `cm.chapote.fr`.
2. **Reverse proxy de l'hôte** : un vhost sur le modèle de celui de cm.chapote.fr, avec TLS (certbot) et tout envoyé
   vers `127.0.0.1:3013`. Il doit transmettre `X-Forwarded-For`, comme pour cm, sinon les limites par IP de l'API
   voient l'IP du proxy. Exemple nginx :

   ```nginx
   server {
       listen 443 ssl;  http2 on;
       server_name v2.cm.chapote.fr;
       # ssl_certificate … (certbot --nginx -d v2.cm.chapote.fr)
       client_max_body_size 10m;            # morceaux de 8 Mio
       location / {
           proxy_pass http://127.0.0.1:3013;
           proxy_http_version 1.1;
           proxy_set_header Host $host;
           proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
           proxy_set_header X-Forwarded-Proto https;
           proxy_request_buffering off;
           proxy_read_timeout 600s;
       }
   }
   ```
3. **`.env`** :
   - rien d'obligatoire : `CM_PROXY_KEY` est déjà celle du service `cm` ;
   - `CM_V2_PORT=…` seulement si le port 3013 est déjà pris sur l'hôte.
4. **Déployer** : le service `cm-v2` a le profil compose `v2`. `./deploy.sh` (`docker compose build` puis `up -d`
   sans profil) l'ignore donc : un échec de son build ne peut pas arrêter le déploiement de la production
   (`set -e`, avant les migrations).
   - Le construire et le (re)démarrer à part, après `./deploy.sh` :
     `docker compose -f docker-compose.prod.yml --profile v2 up -d --build cm-v2`.
   - Une fois l'essai jugé stable, `COMPOSE_PROFILES=v2` dans le `.env` du serveur le fait entrer dans chaque
     `./deploy.sh` (un échec de son build arrêterait alors tout le déploiement).
   - Pour retirer l'essai : `docker compose -f docker-compose.prod.yml --profile v2 rm -sf cm-v2`, puis supprimer le
     service du fichier.
5. **Console Google** : rien à faire pendant l'essai, car la v2 n'utilise pas Google Identity Services. « Continuer
   avec Google » ouvre cm.chapote.fr/connexion.
   - Si un jour la v2 charge GSI : ajouter l'origine JavaScript `https://v2.cm.chapote.fr` au client OAuth web, et
     `accounts.google.com/gsi/` dans la CSP (`script-src`, `style-src`, `frame-src`, `connect-src`), comme sur le site.
6. **API : aucune modification attendue.** Vérifié en lisant `api/` :

   | Point | Verdict pour v2.cm.chapote.fr |
   |---|---|
   | CORS (`CORSMiddleware`, origine `APP_URL` seule) | Ne s'applique pas : tout passe par la même origine (nginx de la v2) |
   | Cookie de session | `Domain=chapote.fr` en production (`cookie_domain`), donc reçu par la v2 |
   | CSRF | `SameSite=Lax` seul : v2.cm.chapote.fr et chapote.fr sont le même site. Aucun contrôle d'`Origin` ni de `Referer` sur les routes de cm |
   | `Host` | Pas contrôlé : l'API ne refuse pas `Host: v2.cm.chapote.fr` |
   | IP du visiteur (`X-Cm-Proxy-Key` + `X-Cm-Client-IP`, `services/user_apps.py`) | Même clé, mêmes en-têtes que cm |
   | `X-Chapote-App: cm` (bêta, appareil de confiance, « vu sur le site », services) | Même valeur que le site |
   | WebAuthn (`webauthn_origins` = APP_URL, CM_URL, EMAILS_URL, MUSIC_URL) | **v2 absente** : les clés d'accès et le 2FA par clé ne marchent pas sur la v2. L'app web ne les propose pas (code TOTP ou code de secours, clé sur cm.chapote.fr). Pour les ajouter un jour, il faudra mettre l'origine v2 dans `webauthn_origins` (changement d'API) |
   | Appareil de confiance (`chapote_trusted`, limité à l'hôte) | Propre à la v2 : « C'est mon appareil » coché sur cm.chapote.fr ne vaut pas sur la v2, et inversement |
   | Turnstile | Pas utilisé par la v2 (formulaire `/avis` et chat restés sur le site) : rien à déclarer chez Cloudflare |
   | Retours OAuth (`CM_URL/<plateforme>/callback`, Drive `CM_URL/drive/callback`) | Restent sur cm.chapote.fr (voir les limites) |
   | Liens envoyés (e-mails, notifications, invitations `CM_URL/api/cm/join`) | Pointent vers cm.chapote.fr |

### Limites connues de l'essai

- **Connexion d'un compte** (TikTok, YouTube, Instagram, Threads, Facebook, Drive) : l'autorisation s'ouvre depuis la
  v2, mais le retour arrive sur `https://cm.chapote.fr/<plateforme>/callback`, la seule adresse déclarée chez les
  plateformes. On revient ensuite à la main sur l'onglet de la v2. C'est acceptable pour l'essai, et on ne change
  rien chez les plateformes.
- **Google et les clés d'accès** se font sur cm.chapote.fr. La v2 entre seule au retour sur son onglet, grâce au
  cookie commun.
- **Pas de notifications du navigateur** sur la v2 : « Recevoir ici » renvoie vers cm.chapote.fr.
- **L'Assistant** (onglet caché sur le web) et **les pages restées sur le site** n'existent pas sur la v2 : landing,
  pages légales, admin, Proto Cut, Promo, `/avis`, parcours d'inscription cachés.
- **Adresses du site tapées sur la v2** : `/planning`, `/reglages`, `/bibliotheque`… répondent 200, mais expo-router
  affiche « Unmatched Route ». Les écrans de l'app ont leurs propres chemins (`/`, `/settings`, `/library`). La table
  `mobile/src/lib/web-route.ts` sait faire la conversion, mais elle n'est pas encore appliquée à la navigation
  directe. Il faudrait un `+not-found` web qui redirige grâce à `appPathFor`.
- `?demo=<état>` active la fausse API dans l'onglet, et `?demo=off` la quitte. C'est réservé aux captures : l'adresse
  n'est lue qu'en local (`localhost`, `127.0.0.1`) ou dans un export fait avec `EXPO_PUBLIC_DEMO=1`. Sur
  v2.cm.chapote.fr, `?demo=` ne fait rien (ni stockage effacé, ni faux comptes).

### Grille de comparaison (site actuel ↔ v2)

Mesures du 03/12/2026, faites en local (deux conteneurs nginx avec la même compression gzip), dans Chromium en
390 × 844, cache vidé, médiane de 3 essais. Profil « 4G lente » : 150 ms de latence, 1,6 Mbit/s, processeur ralenti
4 fois. Sans API, donc avant les données.

| Page | Requêtes | Transféré | 1er affichage (local) | 1er affichage (4G lente) | Réseau calme (4G lente) |
|---|---|---|---|---|---|
| Site, `/connexion` | 14 (7 JS) | 250 Ko | 72 ms | 1,5 s | 2,6 s |
| Site, `/` (landing pré-rendue) | 19 | 410 Ko | 96 ms | 0,9 s | 3,3 s |
| **v2, `/login`** | 11 (5 JS) | **843 Ko** | 468 ms | **5,1 s** | 6,0 s |
| v2, planning (`?demo=full`) | 9 (6 JS) | 847 Ko | 516 ms | 5,2 s | 6,0 s |

Détail du poids de la v2 :
- le JS de départ pèse 737 Ko gzip (`__common` 439 Ko et `entry` 297 Ko), conforme à l'estimation de ≈ 750 Ko du §0 ;
- s'y ajoutent deux polices `.ttf` de ≈ 49 Ko chacune ;
- un écran ouvert ensuite charge son propre paquet, de 1 à 50 Ko.

Le premier affichage de la v2 arrive environ 3,5 s plus tard que le site en 4G lente. **C'est le point à
travailler avant une bascule.** Pistes :
- polices en `woff2` ;
- découpage de `__common` (toutes les icônes, react-native-web entier) ;
- écran de chargement dans `index.html`.

Une visite suivante ne retélécharge que `index.html`, puisque le reste est `immutable`.

Écrans à comparer pendant l'essai (étapes 1 et 2 : vraie API, mise en page large à partir de 1 024 px) :

| Écran | Site actuel | v2 (état au 03/12) | Ressenti de Nathan |
|---|---|---|---|
| Connexion | e-mail, Google, clé d'accès, 2FA | e-mail + mot de passe, 2FA par code ou code de secours ; Google et clé → cm.chapote.fr | |
| Planning | liste, semaine, filtres | idem, barre latérale ≥ 1 024 px, colonne de 960 px | |
| Nouvelle publication | envoi par morceaux, reprise | envoi par morceaux (`Blob.slice`), reprise, date en `datetime-local` | |
| Brouillons, Mes réseaux, Partage, Bibliothèque | oui | oui (connexion d'un compte : retour sur cm.chapote.fr) | |
| Stats | courbes, mode « par jour » | courbe empilée de l'app, sans mode « par jour » (§1) | |
| Commentaires / Messages | oui | oui, deux volets pour Messages en large | |
| Réglages, sécurité | TOTP, clés d'accès, appareils | appareils, TOTP ; pas d'ajout de clé d'accès | |
| Notifications du navigateur | Web Push | non (renvoi vers le site) | |
| « Tirer pour actualiser », clavier, retour du navigateur | natif du web | à vérifier pendant l'essai | |

## 1. Le problème, chiffré

Une modification se fait deux fois (site `cm/` et app `mobile/`), bientôt trois avec iOS si rien ne change.

| Mesure | Valeur |
|---|---|
| Code | site `cm/src` ≈ 47 000 lignes, app `mobile/src` ≈ 25 000, commun (`shared/cm-core`) ≈ 2 400 |
| Commits de l'app qui touchent aussi le site | **24 sur 30 (80 %)**, du 29/11 au 03/12 |
| Clients API | 130 routes en commun (95 % de celles de l'app), 104 types en commun, déjà divergents (`Me`, `Stats.source`…) |
| Traductions | même moteur `t('texte FR')` recopié ; 1 486 clés en commun, dont **140 traduites autrement** ; 1 730 clés propres au site, 919 propres à l'app |
| Logique et tests recopiés | waitlist 100 %, notifications 98 %, groupes et partage 98 %, reconnexion 97 %, sécurité 90 % |
| Composer | deux registres parallèles (≈ 2 350 lignes côté site, ≈ 3 200 côté app) |
| Fonctions du site absentes de l'app | étiquettes, parcours d'inscription, assistant de la liste d'attente, stats par jour, YouTube Analytics, export TikTok, TOTP et clés d'accès, brouillons partagés |

Les écrans de l'app sont seulement *ressemblants* à ceux du site : par exemple, la courbe des vues est empilée dans l'app,
non empilée et avec un mode « par jour » sur le site.
**iOS n'ajoute pas de troisième code** : Expo construit Android et iOS à partir du même projet.
En revanche, iOS ajoute une troisième surface à tester et à faire valider par Apple.

Le site est déjà un seul code pour le téléphone et l'ordinateur :
- un seul `Layout` (barre d'onglets en bas sur téléphone, barre latérale sur ordinateur) ;
- une bascule en CSS à 1 024 px ;
- `useDesktop()` dans 4 écrans.

Le web mobile et le desktop ne sont donc pas le problème. Le problème, c'est l'app, qui réécrit chaque écran en React Native.

## 2. Méthode

1. **Audit** par 4 agents en lecture seule : architecture du site, architecture de l'app, matrice de duplication par
   fonctionnalité, options d'infrastructure.
2. **Conception** par 3 architectes indépendants, chacun sur une piste imposée.
3. **Critique** de chaque proposition par 3 relecteurs adversariaux : faisabilité technique dans le code, risque de
   migration, produit et stores.
4. **Contre-vérification** dans le code des 6 bugs de parité signalés.
5. **Synthèse**.

## 3. Les trois pistes

| Piste | Note | Une modification d'écran à la fin | Effort | Verdict |
|---|---|---|---|---|
| **A. Le web est la source, l'app est une coque** : `cm/` sert toutes les surfaces ; l'app = WebView Expo sur cm.chapote.fr + ponts natifs | **7/10** | **1 endroit** (`cm/`), 1 à 3 fichiers, sans build ni OTA | ≈ 35-40 j-session | **Recommandée** |
| B. Deux rendus, un socle commun : API, traductions, logique et contrôleurs partagés ; vue écrite deux fois | 5/10 | 2-3 endroits pour une retouche d'interface, 4-5 pour une fonction | 45-60 j | Bonne hygiène, mais ne règle pas le problème |
| C. App universelle Expo, servie aussi sur le web (`/app`) | 4,5/10 | 1 projet, mais variantes `*.desktop.tsx` (nouveau doublon) | 65-80 j | Rejetée |

**Pourquoi C est rejetée.** Les relecteurs l'ont vérifié dans le code :
- premier chargement mesuré à ≈ 750 Ko gzip, contre ≈ 200 Ko pour le site ;
- `RefreshControl` (18 usages) n'existe pas dans react-native-web ;
- le desktop régresserait par rapport au CSS actuel, et ses variantes `*.desktop.tsx` recréent un doublon ;
- deux applications d'une page cohabiteraient pendant des mois, avec des redirections nginx incapables de traduire les paramètres ;
- les parcours d'inscription et Proto Cut restent sur Vite et dépendent du Composer du site, qu'on ne peut donc pas supprimer.

**Pourquoi B ne suffit pas.** Chaque vue reste écrite à la main deux fois. Pour garantir l'identité visuelle « web
mobile = app », il faudrait un catalogue de composants miroir, qui serait lui aussi en double. On garde de B ses
garde-fous : un protocole versionné dans `shared/` et des règles écrites.

**Pourquoi A.**
- Le site est déjà presque un sur-ensemble de l'app : 8 fonctions n'existent que sur le web, alors que les fonctions
  propres à l'app sont toutes natives (push, partage depuis la galerie, biométrie, icônes, mises à jour du store).
- Le `Layout` du site a été écrit « aligné sur l'app mobile ».
- Le bundle du site est léger.
- L'app n'est qu'en test fermé sur le Play Store, donc la bascule ne gêne presque personne.
- **Une correction déployée sur le site arrive dans l'app sans build ni OTA.**

## 4. La cible

```
cm/            SOURCE UNIQUE de l'interface connectée : web desktop, web mobile, app Android et iOS
  src/native/  NOUVEAU (≈ 300-400 lignes, inactif hors de la coque) : shell.ts (inShell, call, on, caps),
               media.ts (File | média natif), auth.ts (Google natif, second facteur biométrique, Apple)
  règle        toute route connectée marche à 360-390 px ; desktop ≥ 1 024 px = mise en page et ergonomie en plus,
               jamais une fonction métier en plus (exceptions : Proto Cut, Promo, Administration, masqués dans la coque)
shared/cm-core/ + bridge.ts (protocole du pont versionné : appels, évènements, capacités)
                + push-routes.ts (type de notification → adresse du site)
mobile/        COQUE NATIVE : même projet Expo, mêmes identifiants, EAS, OTA ; ≈ 2 500-3 000 lignes au lieu de 25 000
  src/shell/   WebView, serveur du pont, nav.ts (liens externes → Custom Tab, mailto, téléchargements → galerie,
               retour Android), links.ts (App Links rechargés dans la WebView), session.ts (liaison PKCE,
               /mobile/refresh à chaque ouverture et retour au premier plan), push, partage, envoi par morceaux,
               hors ligne, erreurs JS relayées
```

**On garde Expo plutôt que Capacitor**, pour trois raisons :
- l'API n'accepte que les jetons `ExponentPushToken` (`api/src/routers/cm_mobile.py`) ;
- le projet EAS, les identifiants et l'OTA existent déjà ;
- la bascule peut se faire derrière un drapeau dans le binaire actuel, avec un retour arrière immédiat.

Les autres projets du dépôt (`api/`, `app/`, `widget/`, `music/`, `demo/`, `emails/`, `integrations/`) ne sont pas touchés.
Il y a deux exceptions, à arbitrer par Nathan (§7) :
- les petits ajouts à l'API ;
- l'AASA sur chapote.fr (projet `app/`) si l'on veut les clés d'accès sur iOS.

## 5. Trajectoire

Chaque étape se livre seule, dans une PR courte, et a son suivi dans la user story de cm. Le produit n'est jamais gelé.

| # | Étape | j | Critère de réussite |
|---|---|---|---|
| 0 | Cadre : user story, ce document, règle de transition, correctif Threads dans `shared/` | 0,5 | `sync --check` vert, tests Threads verts dans les deux projets |
| 1 | **Spike** de la coque Android, avec critère d'abandon | 2 | Planning < 1,5 s à chaud en 4G, 200 cartes sans saccade, envoi de 1 Go, session gardée après redémarrage, retour OAuth sur 2 plateformes revenu connecté, iframe tierce refusée par le pont. **Sinon : arrêt et repli sur la piste B** |
| 2 | Protocole du pont dans `shared/cm-core` + client `cm/src/native` | 1,5 | Site strictement inchangé hors de la coque |
| 3 | Coque Android complète, derrière un drapeau (OTA si aucun module natif n'est ajouté) | 5 | Nathan l'utilise 3 jours ; notification encore reçue à J+8 ; chaque type de notification ouvre le bon écran ; reconnexions TikTok, YouTube, Instagram et Drive OK |
| 4 | Site « prêt pour la coque » : Google natif, 2FA biométrique, feuilles fermées par le bouton retour, CSS `in-shell`, actualisation au retour, textes « Android » limités à Android | 5 | Desktop et web mobile inchangés hors de la coque |
| 5 | Parité : rapatrier dans `cm/` ce que l'app fait mieux (pager à glisser, états vides, logique pure la mieux testée) | 4 | Liste de parité cochée à 100 % |
| 6 | Partage depuis la galerie et médias natifs (envoi par morceaux par la coque) | 4 | Vidéo de 2 Go partagée, envoyée sans recompression, reprise après coupure |
| 7 | Bascule Android des testeurs | 1 | Crashs ≤ à ceux de l'ancienne app ; aucune PR mobile pour une fonction produit pendant 2 semaines |
| 8 | iOS avec la même coque | 7 | TestFlight, APNs, connexion (Apple, Google, mot de passe), app acceptée en revue, ou plan B appliqué |
| 9 | Nettoyage : suppression des ≈ 21 000 lignes d'écrans React Native | 2 | `mobile/src` ≤ 3 000 lignes ; sur les 20 commits produit suivants, aucun ne touche à la fois `cm/src/pages` et `mobile/src` |

**iOS tout de suite, sans attendre le chantier :**
- rendre le site installable (PWA : manifest, icône, meta Apple), soit 0,5 à 1 j et aucune revue Apple. Un iPhone a
  alors le même produit que le web mobile, notifications comprises (Web Push d'une PWA installée, iOS ≥ 16.4) ;
- lancer en parallèle les démarches Apple : compte développeur, fiche App Store Connect `fr.chapote.cm`, clé APNs.

**Ne pas publier l'app React Native actuelle sur iOS**, pour quatre raisons :
- elle serait remplacée par la coque quelques semaines plus tard ;
- son retour OAuth n'est pas fiable sur iOS ;
- son extension de partage est risquée ;
- elle se heurte à la règle 4.8 (Google natif sans Sign in with Apple) et sa suppression de compte passe par un simple mailto.

## 6. Bugs de parité contre-vérifiés

| Signalé par l'audit | Verdict |
|---|---|
| Le compteur Threads compte les emojis en UTF-16 dans l'app, en octets UTF-8 sur le site et dans l'API | **Réel**. L'app affichait « valide » un texte refusé ensuite par l'API. **Corrigé** : `threadsLength` est dans `shared/cm-core/platforms.ts`, importé des deux côtés, et testé |
| `fmtDuration` et `pct` ne passent pas par `t()` dans l'app | Réel, mineur (espace avant « % » en anglais) |
| Repli de `upgradeOf` (texte d'Instagram sur le site, de Threads dans l'app) | Réel, ne touche que des cas presque introuvables |
| Types API divergents (`Me`, `Stats.source`, `SeriesValues`) | Réel à la compilation, sans effet visible pour l'utilisateur |
| Carte de commentaire remplacée sans `keepListFields` dans l'app | Faux positif |
| Cache de `useLoad` sans `me.id` sur le site | Faux positif |

## 7. Décisions de Nathan

1. **Cible** : A (coque), B (socle partagé) ou C (Expo universel). Recommandation : **A, décidée après le spike de 2 jours**.
2. **Ressenti** : acceptes-tu que l'app ait l'ergonomie du web mobile (pas de transitions natives entre écrans), en
   gardant le retour, les notifications, le partage et l'haptique ? Recommandation : oui, c'est le prix de « identiques ».
3. **Petits ajouts à l'API**, hors du périmètre cm/mobile/shared :
   - jeton d'appareil → session web, pour basculer sans reconnexion ;
   - `POST /api/auth/apple` ;
   - suppression de compte dans l'app (règle Apple 5.1.1(v)).

   Recommandation : les trois.
4. **Règle 4.8 sur iOS** : Sign in with Apple (recommandé), ou retirer Google sur iOS.
5. **Plan B si Apple refuse la coque (règle 4.2)** : PWA seulement (recommandé), ou barre d'onglets native au-dessus de la WebView.
6. **Gel des écrans React Native** : dès maintenant pour les nouvelles fonctions (recommandé), seulement les correctifs bloquants.
7. **iPad en v1 iOS** : non (recommandé), oui en v1.1.
8. **Partage depuis la galerie** : avant la bascule Android (recommandé), reporté en v1.1 sur iOS.

## 8. Règles de transition (à reporter dans CLAUDE.md une fois A décidée)

- Toute nouvelle fonction ou retouche d'un écran connecté se fait dans `cm/` seulement. Les écrans React Native de
  `mobile/` ne reçoivent que des correctifs bloquants ou de sécurité.
- Une logique qui doit exister des deux côtés pendant la transition va dans `shared/cm-core` (copiée par `sync.mjs`),
  jamais recopiée à la main.
- Toute capacité native passe par `shared/cm-core/bridge.ts` : appel versionné, capacité annoncée, repli web
  obligatoire, test. Le site ne suppose jamais qu'une coque récente est installée.
- Aucun texte d'interface ne cite Android, Google Play ou un prix sans une branche de plateforme.
- Les changements de `.github/workflows/ci.yml` sont regroupés en une seule PR, car toute modification de ce fichier relance toute la CI.

## 9. Risques principaux

- **Apple 4.2 (« site emballé »)** : risque de refus estimé à 30-50 % à la première soumission. Parades : de vraies
  fonctions natives (APNs, Apple et Google natifs, biométrie, sélection et envoi natifs, partage), des notes de revue,
  et le plan B en PWA.
- **Ressenti moins natif** (transitions, longues listes) : à mesurer au spike sur un Android d'entrée de gamme.
- **Appareil révoqué au bout de 7 jours** si la coque n'appelle pas `/mobile/refresh` : les notifications s'arrêtent
  sans bruit. D'où le critère J+8 à l'étape 3.
- **Déployer le site, c'est déployer l'app** : une régression sur master casse l'app aussitôt. Parades : la
  négociation des capacités et la CI cm-web.
- **Sécurité du pont** : sur Android, les iframes peuvent atteindre le pont. Parades : un secret par chargement dans
  la frame principale et une liste blanche, testés au spike.
- **Conflits avec le travail produit en cours** (user story « Retours UI du 03/12 ») : petites PR, et gel immédiat des nouveautés dans `mobile/`.
