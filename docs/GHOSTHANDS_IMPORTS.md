# Import de partitions de l'app Ghost Hands

Photos (jusqu'à 8 pages) ou un PDF d'une partition, ou un enregistrement audio -> composition dans « My songs »,
modifiable dans l'éditeur. Un fichier MIDI est converti dans l'app elle-même (`src/create/midi.ts`), sans l'API.

- **Lecture** : service interne `omr/` (conteneur `omr`, réseau docker seulement), qui fait tourner
  [homr](https://github.com/liebharc/homr) (modèles ONNX sur CPU, AGPL-3.0, utilisé tel quel comme service séparé)
  puis lit le MusicXML avec music21. `POST /read` (multipart `files`) renvoie
  `{beats, beat_type, tempo, parts: [[[début, durée, note MIDI]]]}`, en noires, une liste par portée de haut en bas.
  Une lecture à la fois, modèles chargés seulement pendant la lecture (~1,5 Go de pointe, ~70 Mo au repos), conteneur borné à 2 Go et 1 CPU ; compter 15 à 60 s par page.
- **Transcription** : même service, `POST /transcribe` (multipart `file`, un fichier `audio/*`, 15 Mo) : ffmpeg le
  ramène en WAV mono (5 min au plus), [basic-pitch](https://github.com/spotify/basic-pitch) (Apache-2.0, modèle ONNX,
  installé sans ses dépendances pour ne pas tirer TensorFlow) en sort les notes, librosa le tempo et le premier temps.
  Réponse au format de `/read`, mesure 4/4, une seule partie (mains réparties par la note de partage). Fiable sur un
  instrument seul ; c'est un brouillon à retoucher dans l'éditeur. Compter à peu près la durée de l'enregistrement.
- **API** (`/api/music/app/imports`, code `api/src/ghosthands/imports/`) : ouvert à tout compte ; sans `pro`, le morceau importé reste un aperçu (écoute et jeu, `locked: true`).
  - `POST` multipart : `files` (JPEG, PNG, ou un seul PDF ou fichier `audio/*`, 15 Mo par fichier), `title`, `instrument`
    (`piano` par défaut, `guitare`, `violon`) -> 202 avec l'import `{id, title, instrument, status, error,
    composition_id, created_at}`. Erreurs : 400 `invalid_files` / `one_pdf` (PDF ou audio avec un autre fichier),
    409 `import_running` (un import à la fois par compte) / `too_many_compositions`, 429 `too_many_imports` (20 par jour en Créateur, 3 sinon).
  - `GET /{id}`, `GET` (10 derniers) : `status` = `queued`, `running`, `done` (`composition_id` posé) ou `failed`
    (`error` : `unreadable`, `no_notes`, `too_many_compositions`, `server`).
- **File** : la tâche de fond du worker prend les imports en attente, appelle `GHOSTHANDS_OMR_URL`
  (`http://omr:8000`) et efface les pages dès la lecture finie, réussie ou non : seule la transcription reste.
  Une lecture coupée par l'arrêt du worker repart à son démarrage.
- **Conversion** (`grid.py`) : doubles croches, ou triolets si les notes y tombent mieux ; mesure prise sur la
  partition ; portée du haut = main droite, les autres = main gauche (piano) ; notes ramenées par octaves dans la
  tessiture ; chaque note garde sa durée écrite (5e valeur de la case, voir `docs/MUSIC.md`) ; tempo écrit, sinon 90.
