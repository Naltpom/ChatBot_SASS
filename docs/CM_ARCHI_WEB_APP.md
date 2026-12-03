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
