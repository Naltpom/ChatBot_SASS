# Suivi d'audience de cm.chapote.fr (site et app)

Nathan, 03/12/2026 : savoir où les visiteurs décrochent et ce qui est lent, **sans outil payant**, avec un bilan et des
suggestions de Claude chaque matin. Outils : PostHog (serveur UE), Microsoft Clarity, Google CrUX + PageSpeed Insights,
Google Search Console. Pas de Semrush (payant).

## Ce qui est mesuré, et comment

| Où | Outil | Sans accord cookies | Avec accord |
|---|---|---|---|
| Site cm.chapote.fr (`cm/src/lib/analytics.ts`) | PostHog, par le relais `/ingest` de nginx (même origine) | anonyme, en mémoire (rien sur l'appareil, nouvel anonyme à chaque chargement), pas de film | cookie PostHog, visites reliées au compte (id seulement), visites filmées (champs masqués) |
| Site | Clarity | rien | chargé (cartes de clics, visites filmées) |
| App mobile (`mobile/src/lib/analytics.ts`) | PostHog | toujours anonyme, en mémoire, pas de film, pas d'identify | (pas de fenêtre d'accord dans l'app) |
| Serveur (`api/src/cm/apps/admin/analytics/service.py`) | CrUX, PageSpeed, Search Console, + lecture de PostHog et Clarity | — | — |

Le staff (superadmin) n'est pas compté (site et app) ; `localStorage cm.analytics.staff = 1` pour essayer sur le site.
Fenêtre d'accord (`cm/src/ui/ConsentBanner.tsx`, site seulement, et seulement si `VITE_POSTHOG_KEY` ou
`VITE_CLARITY_ID` est posée) : feuille modale gardée (`Sheet` verrouillé, `closedby="none"`), ouverte dès l'arrivée tant
qu'aucun choix n'est enregistré (`localStorage cm.consent.mesure` = `oui` ou `non`). Ni croix, ni Échap, ni clic sur le
fond : seuls Refuser et Accepter la ferment, deux boutons de même classe et de même taille, Refuser d'abord, focus
initial sur la feuille. Refuser donne le même accès au site qu'Accepter : la fenêtre impose de choisir, pas d'accepter.
Partout (connexion, inscription, liste d'attente et parcours compris), sauf sur les pages légales (`/privacy`, `/terms`,
`/cgv`, `/mentions-legales`, `/politique-ia`, `/legal/*`), les retours de connexion (`*/callback`) et la maintenance
(`cm/src/consent-logic.ts`). « En savoir plus » mène à `/privacy#cookies`, où le choix reste possible ; revenir sur une
autre page sans choisir rouvre la fenêtre. Une autre fenêtre modale déjà ouverte passe d'abord ; la bulle de
l'assistant est masquée pendant la fenêtre. Absente du HTML pré-rendu. Choix modifiable sur `/privacy#cookies` ; un
retrait d'accord efface les cookies et recharge la page. Ancre `cookies` : le titre `## <n>. Cookies` du texte publié
s'il en a un, suivi du réglage « Cookies de mesure » (`cm/src/apps/accueil/legal/Legal.tsx`, `splitAfterSection`) ; sinon le
réglage seul, en bas de la page.

### Événements (mêmes noms sur le site et dans l'app ; jamais de texte saisi, d'e-mail, de pseudo ni de nom)
- `$pageview` (site, chaque page), `$screen` (app, chaque écran, ids remplacés par `:id`), `$web_vitals` (site : LCP, INP, CLS, FCP réels).
- `liste_attente_intro` {action : auto, toucher, clavier, lien} (site), `liste_attente_question` {ecran : role, accounts, networks,
  price, tests, message}, `liste_attente_ticket` ; app : `liste_attente_action` {action : modifier, effacer, deconnexion, contact}.
- `inscription_terminee` {methode : email, google, apple}, `connexion` {methode : email, google, apple, cle}.
- `compte_supprime` {methode : email, google, apple} : site et app, une seule fois, après la réponse 200 de `DELETE /api/auth/me` et avant
  la déconnexion ; `methode` vient de `auth_source` (autre que google ou apple = email). Ni e-mail, ni nom, ni motif.
