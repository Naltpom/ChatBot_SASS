from datetime import datetime

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    ENV: str = "dev"
    # Version déployée (tag git vX.Y.Z, calculé par deploy.sh et passé au build de l'image) ; « dev » en local.
    # Lue par GET /api/version et notée sur chaque avis envoyé (Réglages → Aide et avis).
    APP_VERSION: str = "dev"

    DATABASE_URL: str = "postgresql+asyncpg://chatbot:chatbot_secret@localhost:5433/chatbot_saas"

    # JWT : sessions widget (30 min, scope restreint) et anciens jetons dashboard sans session (24h).
    # Les sessions dashboard (table user_sessions) durent 30 jours glissants : services/auth_sessions.py.
    JWT_SECRET_KEY: str = "change-me-minimum-32-caracteres-en-production"
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440
    WIDGET_SESSION_EXPIRE_MINUTES: int = 30

    # Fernet : chiffre les secrets clients en base (BYOK, secret reCAPTCHA).
    # Vide en dev -> une cle ephemere est generee au demarrage (les secrets
    # stockes deviennent illisibles au restart, acceptable en dev uniquement).
    ENCRYPTION_KEY: str | None = None

    # Cles "managed" : utilisees quand le bot est en api_key_mode=managed
    ANTHROPIC_API_KEY: str | None = None
    OPENAI_API_KEY: str | None = None
    GEMINI_API_KEY: str | None = None

    # true = aucune API IA appelee, reponses simulees (dev / demo)
    MOCK_AI: bool = True

    # --- Outil de prospection commerciale (back-office superadmin) ---
    # API publique gratuite recherche-entreprises (base SIRENE) : aucune cle
    # requise. Sert a trouver des entreprises candidates par secteur/localisation.
    RECHERCHE_ENTREPRISES_URL: str = "https://recherche-entreprises.api.gouv.fr/search"
    PROSPECTING_ENABLED: bool = True
    # Plafonds du crawl d'enrichissement (par prospect) : nombre de pages clés
    # crawlees, redirections suivies par page, et taille lue par page.
    PROSPECT_CRAWL_MAX_PAGES: int = 6
    PROSPECT_CRAWL_MAX_REDIRECTS: int = 4
    PROSPECT_FETCH_MAX_BYTES: int = 300_000
    # Brave Search (decouverte web a la demande : trouver le vrai site d'une
    # entreprise). Cle gratuite ; vide => decouverte web off, repli SIRENE.
    BRAVE_SEARCH_API_KEY: str | None = None
    BRAVE_SEARCH_URL: str = "https://api.search.brave.com/res/v1/web/search"
    # Plafond du nombre de prospects decouverts/scores par appel /discover.
    PROSPECT_DISCOVER_MAX: int = 10
    # Retention RGPD des PII de prospects (cold email B2B) : au-dela, la purge
    # anonymise les donnees personnelles (email/nom/site/enrichissement scrape).
    # Les prospects opt_out=True sont purgeables des la prochaine purge.
    RGPD_PROSPECT_RETENTION_DAYS: int = 365

    # Turnstile par defaut (nos cles)
    TURNSTILE_SITE_KEY: str | None = None
    TURNSTILE_SECRET_KEY: str | None = None
    # Garde anti-robot de POST /api/auth/register selon l'en-tête X-Chapote-App (services/signup_guard.py) :
    # « enforce » refuse, « observe » accepte et note le refus dans le relevé. Le site cm est toujours en enforce.
    SIGNUP_GUARD_MOBILE: str = "observe"     # app mobile (cm-mobile)
    SIGNUP_GUARD_OTHER: str = "observe"      # sans en-tête (chapote.fr) et music
    # Base de géolocalisation IP au format MMDB (pays et ville du relevé d'inscription) ; vide ou absente : pas de géoloc.
    GEOIP_CITY_DB: str = ""
    # Relevés anti-fraude des inscriptions (signup_signals) supprimés passé ce délai.
    SIGNUP_SIGNALS_RETENTION_DAYS: int = 180
    # Alerte aux admins sans copie réussie de la base depuis ce nombre d'heures (services/db_backups.py) ; 0 : pas de
    # surveillance, la copie ne tourne qu'en production.
    DB_BACKUP_MAX_AGE_HOURS: int = 0
    # Boucles de fond (services/schedulers.py) lancées par l'API ; false en production : le worker les fait tourner
    # (src/worker.py), avec CM_WORKER_DISPATCH_CONCURRENCY envois à l'heure simultanés sur une réserve de
    # CM_WORKER_DB_POOL connexions (un envoi n'en tient une qu'entre deux appels aux plateformes).
    SCHEDULERS_IN_API: bool = True
    CM_WORKER_DISPATCH_CONCURRENCY: int = 200
    CM_WORKER_DB_POOL: int = 20

    # --- Demo publique « 1 URL -> chatbot » (page /demo, SANS auth) ---
    # Genere un arbre de demo depuis UNE seule URL. Anti-abus en couches :
    #  - captcha Turnstile (cles TURNSTILE_* ci-dessus ; vides => verification
    #    ignoree, pratique en dev) ;
    #  - limite PAR IP / 24h (fenetre glissante, fail-open) ;
    #  - plafond GLOBAL / 24h (coupe-circuit de depense Gemini, fenetre glissante).
    # Cache DB url->arbre (TTL) : une URL deja vue ne rappelle PAS l'IA. Mettre
    # DEMO_ENABLED=false coupe la fonctionnalite (l'endpoint repond 404).
    DEMO_ENABLED: bool = True
    DEMO_IP_PER_DAY: int = 5          # generations REELLES / IP / 24h (cache hit non compte)
    DEMO_GLOBAL_PER_DAY: int = 300    # plafond global de generations IA / 24h (coupe-circuit cout)
    DEMO_CACHE_TTL_DAYS: int = 14     # au-dela, on regenere (les sites evoluent)
    # Chat IA de la demo (V2) : vraies reponses bornees au contenu scrape. Quotas
    # PAR MESSAGE (le captcha one-shot de la generation d'arbre fait office
    # d'ouverture de session -> pas de captcha par message).
    DEMO_CHAT_IP_PER_DAY: int = 30        # messages IA / IP / 24h
    DEMO_CHAT_GLOBAL_PER_DAY: int = 2000  # plafond global messages IA / 24h (coupe-circuit cout)

    # --- SSO Google (Sign in with Google, flux ID token) ---
    # Client ID OAuth (valeur PUBLIQUE, = audience attendue des tokens Google).
    # Vide => endpoint /api/auth/google désactivé (401) et bouton masqué côté
    # front. Aucun client secret requis pour le flux ID token.
    GOOGLE_CLIENT_ID: str | None = None

    # --- « Se connecter avec Apple » (flux jeton d'identité) ---
    # Audiences acceptées des jetons Apple, séparées par des virgules ou des espaces : identifiants de bundle de
    # l'app iOS. APPLE_WEB_SERVICE_ID : Services ID du site, accepté aussi comme audience ; vide => pas de
    # connexion avec Apple sur le site. Valeurs publiques, servies par /api/cm/public-config.
    APPLE_CLIENT_IDS: str = "fr.chapote.cm"
    APPLE_WEB_SERVICE_ID: str | None = None
    # Clé « Sign in with Apple » de l'équipe (.p8 en PEM, retours à la ligne en « \n » acceptés) : signe le
    # client_secret qui échange le code d'autorisation et révoque les jetons à la suppression du compte, ce
    # qu'Apple exige. Secret. Sans ces trois valeurs, la connexion avec Apple est coupée (503, bouton masqué).
    APPLE_TEAM_ID: str | None = None
    APPLE_KEY_ID: str | None = None
    APPLE_PRIVATE_KEY: str | None = None

    # --- Auto-login admin en dev ---
    # Si actif (et ENV=dev uniquement), /api/auth/dev-login renvoie un token
    # superadmin sans credentials, et le frontend se connecte tout seul.
    AUTO_LOGIN_ADMIN_DEV: bool = False
    ADMIN_EMAIL: str = "admin@kertios.com"
    ADMIN_PASSWORD: str = "Admin123!"

    # --- Fetch d'URLs privées/localhost en DEV uniquement ---
    # ⚠ JAMAIS en production (laissé à False). Si actif, fetch_user_url emprunte
    # une voie de secours qui CONTOURNE l'anti-SSRF (autorise http + IP privées)
    # et réécrit localhost/127.0.0.1 -> host.docker.internal (le conteneur API ne
    # joint pas son propre localhost). Sert UNIQUEMENT à tester l'onboarding/démo
    # contre un WordPress local. Le chemin prod (safe_get_follow) reste intact.
    ALLOW_PRIVATE_FETCH: bool = False

    # --- Module TikTok « Chapote Publisher » (Espace client, /app/tiktok) ---
    # Clés de l'app TikTok (Login Kit + Content Posting API). Clé vide =>
    # module désactivé (503). Le secret ne quitte jamais l'API ; les jetons des
    # comptes connectés vivent chiffrés en base (tiktok_accounts).
    TIKTOK_CLIENT_KEY: str | None = None
    TIKTOK_CLIENT_SECRET: str | None = None
    TIKTOK_REDIRECT_URI: str = "https://chapote.fr/tiktok/callback"
    TIKTOK_API_BASE: str = "https://open.tiktokapis.com"
    # Taille max d'une vidéo envoyée à Chapote (Mo). Plafonnée par la limite
    # TikTok (4 Go) dans tiktok_service.
    TIKTOK_MAX_UPLOAD_MB: int = 1024
    # Fichiers vidéo temporaires (le temps de la publication). JAMAIS sous
    # UPLOAD_DIR, qui est servi publiquement (/uploads).
    TIKTOK_TMP_DIR: str = "/tmp/chapote_tiktok"
    # Jeton de service (Bearer) : la chaîne de production (claude-cloud) publie
    # sans cookie de session, AU NOM de l'utilisateur TIKTOK_SERVICE_USER_EMAIL
    # (mêmes règles de tenant que lui). Ne couvre que la publication (comptes,
    # creator-info, posts) : jamais la connexion ni la déconnexion d'un compte.
    # Vide (l'un ou l'autre) = Bearer refusé (503).
    TIKTOK_SERVICE_TOKEN: str | None = None
    TIKTOK_SERVICE_USER_EMAIL: str | None = None
    # Durée de la couverture importée ajoutée en fin de vidéo (ms). TikTok en tire aussi un aperçu animé d'environ
    # 0,9 s, pris surtout avant l'instant de la couverture (la dernière image) : plus court, il montre la fin de la vidéo.
    CM_TIKTOK_COVER_HOLD_MS: int = 900

    # --- Module YouTube « Chapote Publisher » (Shorts, Espace client /app/youtube) ---
    # Client OAuth Google (type « Application Web ») du projet Google Cloud où
    # l'API YouTube Data v3 est activée. Vide => module désactivé (503). Les
    # jetons des chaînes connectées vivent chiffrés en base (youtube_accounts).
    YOUTUBE_CLIENT_ID: str | None = None
    YOUTUBE_CLIENT_SECRET: str | None = None
    YOUTUBE_REDIRECT_URI: str = "https://chapote.fr/youtube/callback"
    YOUTUBE_API_BASE: str = "https://www.googleapis.com"
    YOUTUBE_OAUTH_BASE: str = "https://oauth2.googleapis.com"
    YOUTUBE_MAX_UPLOAD_MB: int = 1024
    # Fichiers vidéo temporaires. JAMAIS sous UPLOAD_DIR (servi publiquement).
    YOUTUBE_TMP_DIR: str = "/tmp/chapote_youtube"
    # Envois par espace et par 24 h. Google compte les envois à part (« Video
    # uploads per day » : 100 / jour pour tout le projet) ; le quota de 10 000
    # unités ne sert presque qu'aux lectures (constaté dans la console Google).
    YOUTUBE_DAILY_POSTS: int = 50
    # Réponses par mot-clé aux commentaires YouTube, par 24 h pour toute l'instance : une réponse coûte 50 unités
    # du quota de 10 000 par jour, partagé par tout le projet Google.
    YOUTUBE_KEYWORD_DAILY_REPLIES: int = 50
    # Pistes de sous-titres envoyées par jour du quota (minuit, heure du Pacifique) pour toute l'instance : un envoi
    # coûte 400 à 450 unités, 15 en prennent 6 000 sur les 10 000.
    YOUTUBE_CAPTIONS_DAILY_MAX: int = 15
    # cm : publications créées par espace et par 24 h glissantes (garde-fou ; comptées en base).
    CM_DAILY_POSTS: int = 150
    # cm : versions d'un Reel d'essai Instagram (montré d'abord aux non-abonnés), la principale comprise.
    CM_IG_TRIAL_MAX: int = 3
    # « Supprimer les données » d'un compte : copie masquée gardée la durée légale, puis effacée (cm_erased_data).
    CM_ERASED_RETENTION_DAYS: int = 365
    # Âge minimum pour utiliser cm (majorité numérique en France : 15 ans, loi du 7 juillet 2023).
    CM_MIN_AGE: int = 15
    # Version des conditions (CGU, CGV, confidentialité) enregistrée avec l'étape « Vos informations ». La changer ne
    # redemande rien à personne : un nouvel accord se demande en publiant une version « avec accord » (/admin/legal).
    CM_TERMS_VERSION: str = "2026-11"
    # Jeton de service (Bearer) de la chaîne de production (claude-cloud),
    # au nom de YOUTUBE_SERVICE_USER_EMAIL. Publication seulement (chaînes,
    # posts) : jamais la connexion ni la déconnexion d'une chaîne.
    YOUTUBE_SERVICE_TOKEN: str | None = None
    YOUTUBE_SERVICE_USER_EMAIL: str | None = None

    # --- Gestion des réseaux sociaux (cm.chapote.fr) ---
    # URL publique du site (retours OAuth TikTok/YouTube/Instagram, liens des vidéos
    # envoyées à Instagram). Même compte que chapote.fr : le cookie de session est
    # posé sur le domaine parent commun d'APP_URL et MUSIC_URL (chapote.fr).
    CM_URL: str = "http://localhost:3003"
    # Jeton Bearer de la routine Claude (claude-cloud), au nom de CM_SERVICE_USER_EMAIL :
    # publications, planning, publications Instagram « gérées par la routine », statistiques.
    CM_SERVICE_TOKEN: str | None = None
    CM_SERVICE_USER_EMAIL: str | None = None
    # Nom du client noté sur ce que le jeton de service écrit (étiquettes des commentaires : source « ai »).
    CM_SERVICE_CLIENT: str = "routine"

    # --- Suivi d'audience de cm (GET /api/cm/admin/analytics, cm/apps/admin/analytics/service.py, docs/ANALYTICS.md) ---
    # Toutes optionnelles : une source sans sa variable répond « indisponible : non configuré ».
    # PostHog : hôte de l'API (région UE par défaut).
    POSTHOG_HOST: str = "https://eu.posthog.com"
    # PostHog : numéro du projet (Settings > Project > Project ID).
    POSTHOG_PROJECT_ID: str | None = None
    # PostHog : clé personnelle (Personal API key), portée « query:read » seulement.
    POSTHOG_PERSONAL_API_KEY: str | None = None
    # Microsoft Clarity : jeton de l'API Data Export (Settings > Data Export ; 10 appels par jour au plus).
    CLARITY_EXPORT_TOKEN: str | None = None
    # Clé Google (API Chrome UX Report et PageSpeed Insights activées).
    GOOGLE_API_KEY: str | None = None
    # Search Console : propriété lue (les pages sont filtrées sur ANALYTICS_SITE_URL).
    GSC_SITE_URL: str = "sc-domain:chapote.fr"
    # Search Console : chemin d'un JSON de compte de service Google (dev).
    GSC_SERVICE_ACCOUNT_FILE: str | None = None
    # Search Console : le même JSON en base64 (base64 -w0 cle.json), pour le serveur.
    GSC_SERVICE_ACCOUNT_JSON: str | None = None
    # Site mesuré (origine CrUX, pages PageSpeed, filtre Search Console).
    ANALYTICS_SITE_URL: str = "https://cm.chapote.fr"
    # Clé partagée nginx de cm <-> API : vraie IP du visiteur (X-Cm-Client-IP).
    CM_PROXY_KEY: str | None = None
    # Lancement de cm (site et app mobile), lu à chaque requête : changer le .env + redémarrer l'API suffit,
    # sans rebuild du site ni nouvelle version de l'app (cm/core/launch.py, docs/CM.md « Lancement »).
    # CM_APP_AVAILABLE faux = bêta privée : inscription et connexion marchent, mais un compte qui n'a pas
    # l'accès arrive sur la liste d'attente (formulaire bêta). Vrai par défaut : rien ne change sans le .env.
    CM_APP_AVAILABLE: bool = True
    # Ouverture programmée (« 2026-12-15T09:00 », heure de Paris) : cm s'ouvre seul à cette heure-là, même si
    # CM_APP_AVAILABLE est faux. Vide = pas d'ouverture programmée.
    CM_APP_OPEN_AT: str = ""
    # Numéro de la première place de la liste d'attente (les suivantes : +1 dans l'ordre d'inscription).
    CM_WAITLIST_START: int = 478
    # Le nombre d'inscrits (vrai chiffre) n'est affiché sur l'accueil qu'à partir de ce seuil.
    CM_WAITLIST_SHOW_MIN: int = 20
    # Maintenance : page « Maintenance en cours » pour tous, sauf le staff (superadmins, CM_ACCESS_EMAILS) et
    # le jeton de la routine. Les publications programmées continuent de partir (tâche de fond).
    CM_APP_MAINTENANCE: bool = False
    # Fin prévue de la maintenance, affichée (« 2026-12-05T18:00 », heure de Paris). Vide = « bientôt ».
    CM_APP_MAINTENANCE_FIN: str = ""
    # Adresses qui ont toujours l'accès, même en maintenance (équipe, vérificateurs Meta / Google / TikTok),
    # séparées par des virgules.
    CM_ACCESS_EMAILS: str = ""
    # Propriétaire de la plateforme : admin de chaque app (chapote.fr, cm, music, emails et les futures) une fois
    # l'adresse confirmée (services/memberships.py ; en plus de users.is_platform_owner).
    PLATFORM_OWNER_EMAIL: str = "nathan.provost78990@gmail.com"
    # Lien d'inscription au test fermé Google Play (Play Console > Test fermé > « Rejoindre sur le Web »),
    # montré aux bêta-testeurs Android acceptés. Vide = « le lien arrive par e-mail ».
    CM_PLAY_TEST_URL: str = ""
    # Vidéos programmées : gardées jusqu'à leur publication. PRIVÉ (volume Docker),
    # servi seulement à Instagram par un lien signé et temporaire.
    CM_MEDIA_DIR: str = "/app/cm_media"
    CM_MEDIA_MAX_GB: int = 50
    # Fichiers joints des user stories (/admin/user-stories, CM_MEDIA_DIR/user_stories) : leur propre réserve (Mo),
    # séparée de celle des vidéos programmées.
    CM_STORY_MEDIA_MAX_MB: int = 1024
    # Images, GIF et vidéos des nouveautés (/admin/nouveautes, CM_MEDIA_DIR/changelog) : place totale et taille d'un
    # fichier (Mo).
    CM_NEWS_MEDIA_MAX_MB: int = 2048
    CM_NEWS_FILE_MAX_MB: int = 100
    CM_MAX_UPLOAD_MB: int = 1024
    # Parcours d'inscription cachés (docs/CM.md « Parcours d'inscription ») : temps laissé pour finaliser
    # l'inscription une fois la vidéo programmée (minutes), et place totale de la zone temporaire des comptes
    # provisoires (Go, sous CM_MEDIA_DIR/parcours : privé, jamais servi).
    CM_JOURNEY_WINDOW_MINUTES: int = 15
    CM_TEMP_POOL_GB: int = 10
    # Magasin des médias des publications (services/cm_media_store.py) : « local » range les objets sous
    # CM_MEDIA_DIR/objects, « s3 » dans le bucket privé S3_BUCKET_MEDIA. Le quota de chaque tiroir se règle en base.
    CM_MEDIA_STORE: str = "local"
    S3_ENDPOINT: str = ""
    S3_REGION: str = ""
    S3_BUCKET_MEDIA: str = ""
    S3_MEDIA_ACCESS_KEY_ID: str = ""
    S3_MEDIA_SECRET_ACCESS_KEY: str = ""
    # Liens de média relayés par l'API au lieu d'un lien S3 présigné (si une plateforme refuse l'hôte S3).
    CM_MEDIA_PROXY: bool = False
    # Plafond de tout le magasin (Go), garde-fou de coût ; 0 = sans plafond.
    CM_MEDIA_GLOBAL_MAX_GB: int = 0
    # Envoi direct du client vers le bucket (multipart présigné) : seulement avec CM_MEDIA_STORE=s3, une fois la règle
    # CORS du bucket posée ; éteint, les clients envoient par l'API. Taille maximale d'un envoi direct (Mo).
    CM_DIRECT_UPLOAD: bool = False
    CM_DIRECT_MAX_UPLOAD_MB: int = 262144
    # Relevé des statistiques de chaque compte (heures).
    CM_STATS_EVERY_HOURS: int = 1
    # Autorisations TikTok supplémentaires, à poser SEULEMENT une fois validées par
    # TikTok (sinon la connexion échoue) : « user.info.stats,video.list ».
    TIKTOK_EXTRA_SCOPES: str = ""
    # App Sandbox TikTok (portail développeur > Sandbox) : clés DISTINCTES de l'app de production. Sert à
    # tester et filmer, avec les comptes « target users » du Sandbox, les autorisations pas encore validées
    # (TIKTOK_SANDBOX_SCOPES en plus de celles de publication). Vide = bouton Sandbox masqué. Un compte
    # connecté par le Sandbox garde ses clés (rafraîchissement, révocation) : les autres comptes ne changent pas.
    TIKTOK_SANDBOX_CLIENT_KEY: str | None = None
    TIKTOK_SANDBOX_CLIENT_SECRET: str | None = None
    TIKTOK_SANDBOX_SCOPES: str = "user.info.profile,user.info.stats,video.list"
    # Envoi PULL_FROM_URL (Content Sharing Guidelines : une vidéo déjà sur nos serveurs ne part pas en
    # FILE_UPLOAD) : préfixe public des vidéos, ex. https://chapote.fr/api/tiktok/media. Le domaine (ou ce
    # préfixe) doit être vérifié chez TikTok (Manage apps > URL properties). Vide = FILE_UPLOAD, comme avant.
    TIKTOK_PULL_BASE_URL: str = ""
    # Photos et carrousels TikTok (cm) : TikTok télécharge les images sur les liens signés de CM_URL
    # (PULL_FROM_URL seulement). À activer une fois le domaine de CM_URL vérifié chez TikTok (URL properties),
    # sinon TikTok refuse chaque envoi (url_ownership_unverified).
    TIKTOK_PHOTOS: bool = False
    # Retour OAuth DIRECT sur cm.chapote.fr (ex. https://cm.chapote.fr/tiktok/callback), à poser
    # seulement si l'URI est déclarée chez TikTok / Google. Vide = la connexion lancée depuis cm
    # revient par l'URI déjà déclarée (chapote.fr/…/callback), dont la page renvoie vers cm.
    # --- Assistant Chapote CM, mode « mes données » (docs/CM_MCP.md) ---
    # Désactivé par défaut. Il faut les trois : drapeau, clé de signature des jetons assistant
    # (dédiée, jamais JWT_SECRET_KEY) et clé publique du bot assistant sur chapote.fr.
    CM_MCP_ENABLED: bool = False
    CM_ASSISTANT_TOKEN_KEY: str | None = None
    CM_ASSISTANT_BOT_KEY: str | None = None
    # Version de la politique IA : la changer fait repasser les accords « à revoir ».
    CM_AI_POLICY_VERSION: str = "2026-11"
    # Plateformes dont les données peuvent partir vers l'IA (toutes par défaut).
    CM_MCP_PLATFORMS: str = "tiktok,youtube,instagram"
    # Conservation des conversations « mes données » sur chapote.fr (jours).
    CM_ASSISTANT_RETENTION_DAYS: int = 30
    TIKTOK_CM_REDIRECT_URI: str = ""
    YOUTUBE_CM_REDIRECT_URI: str = ""
    # --- MCP utilisateur de cm ({CM_URL}/mcp, docs/CM_MCP_UTILISATEUR.md) : interrupteur en base, Administration ---
    # Hôtes https permis pour les retours OAuth des clients IA, hôte exact (la boucle locale est toujours permise) :
    # Claude, ChatGPT, Perplexity, Mistral, VS Code, Cursor.
    CM_USER_MCP_REDIRECT_HOSTS: str = (
        "claude.ai,claude.com,chatgpt.com,www.perplexity.ai,enterprise.perplexity.ai,callback.mistral.ai,"
        "vscode.dev,insiders.vscode.dev,www.cursor.com"
    )
    # Retours OAuth en schéma privé d'une app native, URI exactes (Cursor).
    CM_USER_MCP_REDIRECT_URIS: str = "cursor://anysphere.cursor-mcp/oauth/callback"

    # --- Bibliothèque Google Drive de cm (robot = compte de service Google) ---
    # Clé JSON du compte de service, encodée en base64 (base64 -w0 cle.json). Vide = bibliothèque
    # désactivée. Le robot ne voit que les dossiers que les utilisateurs lui partagent.
    GDRIVE_SA_KEY_B64: str | None = None
    # Relecture des dossiers reliés (minutes).
    GDRIVE_SCAN_MINUTES: int = 5
    GDRIVE_API_BASE: str = "https://www.googleapis.com"
    GDRIVE_TOKEN_URL: str = "https://oauth2.googleapis.com/token"
    # Archivage des publications (cm_archive) quand le robot ne peut pas déposer de fichiers : connexion
    # Google de l'utilisateur, droit « drive.file » seulement, client OAuth d'un projet séparé de YouTube.
    GOOGLE_DRIVE_CLIENT_ID: str | None = None       # noms recommandés
    GOOGLE_DRIVE_CLIENT_SECRET: str | None = None
    GDRIVE_OAUTH_CLIENT_ID: str | None = None       # anciens noms, toujours lus
    GDRIVE_OAUTH_CLIENT_SECRET: str | None = None
    GDRIVE_OAUTH_REDIRECT_URI: str = ""            # défaut : {CM_URL}/drive/callback
    GDRIVE_ARCHIVE_ROOT_NAME: str = "cm.chapote.fr"

    # --- Instagram (API Instagram avec connexion Instagram, Meta) ---
    # Vides = connexion officielle désactivée (comptes « gérés par la routine » seulement).
    # Permissions demandées en plus (vides tant que Meta ne les a pas validées) :
    # instagram_business_manage_comments, instagram_business_manage_messages.
    INSTAGRAM_EXTRA_SCOPES: str = ""
    # Google : https://www.googleapis.com/auth/youtube.force-ssl (répondre / modérer les commentaires).
    YOUTUBE_EXTRA_SCOPES: str = ""
    # « force_ssl » une fois youtube.force-ssl validé par Google : demandé seul à la connexion (commentaires
    # compris) ; les chaînes connectées avant voient « Activer » (reconnexion). Vide = upload + readonly.
    YOUTUBE_SCOPE_MODE: str = ""
    # Lecture des commentaires YouTube (scope readonly déjà accordé) : activée après la vérification Google.
    YOUTUBE_COMMENTS_ENABLED: bool = False
    INSTAGRAM_CLIENT_ID: str | None = None
    INSTAGRAM_CLIENT_SECRET: str | None = None
    INSTAGRAM_REDIRECT_URI: str = "https://cm.chapote.fr/instagram/callback"
    INSTAGRAM_AUTHORIZE_URL: str = "https://www.instagram.com/oauth/authorize"
    INSTAGRAM_OAUTH_BASE: str = "https://api.instagram.com"
    INSTAGRAM_GRAPH_BASE: str = "https://graph.instagram.com"
    INSTAGRAM_API_VERSION: str = "v27.0"
    # Accès « Advanced » validé par Meta (App Review) : tout compte professionnel peut se connecter.
    # Faux = phase de test : seuls les comptes ayant un rôle sur l'app (testeurs Instagram) ont accès.
    INSTAGRAM_APP_REVIEWED: bool = False
    # Webhooks Meta (messages privés en direct) : jeton choisi librement, recopié dans le tableau de bord
    # Meta (Webhooks > Instagram > URL de rappel https://cm.chapote.fr/api/cm/instagram/webhook).
    INSTAGRAM_WEBHOOK_VERIFY_TOKEN: str | None = None

    # --- Threads (API Threads, app Meta « Chapote Publisher ») ---
    # ID et clé secrète de l'app THREADS (différents de l'app Meta : Cas d'utilisation → Accéder à l'API Threads
    # → Paramètres). Vides = connexion Threads désactivée. La clé signe aussi les rappels de désautorisation /
    # suppression des données (https://cm.chapote.fr/api/cm/threads/deauthorize et …/data-deletion).
    THREADS_APP_ID: str | None = None
    THREADS_APP_SECRET: str | None = None
    THREADS_REDIRECT_URI: str = "https://cm.chapote.fr/threads/callback"
    # Doc Meta (get-access-tokens-and-permissions) : threads.com/oauth/authorize, API graph.threads.com/v1.0.
    THREADS_AUTHORIZE_URL: str = "https://threads.com/oauth/authorize"
    THREADS_GRAPH_BASE: str = "https://graph.threads.com"
    THREADS_API_VERSION: str = "v1.0"
    # Accès avancé validé par Meta : faux = seuls les testeurs Threads de l'app peuvent se connecter.
    THREADS_APP_REVIEWED: bool = False

    # --- Pages Facebook (Facebook Login for Business, même app Meta) ---
    # ID et clé secrète de l'app Meta (Paramètres de l'app → Général). La clé signe les rappels
    # https://cm.chapote.fr/api/cm/facebook/deauthorize et …/data-deletion, et les webhooks Messenger.
    META_APP_ID: str | None = None
    META_APP_SECRET: str | None = None
    # Configuration Facebook Login for Business (créée dans l'app, type « jeton d'accès utilisateur ») : elle porte
    # les permissions ; le dialogue ne reçoit pas de `scope`. Vide = connexion Facebook désactivée.
    FB_LOGIN_CONFIG_ID: str | None = None
    FACEBOOK_REDIRECT_URI: str = "https://cm.chapote.fr/facebook/callback"
    FACEBOOK_DIALOG_BASE: str = "https://www.facebook.com"
    FACEBOOK_GRAPH_BASE: str = "https://graph.facebook.com"
    FACEBOOK_VIDEO_BASE: str = "https://graph-video.facebook.com"
    # Dernière version de l'API Graph (changelog Meta : v27.0, 4 novembre 2026).
    FACEBOOK_API_VERSION: str = "v27.0"
    FACEBOOK_APP_REVIEWED: bool = False
    # Webhook Messenger (messages des Pages) : jeton libre, recopié dans Meta (Webhooks > Page > URL de rappel
    # https://cm.chapote.fr/api/cm/facebook/webhook).
    FACEBOOK_WEBHOOK_VERIFY_TOKEN: str | None = None

    # --- Twitch (app « Confidential » de dev.twitch.tv, lecture des clips et des streams pour Clip Maker) ---
    # Vides = connexion Twitch désactivée. L'URI de retour doit être déclarée telle quelle dans l'app Twitch.
    TWITCH_CLIENT_ID: str | None = None
    TWITCH_CLIENT_SECRET: str | None = None
    TWITCH_REDIRECT_URI: str = "https://cm.chapote.fr/twitch/callback"

    # --- LinkedIn (app de developer.linkedin.com : « Sign In with LinkedIn using OpenID Connect » et « Share on
    # LinkedIn ») --- Vides = LinkedIn non proposé. L'URI de retour doit être déclarée telle quelle dans l'app.
    LINKEDIN_CLIENT_ID: str | None = None
    LINKEDIN_CLIENT_SECRET: str | None = None
    LINKEDIN_REDIRECT_URI: str = "https://cm.chapote.fr/linkedin/callback"
    # En-tête Linkedin-Version (AAAAMM) des API versionnées : chaque version est tenue au moins un an.
    LINKEDIN_API_VERSION: str = "202611"

    # --- Notifications du navigateur (Web Push) sur cm.chapote.fr ---
    # Paire de clés VAPID (base64url : clé publique P-256 non compressée, clé privée brute de 32 octets),
    # générée une fois : `python -m src.services.web_push`. Vides = Web Push désactivé (la cloche marche quand même).
    WEB_PUSH_VAPID_PUBLIC_KEY: str = ""
    WEB_PUSH_VAPID_PRIVATE_KEY: str = ""
    # Contact donné aux services de notification (Google, Mozilla, Apple) : « mailto:… ».
    WEB_PUSH_CONTACT: str = ""

    # --- Boîtes mail pour Claude (emails.chapote.fr) ---
    # Serveur MCP distant (connecteur personnalisé claude.ai) + interface d'administration,
    # réservés au superadmin (2FA obligatoire en prod). Désactivé par défaut : routes en 404.
    EMAILS_ENABLED: bool = False
    # URL publique : identifiant de la ressource MCP ({EMAILS_URL}/mcp), émetteur OAuth,
    # origine WebAuthn supplémentaire (passkeys de chapote.fr valables sur le sous-domaine).
    EMAILS_URL: str = "http://localhost:3004"
    # Clé partagée nginx d'emails <-> API : vraie IP du visiteur (X-Emails-Client-IP).
    EMAILS_PROXY_KEY: str | None = None
    # Clé Fernet DÉDIÉE aux mots de passe des boîtes (jamais ENCRYPTION_KEY) : une fuite de
    # l'une ne donne pas l'autre. Obligatoire en prod si EMAILS_ENABLED. Vide en dev = clé
    # éphémère (mots de passe illisibles au redémarrage).
    MAILBOX_ENCRYPTION_KEY: str | None = None
    # Hôtes autorisés pour les redirect_uri des clients OAuth (inscription dynamique) : seul
    # Claude par défaut. Un client inconnu ne peut donc pas se faire envoyer un code.
    EMAILS_OAUTH_REDIRECT_HOSTS: str = "claude.ai,claude.com"
    # Délais réseau IMAP / SMTP (secondes) : une boîte lente ne bloque pas l'appel MCP.
    EMAILS_IMAP_TIMEOUT: int = 20

    APP_URL: str = "http://localhost:3001"
    API_URL: str = "http://localhost:8001"

    # --- Boutique de partitions (music.chapote.fr) ---
    # URL publique du site (liens des e-mails, retour de Stripe Checkout).
    MUSIC_URL: str = "http://localhost:3002"
    # Jeton Bearer de l'envoi des partitions par la chaîne de production
    # (POST /api/music/ingest). Vide = envoi refusé (503).
    MUSIC_INGEST_TOKEN: str | None = None
    # Secret de signature du webhook Stripe DÉDIÉ à la boutique (endpoint
    # /api/music/stripe/webhook, distinct de celui de l'abonnement Chapote).
    STRIPE_MUSIC_WEBHOOK_SECRET: str | None = None
    # --- App Ghost Hands (Android, iOS) : /api/music/app ---
    GHOSTHANDS_ANDROID_PACKAGE: str = "fr.chapote.ghosthands"
    # Abonnement Google Play « joueur » de l'app (tout jouer, sans les outils) ; vide = pas de mur de paiement sur
    # les partitions de la communauté.
    GHOSTHANDS_PLAYER_PRODUCT: str = "ghosthands_player"
    # App iOS : identifiant de bundle et Apple ID de l'app dans App Store Connect (valeurs publiques). Les abonnements
    # App Store « joueur » sont ceux dont l'identifiant commence par `<bundle>.player.`.
    GHOSTHANDS_IOS_BUNDLE: str = "fr.chapote.ghosthands"
    GHOSTHANDS_IOS_APP_ID: int = 6847712422
    # Clé d'achat intégré (.p8, contenu PEM ou chemin d'un fichier) et son identifiant, créés dans App Store Connect
    # (Utilisateurs et accès > Intégrations > Achat intégré) : signent les offres promotionnelles. Vides = pas d'offre
    # personnelle sur iOS.
    GHOSTHANDS_IOS_OFFER_KEY_ID: str | None = None
    GHOSTHANDS_IOS_OFFER_PRIVATE_KEY: str | None = None
    # Comptes à mot de passe créés à partir de cette date : adresse prouvée exigée à la connexion de l'app. Les plus
    # anciens ont pu s'inscrire sur le site, où la vérification n'est pas bloquante.
    GHOSTHANDS_PROVEN_EMAIL_FROM: datetime = datetime(2026, 12, 22)
    # Pubs récompensées réelles (app publique). Faux pendant la bêta : l'app montre les pubs de test de Google, qui
    # n'envoient pas de rappel signé, et l'API crédite la récompense sur la parole du téléphone (quota inchangé).
    GHOSTHANDS_ADS_LIVE: bool = False
    # Blocs AdMob récompensés de l'app (publics) : les clés de signature de Google sont communes à tous les éditeurs, un
    # rappel d'un autre bloc est donc signé lui aussi.
    GHOSTHANDS_REWARD_AD_UNITS: tuple[str, ...] = ("4543756256", "9478865656", "3039102896", "2739719998")
    # Pubs natives du fil de la communauté pour les comptes sans abonnement : la première après FIRST cartes, puis une
    # toutes les EVERY cartes (0 = aucune). Blocs « natif avancé » d'AdMob (publics) ; vides = blocs de test de Google.
    GHOSTHANDS_FEED_AD_FIRST: int = 3
    GHOSTHANDS_FEED_AD_EVERY: int = 8
    GHOSTHANDS_FEED_AD_UNIT_ANDROID: str = "ca-app-pub-9475470822149471/4723206303"
    GHOSTHANDS_FEED_AD_UNIT_IOS: str = "ca-app-pub-9475470822149471/5607903400"
    # Service interne de lecture des partitions (omr/, photos et PDF -> notes).
    GHOSTHANDS_OMR_URL: str = "http://omr:8000"
    # Clé JSON du compte de service Google Play (contenu, ou chemin d'un fichier) : vérifie les abonnements.
    GOOGLE_PLAY_SERVICE_ACCOUNT_JSON: str | None = None
    # Jeton secret de l'URL de push Pub/Sub des notifications Google Play (?token=). Vide = notifications refusées.
    GOOGLE_PLAY_RTDN_TOKEN: str | None = None
    # Groupe Google (Cloud Identity) des testeurs Android de la bêta, mis comme liste de testeurs dans la Play Console.
    # Le compte de service Google Play y ajoute chaque inscrit (rôle « Administrateur de groupes »). Vide : désactivé.
    # Piste Play des testeurs Android : "internal" (liste d'e-mails tenue à la main) ou "alpha" (test fermé ouvert au
    # groupe public GH_BETA_GROUP, que chaque inscrit rejoint lui-même).
    GH_PLAY_TRACK: str = "alpha"
    GH_BETA_GROUP: str = "ghosthands-beta@googlegroups.com"
    # False : plus d'étape « rejoindre le groupe » (inutile si GH_BETA_TESTERS_GROUP, rempli par l'API, en est membre).
    GH_BETA_JOIN_STEP: bool = True
    GH_BETA_TESTERS_GROUP: str = "beta-android@chapote.fr"
    # Créateur offert sans fin à la première connexion à l'app, avec ou sans inscription à la bêta. False : les nouveaux
    # comptes commencent en Gratuit, les forfaits déjà offerts restent. Exception : le compte de démo d'Apple, qui doit
    # pouvoir essayer l'offre gratuite puis un achat.
    GH_CREATOR_FOR_ALL: bool = True
    # Catalogue de l'app sur iPhone réduit au domaine public (déclaré à Apple) ; à couper avec une licence des autres.
    GH_IOS_PUBLIC_DOMAIN_ONLY: bool = True
    GH_CREATOR_EXCEPT: tuple[str, ...] = ("contact+review@chapote.fr",)
    # Fichiers des partitions (PDF complets, aperçus) : PRIVÉS, jamais sous
    # UPLOAD_DIR (servi publiquement). Volume Docker en production.
    MUSIC_DIR: str = "/app/music_files"
    # Durée de validité des liens de téléchargement après paiement (jours).
    MUSIC_DOWNLOAD_DAYS: int = 365
    # Adaptive Pricing de Stripe (prix payé dans la devise de l'acheteur, reçu en euros).
    MUSIC_ADAPTIVE_PRICING: bool = True
    # Abonnement (test A/B) : part des liens « SHEET » qui le proposent, et PDF téléchargeables pendant l'essai.
    MUSIC_SUB_AB_SHARE: float = 0.5
    # Mots-clés de cm (liens suivis par personne, cm_keywords.tracked_message) : la boutique n'a qu'un propriétaire.
    # Seules les règles du tiroir personnel d'un super-admin (ceux qui gèrent la boutique) et des organisations
    # listées ici (ids séparés par des virgules) déclarent leurs codes dans music_track_links ; les autres tiroirs
    # envoient le lien tel quel.
    MUSIC_CM_ORG_IDS: str = ""
    MUSIC_TRIAL_DOWNLOADS: int = 3
    # Expéditeur et adresse de réponse des e-mails de la boutique (alias de contact@).
    MUSIC_EMAIL_FROM: str = "Ghost Hands Sheets <music@chapote.fr>"
    MUSIC_REPLY_TO: str = "music@chapote.fr"
    # Domaine du cookie de session, partagé par les sous-domaines (chapote.fr ->
    # chapote.fr, music.chapote.fr…). Vide = en production, domaine parent commun
    # d'APP_URL et MUSIC_URL ; en dev, cookie limité à l'hôte.
    AUTH_COOKIE_DOMAIN: str | None = None

    # Uploads (images avatar/lanceur) — volume Docker
    UPLOAD_DIR: str = "/app/uploads"
    MAX_UPLOAD_BYTES: int = 1_000_000  # 1 Mo

    # Redis : backend partage des rate-limiters (prerequis multi-worker).
    # Vide = limiteurs en memoire process -> 1 seul worker uvicorn obligatoire.
    REDIS_URL: str | None = None

    # --- Embeddings locaux (RAG base de connaissances) ---
    # Modele fastembed ONNX (CPU), multilingue, 384 dims = vector(384) en base.
    # NB : intfloat/multilingual-e5-small (choix initial) n'est PAS dans le
    # registre fastembed 0.8 -> fallback MiniLM multilingue 384 dims (verifie
    # via TextEmbedding.list_supported_models()). Changer de modele = changer
    # de dimension potentielle : verifier vector(384) ET re-ingerer les sources.
    # Cache hors de /app : zero interaction avec le watcher --reload.
    FASTEMBED_CACHE_PATH: str = "/var/cache/fastembed"
    EMBEDDINGS_MODEL: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"

    # --- SMTP (notification email des leads). SMTP_HOST absent => fallback
    # log, l'envoi n'est jamais bloquant. Noms prefixes SMTP_ (le piege
    # $USER/$PASSWORD sous Linux est ainsi evite).
    SMTP_HOST: str | None = None
    SMTP_PORT: int = 587
    SMTP_USER: str | None = None
    SMTP_PASSWORD: str | None = None
    SMTP_FROM: str | None = None

    # --- Stripe / facturation modulaire (spec §6.1) ---
    # billing_enabled() = bool(SECRET && WEBHOOK). Les price IDs vivent dans la
    # table `billing_products` (catalogue seedé), pas en .env. Clés absentes => billing désactivé =>
    # resolver ALL_UNLOCKED (invariant D0 : app 100 % gratuite, 0 gating).
    STRIPE_SECRET_KEY: str | None = None
    STRIPE_WEBHOOK_SECRET: str | None = None
    # MOCK_BILLING (spec §2.3) : stripe_service n'émet AUCUN appel sortant
    # (URLs locales, entitlement appliqué directement) => e2e sans Stripe.
    # Interdit en production (validate_production) => défaut FALSE (sûr en prod :
    # un déploiement sans var MOCK_BILLING démarre normalement). Dev/CI/tests le
    # passent explicitement à True quand ils veulent mocker Stripe.
    MOCK_BILLING: bool = False
    # Axe IA métré (Stripe Billing Meters) : la feature est « mise en place » par
    # défaut (True). Reste INOFFENSIVE sans billing : metering_enabled() ANDe
    # billing_enabled(), donc clés Stripe absentes => métrage INERTE (overage
    # dormant, comportement strictement identique à aujourd'hui, invariant D0).
    BILLING_METERING_ENABLED: bool = True
    # Enforcement actif par défaut (env-overridable). SÛR : l'enforcement est un
    # no-op tant que le billing est OFF — billing_enabled()==False => resolve()
    # renvoie ALL_UNLOCKED => chaque gate() passe (invariant D0, app 100 %
    # gratuite). Default-ON ne mord donc QUE quand le billing est réellement
    # activé (clés Stripe présentes). Mettre BILLING_ENFORCE=false pour repasser
    # en mode observe (gating log-only, R1).
    BILLING_ENFORCE: bool = True

    # Garde-fous widget
    MAX_MESSAGE_CHARS: int = 4000
    MAX_HISTORY_MESSAGES: int = 20          # historique max envoye au modele
    RATE_SESSION_MESSAGES: int = 20         # messages par session...
    RATE_SESSION_WINDOW_SECONDS: int = 600  # ...par fenetre de 10 min
    RATE_IP_REQUESTS: int = 100             # anti-flood IP...
    RATE_IP_WINDOW_SECONDS: int = 60        # ...par minute
    # Aperçu owner (preview_token) : plafond de tours IA par conversation d'aperçu
    # (les appels modèle ne sont ni comptés ni facturés -> borne anti-abus).
    PREVIEW_MAX_AI_TURNS: int = 20

    # --- 2FA (TOTP authenticator + WebAuthn / passkeys) ---
    # Émetteur affiché dans l'app authenticator + RP name WebAuthn.
    TWOFA_ISSUER: str = "Chapote"
    # Obligatoire pour les superadmins (staff) : en PROD, un superadmin sans 2FA
    # configurée se voit refuser l'accès aux routes /api/admin/* (HTTP 403 avec
    # le code `twofa_setup_required`). Recommandée mais optionnelle pour les
    # autres utilisateurs. Désactivable via env si besoin.
    TWOFA_ENFORCE_ADMIN: bool = True
    # Relying Party WebAuthn. Par défaut dérivés de APP_URL (host = RP ID,
    # origin = APP_URL sans slash final). Surchargeable en prod multi-domaine.
    WEBAUTHN_RP_ID: str | None = None
    WEBAUTHN_RP_NAME: str = "Chapote"

    @property
    def webauthn_rp_id(self) -> str:
        if self.WEBAUTHN_RP_ID:
            return self.WEBAUTHN_RP_ID
        from urllib.parse import urlparse
        return urlparse(self.APP_URL).hostname or "localhost"

    @property
    def webauthn_origin(self) -> str:
        return self.APP_URL.rstrip("/")

    @property
    def webauthn_origins(self) -> list[str]:
        origins = [self.webauthn_origin]
        if self.CM_URL and self.CM_URL.rstrip("/") not in origins:
            origins.append(self.CM_URL.rstrip("/"))
        if self.EMAILS_ENABLED and self.EMAILS_URL:
            origins.append(self.EMAILS_URL.rstrip("/"))
        # music.chapote.fr : re-vérification d'un superadmin (step-up) par clé d'accès sur la boutique.
        if self.MUSIC_URL and self.MUSIC_URL.rstrip("/") not in origins:
            origins.append(self.MUSIC_URL.rstrip("/"))
        return origins

    @property
    def emails_resource(self) -> str:
        """Identifiant canonique de la ressource MCP (RFC 8707 / RFC 9728)."""
        return f"{self.EMAILS_URL.rstrip('/')}/mcp"

    @property
    def cm_user_mcp_resource(self) -> str:
        """Ressource du MCP utilisateur de cm (RFC 8707 / RFC 9728)."""
        return f"{self.CM_URL.rstrip('/')}/mcp"

    @property
    def cookie_domain(self) -> str | None:
        """Domaine du cookie de session. Explicite (AUTH_COOKIE_DOMAIN) ou, en
        production, suffixe commun des hôtes d'APP_URL et MUSIC_URL (au moins
        deux labels : « chapote.fr »). None = cookie limité à l'hôte (dev)."""
        if self.AUTH_COOKIE_DOMAIN:
            return self.AUTH_COOKIE_DOMAIN.lstrip(".")
        if not self.is_production:
            return None
        from urllib.parse import urlparse
        hosts = [(urlparse(u).hostname or "").split(".") for u in (self.APP_URL, self.MUSIC_URL)]
        common: list[str] = []
        for a, b in zip(reversed(hosts[0]), reversed(hosts[1])):
            if a != b or not a:
                break
            common.insert(0, a)
        return ".".join(common) if len(common) >= 2 else None

    @property
    def is_production(self) -> bool:
        return self.ENV.lower() not in ("dev", "development")

    @property
    def demo_active(self) -> bool:
        if not self.DEMO_ENABLED:
            return False
        if self.is_production and not self.TURNSTILE_SECRET_KEY:
            return False
        return True

    def validate_production(self) -> None:
        """Garde-fous : refuse de demarrer en prod avec des secrets par defaut
        (JWT forgeables) ou sans cle de chiffrement (secrets BYOK perdus)."""
        if not self.is_production:
            return
        if self.JWT_SECRET_KEY == "change-me-minimum-32-caracteres-en-production" or not self.ENCRYPTION_KEY:
            raise RuntimeError(
                "JWT_SECRET_KEY/ENCRYPTION_KEY doivent être définies en production "
                "(secret JWT par défaut ou clé de chiffrement absente)"
            )
        if len(self.JWT_SECRET_KEY) < 32:
            raise RuntimeError("JWT_SECRET_KEY doit faire au moins 32 caractères en production")
        # Stripe / facturation modulaire (spec §6.1, corrige A3/F4). Sortie du
        # « tout-ou-rien 5 vars » : billing_enabled() = SECRET && WEBHOOK. On
        # garde des garde-fous ciblés contre les configs semi-actives.
        if self.STRIPE_SECRET_KEY and not self.STRIPE_WEBHOOK_SECRET:
            raise RuntimeError(
                "STRIPE_WEBHOOK_SECRET requis dès que STRIPE_SECRET_KEY est défini"
            )
        # PAS de garde-fou « BILLING_METERING_ENABLED sans billing » : le flag est
        # ON par défaut (feature mise en place) et INOFFENSIF sans Stripe —
        # metering_enabled() exige déjà billing_enabled() (clés Stripe présentes),
        # donc un prod 100 % gratuit (sans Stripe) garde un métrage INERTE et doit
        # démarrer normalement (invariant D0). L'exiger casserait ce déploiement.
        # BILLING_ENFORCE est ON par défaut et INOFFENSIF sans billing (no-op :
        # billing_enabled()==False => resolve() ALL_UNLOCKED => gate() passe,
        # invariant D0). On n'exige donc PAS de clé Stripe : un déploiement
        # prod 100 % gratuit (sans Stripe) doit démarrer normalement. Le métrage
        # ci-dessus, lui, n'a aucun sens sans billing et reste donc gardé.
        if self.MOCK_BILLING:
            raise RuntimeError("MOCK_BILLING interdit en production")
        # emails.chapote.fr : les mots de passe des boîtes exigent leur propre clé, valide et
        # distincte d'ENCRYPTION_KEY (sinon une seule fuite ouvrirait les deux coffres).
        if self.EMAILS_ENABLED:
            if not self.MAILBOX_ENCRYPTION_KEY:
                raise RuntimeError("MAILBOX_ENCRYPTION_KEY obligatoire en production quand EMAILS_ENABLED=true")
            if self.MAILBOX_ENCRYPTION_KEY == self.ENCRYPTION_KEY:
                raise RuntimeError("MAILBOX_ENCRYPTION_KEY doit être distincte d'ENCRYPTION_KEY")
            from cryptography.fernet import Fernet
            try:
                Fernet(self.MAILBOX_ENCRYPTION_KEY.encode())
            except Exception:
                raise RuntimeError("MAILBOX_ENCRYPTION_KEY n'est pas une clé Fernet valide")
            if not self.EMAILS_URL.startswith("https://"):
                raise RuntimeError("EMAILS_URL doit être en https:// en production")
        if (self.STRIPE_SECRET_KEY or "").startswith("sk_live"):
            raise RuntimeError(
                "Utiliser une Restricted API Key rk_live en production (A3)"
            )

    # extra="ignore" : une variable d'env inconnue (typo) est silencieusement
    # ignoree plutot que d'etre absorbee en attribut fantome ("allow"), ce qui
    # masquait les fautes de frappe de config.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
settings.validate_production()
