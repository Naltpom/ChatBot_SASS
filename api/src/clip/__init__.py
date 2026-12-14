"""Proto Cut : prototype « une longue vidéo → plusieurs clips verticaux sous-titrés » (cm.chapote.fr/clip-maker).

Domaine à part, ouvert sur invitation à qui a l'app Clip, réglages aux admins de CM (démos auprès de créateurs avant
un vrai produit ; accès et limites : docs/PROTO_CUT.md). Rien ici n'est utilisé par
le reste de cm, et rien du reste de cm n'en dépend : pas de table en base (fichiers JSON dans PROTO_CUT_DIR), pas de
réglage dans core/config.py (variables lues ici), un routeur (`router.py`) branché sur /api/cm/admin/proto-cut.

Chaîne d'un projet (`pipeline.py`, lancée dans un processus à part et de priorité basse, `worker.py`) :
  1. source      : recherche de vidéos (YouTube, licence Creative Commons par défaut, triées par vues), fiche d'une
                   vidéo (vues, likes, licence, courbe « moments les plus revus ») — `source.py` (yt-dlp) ;
  2. téléchargement : yt-dlp (YouTube et ~1 800 autres sites), ou fichier importé depuis le téléphone ;
  3. transcription : Whisper (faster-whisper, CPU), mots horodatés — `transcribe.py` ;
  4. analyse     : Claude choisit les meilleurs moments (accroche, idée complète, pics d'audience) avec la clé
                   Anthropic posée dans les réglages de la page ; sans clé, choix automatique par les pics — `analyze.py` ;
  5. rendu       : recadrage 9:16 qui suit le visage (`reframe.py`), sous-titres mot à mot (`subtitles.py`), ffmpeg
                   (`render.py`), et projet HyperFrames du clip à retoucher ou re-rendre (`hyperframes.py`).

Le téléchargement de vidéos d'autres personnes n'est fait que pour des démos privées : licence affichée partout,
filtre Creative Commons par défaut, aucune publication depuis cet outil.
"""