- `compte_connexion_debut` {plateforme, groupe?}, `compte_connecte` {plateforme}, `compte_connexion_echec` {plateforme, statut/code (site) ou raison (app)}.
- `video_programmee` {type/nature, nb, plateformes, maintenant}, `brouillon_cree`, `commentaire_repondu` {prive}, `commentaire_action` {action} (site).
- `partage_recu`, `notification_ouverte` (app), `consentement` {choix : oui, non} (site), `erreur_api` {chemin, statut : 5xx ou 0 = réseau}.
- Automatiques (site) : clics (`$autocapture`), `$rageclick`, `$dead_click`, `$exception`, `$pageleave`.

## Le rapport quotidien

`GET /api/cm/admin/analytics?jours=1..28` (superadmin connecté, ou `Authorization: Bearer <CM_SERVICE_TOKEN>` d'un compte
superadmin) → `{periode, posthog, clarity, vitesse, recherche, media_storage, genere_le}` ; une source manquante ou en
panne vaut `{"indisponible": "<raison>"}` sans gêner les autres. `media_storage` : espace du magasin des médias de cm
(lu en base, [STOCKAGE_MEDIAS.md](STOCKAGE_MEDIAS.md)) `{used_bytes, objects, ceiling_bytes, percent}` ;
`ceiling_bytes` et `percent` valent `null` sans plafond global (`CM_MEDIA_GLOBAL_MAX_GB` = 0), tout vaut 0 avec
`CM_MEDIA_STORE=local`. Gardé 10 min ; Clarity : 8 appels par jour au plus (quota 10).
Lu chaque matin par la tâche planifiée Claude « Bilan cm » (dépôt Naltpom/claude-cloud : `scripts/cm_analytics.py`, skill
`bilan-cm`) : bilan dans `analyses/cm/AAAA-MM-JJ.md`, 1 à 3 suggestions en user stories « idea » dans `/admin/user-stories`.

## Mise en route (une fois)

Variables du serveur (`.env` à côté de `docker-compose.prod.yml`), puis `./deploy.sh` :

| Variable | Où la trouver | Secret ? |
|---|---|---|
| `VITE_POSTHOG_KEY` | PostHog → Project settings → Project API key (`phc_…`) | non (publique, dans le site) |
| `VITE_CLARITY_ID` | Clarity → Settings → Overview → Project ID | non (publique) |
| `POSTHOG_PROJECT_ID` | PostHog → Project settings → Project ID (nombre) | non |
| `POSTHOG_PERSONAL_API_KEY` | PostHog → Account settings → Personal API keys, portée « Query: Read » sur ce projet | **oui** |
| `CLARITY_EXPORT_TOKEN` | Clarity → Settings → Data Export → Generate new API token | **oui** |
| `GOOGLE_API_KEY` | Google Cloud → APIs & Services → Credentials → API key, limitée à « PageSpeed Insights API » et « Chrome UX Report API » | **oui** |
| `GSC_SERVICE_ACCOUNT_JSON` | Google Cloud → compte de service → clé JSON, **en base64** (`base64 -w0 cle.json`) ; l'adresse du compte de service ajoutée comme utilisateur (Lecture) dans Search Console | **oui** |
| `GSC_SITE_URL` | `sc-domain:chapote.fr` (propriété de domaine, vérifiée par un enregistrement TXT chez OVH) ou `https://cm.chapote.fr/` | non |

App mobile : `EXPO_PUBLIC_POSTHOG_KEY` dans les variables EAS (preview et production), puis `eas update` (pas de nouveau
build natif) ; mettre à jour les fiches de confidentialité des stores (voir `mobile/README.md`).

Réglages PostHog conseillés : projet hébergé dans l'UE ; Project settings → « Discard client IP data » ; Session replay activé
(il ne démarre qu'après accord) ; Web analytics / Web vitals activés.

## Vie privée

- Zones sensibles masquées : un élément qui porte `SENSITIVE_ATTRS` (`cm/src/lib/analytics.ts` : classe `ph-no-capture`,
  `data-ph-mask`, `data-clarity-mask="True"`) n'envoie à PostHog ni clic ni texte (lui et ses enfants), il est remplacé
  par un bloc vide dans le film, et Clarity le masque ; posé sur le bloc du jeton et du secret d'un webhook montrés une
  fois et sur le champ de valeur d'un secret de Chain Maker.
- Sans accord : mesure d'audience anonyme sans rien écrire sur l'appareil (exemptée de consentement selon la CNIL quand elle
  reste anonyme et limitée à la mesure) ; pas de film, pas de Clarity.
- La page Confidentialité (texte dans `/admin/legal`) doit citer PostHog (UE) et Microsoft Clarity, les finalités (mesure
  d'audience, amélioration du site), la durée des cookies et le lien `/privacy#cookies` pour changer d'avis.
