# Démo TikTok de chapote.fr : vidéos à filmer pour TikTok

**chapote.fr (`/app/tiktok`) est la référence pour TikTok.** Rien ici ne change cm.chapote.fr : ses
publications restent en `FILE_UPLOAD`, son adaptateur et sa doc sont intacts.

Deux demandes, donc **deux vidéos**, chacune filmée **en une seule prise** (pas de coupe au montage) :

- **A. Audit Direct Post** (refusé le 01/12/2026 : *« The Demo Video does not show a successful publication result on
  TikTok »*). App de production, compte TikTok de test **privé**.
- **B. Nouvelles autorisations** `user.info.profile`, `user.info.stats`, `video.list` (profil, statistiques,
  vidéos). App **Sandbox** de TikTok, à faire après A.

La vidéo guide (`out/guide-demo-tiktok.mp4`, non versionnée, à régénérer, voir plus bas) montre chaque geste avec,
à côté, l'exigence des [Content Sharing Guidelines](https://developers.tiktok.com/doc/content-sharing-guidelines)
qu'il prouve. Les écrans de chapote.fr y sont filmés par `record.mjs` avec un faux compte (API simulée) ; les écrans
TikTok sont des maquettes.

## Avant de filmer

1. OBS (ou la Xbox Game Bar) en 1080p, écran entier ; Chrome sur `https://chapote.fr/app/tiktok`.
2. Bouton **FR / EN** du module TikTok sur **EN** (textes obligatoires mot pour mot en anglais).
3. Le téléphone avec l'app TikTok visible : filmé, ou en recopie d'écran (scrcpy, Phone Link).
4. Une vidéo test **originale** en MP4 de 10 à 30 s (sans logo ni filigrane).
5. Le compte TikTok de test n'est **pas encore** connecté à Chapote (on filme la connexion).

## A. Audit Direct Post : plan par plan

| # | Où | Geste | Exigence prouvée |
|---|---|---|---|
| 1 | App TikTok | Profil → ☰ → Settings and privacy → Privacy → activer **Private account** | client non audité : comptes privés seulement |
| 2 | chapote.fr | **Continue with TikTok** → montrer les permissions → **Authorize** → compte « Connected » | Login Kit |
| 3 | chapote.fr | **Post a video** | page de publication |
| 4 | Composer | survoler le pseudo du compte en haut | 1a, pseudo de `creator_info` |
| 5 | Composer | choisir la vidéo : aperçu + durée | 5a aperçu, 1c durée max |
| 6 | Composer | taper un titre | 2a titre modifiable, 5b rien d'imposé |
| 7 | Composer | ouvrir **Who can view this video** (rien de choisi, laisser la liste ouverte 2 s) → **Only me** | 2b options de `privacy_level_options`, pas de valeur par défaut |
| 8 | Composer | survoler **Allow Duet** / **Allow Stitch** grisés, cocher **Allow Comment** | 2c décochés par défaut, grisés si coupés |
| 9 | Composer | activer **Disclose video content** sans rien cocher, garder la souris 2 s sur **Post** (infobulle) | 3a interrupteur éteint par défaut, Post bloqué, texte au survol |
| 10 | Composer | cocher **Your brand** → « Promotional content » | 3a |
| 11 | Composer | cocher **Branded content** → ouvrir la liste : « Only me » grisé ; texte « Paid partnership » + Branded Content Policy | 3b, 4 |
| 12 | Composer | désactiver la divulgation, choisir de nouveau **Only me** | client non audité : SELF_ONLY |
| 13 | Composer | survoler la phrase « By posting, you agree to TikTok's Music Usage Confirmation » | 2, déclaration avant Post |
| 14 | Composer | **Post** → envoi → traitement | 5c envoi après un clic explicite, 5d message de traitement |
| 15 | Composer | attendre **Posted** → **View on my TikTok profile** | 5e suivi du statut |
| 16 | chapote.fr | page TikTok : historique « Posted » | historique |
| 17 | App TikTok / tiktok.com | **même compte** → profil → onglet 🔒 → ouvrir la vidéo, la laisser jouer 5 s | **le plan qui manquait** |

Puis portail TikTok for Developers → Content Posting API → Direct Post → **Reapply**, avec la vidéo et ce texte :

> Private TikTok account (unaudited client). The demo shows every Required UX point, then the published private post
> on the TikTok profile.

## B. Profil, statistiques, vidéos (Sandbox)

1. Portail TikTok → l'app → **Sandbox** : ajouter le compte de test en *target user*, ajouter `user.info.profile`,
   `user.info.stats`, `video.list`.
2. Serveur : `TIKTOK_SANDBOX_CLIENT_KEY` et `TIKTOK_SANDBOX_CLIENT_SECRET` (clés du Sandbox), redéployer. Le bouton
   **Connect a Sandbox account** apparaît sur `chapote.fr/app/tiktok` (superadmins seulement).
