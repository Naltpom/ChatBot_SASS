# Scripts de l'API

À lancer depuis `api/` (`python -m scripts.<nom>`), avec les variables d'environnement de l'API.

## Comptes de test cm (développement)

`python -m scripts.seed_test_accounts` crée (ou remet à zéro) quatre comptes pour essayer cm à plusieurs
(partage, groupes, droits) :

| E-mail | Rôle pensé pour les essais |
|---|---|
| cm-solo@example.com | créateur seul |
| cm-agence@example.com | agence (crée les groupes, invite) |
| cm-monteur@example.com | collaborateur de l'agence |
| cm-client@example.com | client invité sur un groupe |

- Mot de passe commun : `chapote-test` (ou `--password '…'`), aucune double authentification ; l'inscription de l'app
  (nom, âge, conditions) est déjà faite.
- Relancer remet les comptes dans cet état (mot de passe, 2FA coupée, clés d'accès retirées) sans effacer leurs
  comptes connectés, groupes ni publications.
- Refusé en production : le script s'arrête si `ENV` n'est pas `dev` / `development`.
- Adresses en `@example.com` : aucun e-mail n'est réellement distribué.

Pour chapote.fr (chatbot), l'auto-login superadmin de dev reste disponible : `ENV=dev` et `AUTO_LOGIN_ADMIN_DEV=true`
font que `POST /api/auth/dev-login` connecte `ADMIN_EMAIL` sans mot de passe (le front `app/` l'appelle au chargement).
Il n'est jamais actif en production (404).

## Communauté de démonstration Ghost Hands (production comprise)

`python -m scripts.seed_ghosthands_demo` crée quatre comptes de démo (@lena.drums, @marco.keys, @sam.strings,
@jules.beats) avec neuf morceaux publiés (batterie, piano, guitare, violon), des likes, des commentaires et des amitiés,
et ouvre une conversation avec le compte de vérification Apple (`contact+review@chapote.fr`) s'il existe. Sert à la
vérification des stores et aux captures. Idempotent ; `--remove` supprime les comptes et ce qu'ils ont publié.
Adresses en `@example.com`, mot de passe aléatoire non conservé : personne ne peut s'y connecter.
En production : workflow « Script API (VPS) » de l'onglet Actions.

## Autres scripts

- `seed_billing_catalog.py` : catalogue de facturation (voir docs/BILLING_IMPLEMENTATION_SPEC.md).
- `create_cm_assistant.py`, `cm_assistant/` : assistant de cm.
- `music_card_fingerprints.py` : empreintes des cartes de music.
- `cm_media_to_s3.py` : migration des médias des publications de cm vers le bucket S3 (voir docs/STOCKAGE_MEDIAS.md).

## Dernier build publié de Ghost Hands

`python -m scripts.ghosthands_release <android|ios> <build> [version]` : enregistre le build disponible pour tous sur
un store (comme la carte « Builds publiés » de l'admin de music). En production : workflow « Build publié Ghost Hands ».