3. Filmer : **Connect a Sandbox account** → page TikTok avec les 6 permissions → **Authorize** → le compte (badge
   *Sandbox*) affiche son profil, ses chiffres et ses vidéos récentes ; cliquer sur un titre de vidéo.
4. App de production : ajouter les 3 permissions et joindre cette vidéo à la demande.

Ne pas mettre ces permissions dans `TIKTOK_EXTRA_SCOPES` avant leur validation : la connexion échouerait.
Une fois validées : `TIKTOK_EXTRA_SCOPES=user.info.profile,user.info.stats,video.list`, puis reconnecter les comptes.

## PULL_FROM_URL (envoi des vidéos)

Les guidelines demandent `PULL_FROM_URL` quand la vidéo est déjà sur nos serveurs. Pour l'activer : vérifier le
domaine `chapote.fr` chez TikTok (Manage apps → URL properties, enregistrement DNS TXT), puis
`TIKTOK_PULL_BASE_URL=https://chapote.fr/api/tiktok/media`. Vide = `FILE_UPLOAD`, comme avant. Ne vaut que pour
les publications de chapote.fr (celles de cm restent en `FILE_UPLOAD`).

| Variable | Rôle |
|---|---|
| `TIKTOK_PULL_BASE_URL` | préfixe public des vidéos lues par TikTok (route signée `routers/tiktok_media.py`, servie seulement pendant l'envoi) |
| `TIKTOK_SANDBOX_CLIENT_KEY`, `TIKTOK_SANDBOX_CLIENT_SECRET` | clés de l'app Sandbox ; vides = bouton masqué |
| `TIKTOK_SANDBOX_SCOPES` | permissions en plus pour un compte Sandbox (défaut `user.info.profile,user.info.stats,video.list`) |
| `TIKTOK_EXTRA_SCOPES` | les mêmes, pour tous les comptes, une fois validées par TikTok |

## Photos et carrousels de cm

TikTok ne prend les photos qu'en `PULL_FROM_URL`, depuis un domaine vérifié. cm les sert par ses liens signés
`https://cm.chapote.fr/api/cm/media/…` (JPEG ≤ 1080p, converti à la volée). Pour les ouvrir :

1. TikTok for Developers → app Chapote Publisher → URL properties → ajouter le domaine `chapote.fr` (couvre
   `cm.chapote.fr`) ;
2. copier la signature dans un enregistrement DNS TXT de `chapote.fr`, attendre la propagation, puis **Verify** ;
3. sur le VPS : `TIKTOK_PHOTOS=true` dans `.env`, puis `docker compose -f docker-compose.prod.yml up -d api worker`.
   L'API affiche et accepte les types, le worker fait les envois : les deux doivent relire la variable, et un
   `restart` ne relit pas `.env` (il faut recréer les conteneurs). Les types Image et Carrousel apparaissent alors pour
   TikTok dans Nouvelle publication ; avant, ils sont masqués et refusés à la programmation.

## Régénérer la simulation et la vidéo guide

```bash
(cd app && npm install && npx vite --port 3001) &                  # front de chapote.fr en local
mkdir -p /tmp/demo && ffmpeg -f lavfi -i color=c=0x101828:s=720x1280:d=12 -c:v libvpx-vp9 /tmp/demo/my-video.webm
node docs/tiktok-demo/record.mjs /tmp/demo                          # clips .webm + captures .png + repères
bash docs/tiktok-demo/prepare.sh /tmp/demo                          # copie dans guide/public + durées
cd docs/tiktok-demo/guide && npm install && npx remotion render src/index.ts Guide ../out/guide-demo-tiktok.mp4
```

Même pile Remotion que claude-cloud (4.0.534, police Bricolage Grotesque). Sur un conteneur sans Chrome de
Remotion : `--browser-executable=/opt/pw-browsers/chromium_headless_shell` ; pour `record.mjs` :
`CHROMIUM=/chemin/vers/chrome`.

## Webhooks TikTok

`POST /api/tiktok/webhook` (`api/src/routers/tiktok_webhook.py`), public, signature `TikTok-Signature` vérifiée
(HMAC-SHA256 de `{t}.{corps}` avec le client_secret de l'app qui envoie, production ou Sandbox ; 401 sinon).
- `post.publish.*` : statut de la publication relu tout de suite chez TikTok (la cible cm qui en dépend suit).
- `authorization.removed` : rafraîchissement forcé ; refusé par TikTok = compte « à reconnecter », jetons effacés.

À déclarer dans le portail TikTok (app > Webhooks > Callback URL) : `https://chapote.fr/api/tiktok/webhook`,
**après** les réponses aux demandes en cours (modifier l'app peut créer une révision). Sans URL déclarée, rien ne
change : le relevé régulier des statuts continue comme avant.
