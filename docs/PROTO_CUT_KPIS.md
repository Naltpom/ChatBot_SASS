# Proto Cut — notes, KPI et vues estimées des clips

Chaque clip reçoit une **note du moment** (le contenu), une **note du montage** (la mise en page), une **adéquation par
plateforme** (TikTok, Reels, Shorts), une **fourchette de vues** et des **conseils**. Code : `api/src/cm/apps/clip/analyze.py`
(grille du moment), `montage.py` (auto-critique du montage par Claude), `kpis.py` (tout le reste, sans réseau).
Point d'entrée unique : `kpis.attach(job, baselines=None)`. Tests : `api/tests/cm/apps/clip/test_clip_kpis.py`.

## 1. Ce que dit la recherche (décembre 2026)

**Outils de clips.** OpusClip note chaque clip de 0 à 99 sur quatre questions : *Hook* (l'intro accroche-t-elle et
annonce-t-elle le sujet ?), *Flow* (enchaînement logique, conclusion satisfaisante), *Value* (valeur, émotion, lien
personnel), *Trend* (actualité) ; ni poids ni formule publiés, et OpusClip présente la note comme un **classement
relatif**, pas une garantie [1]. Klap (0-100) cherche quatre motifs : accroche dans la 1re ou 2e seconde, affirmation à
contre-courant, réaction émotionnelle sur le vif, **récompense dans les dernières secondes** ; « au-dessus de 80 » à
publier d'abord [2]. AutoClip : 5 critères × 20 (accroche, émotion, densité d'information, envie de partager, revisionnage)
[3]. Les notes de deux outils ne sont pas comparables entre elles.

**Signaux des plateformes.**
- **TikTok** (page officielle du système de recommandation) : la recommandation combine des prédictions d'actions —
  aimer, partager, commenter, suivre, **finir ou faire défiler**, temps passé — en une note unique ; aucun poids publié [4].
- **Instagram** : Adam Mosseri (janvier 2025) — les trois signaux les plus importants sont **le temps regardé, les j'aime
  et les envois** ; suivre le temps moyen regardé, les j'aime par personne touchée et **les envois par personne touchée**
  [5]. Reels jusqu'à 3 min depuis janvier 2025 [6].
- **YouTube Shorts** : jusqu'à 3 min depuis le 15 octobre 2024 [7] ; YouTube ne publie aucun seuil pour « vu / balayé »
  (*viewed vs swiped away*) : les tableaux qui circulent (70-80 % « bon ») viennent de créateurs [8].

**Durée.** Buffer (1,1 M de TikTok, 2025) : la portée médiane croît avec la durée (5-10 s : ~194 ; 30-60 s : 302 ;
> 60 s : 432) [9]. OpusClip (13,5 M de clips, 2026) : la médiane du tiers viral (10 % les plus vus) est **41 s** contre
50 s pour l'ensemble ; les 15-30 s y sont surreprésentés, les 60-90 s sous-représentés ; **80 % des clips viraux ont
des sous-titres incrustés, 79 % animés** [10].

**Vues et abonnés.** Socialinsider 2025 (vues moyennes par publication, marques de 1 k à 1 M d'abonnés) [11][12] :

| abonnés | TikTok | Reels |
|---|---|---|
| 1-5 k | 350 | 580 |
| 5-10 k | 945 | 1 000 |
| 10-50 k | 3 240 | 2 460 |
| 50-100 k | 9 900 | 6 095 |
| 100 k-1 M | 34 900 | 16 035 |

Taux d'engagement par vue TikTok ~4 % ; Reels ~0,5 % par abonné. Rival IQ : la vue par abonné **baisse quand le compte
grandit** (~43 vues / 100 abonnés sous 5 k, ~4 entre 200 k et 1 M ; top 25 % des marques > 35 / 100) [13]. Shorts :
pas de tableau public par palier ; Metricool 2026 (800 k vidéos) donne 647 vues en moyenne par Short et 5 700 au-delà de
50 k abonnés [14]. Les vues d'un compte sont **très asymétriques** (le 10 % des vidéos du haut fait l'essentiel des vues) :
moyenne ≫ médiane, d'où des médianes et des fourchettes plutôt qu'un chiffre.

**Zones des applis.** Pas de gabarit officiel pour les publications non sponsorisées ; les gabarits courants (Kapwing,
houseofmarketers, reap.video…) s'accordent sur : bas ~300-480 px de 1920 (légende, pseudo, son), droite ~120-140 px de
1080 (boutons), haut ~100-240 px [15]. Proto Cut retient : boutons à droite x > 0,87 entre y 0,35 et 0,90 ; légende
y > 0,80 ; en-tête y < 0,07.

Sources principales :
1. https://help.opus.pro/docs/article/virality-score
2. https://klap.app/tools/viral-clip-generator
3. https://autoclip.dev/blog/what-is-a-clip-score-viral-ranking-explained
4. https://www.tiktok.com/transparency/recommendation-system/
5. https://www.socialmediatoday.com/news/instagram-shares-algorithm-2025/738034/
6. https://www.socialmediatoday.com/news/instagram-officially-expands-reels-length-3-minutes/737766/
7. https://support.google.com/youtube/answer/15424877
8. https://1of10.com/blog/youtube-shorts-analytics/
9. https://buffer.com/resources/longer-tiktoks-get-more-views-data/
10. https://www.opus.pro/blog/anatomy-of-a-viral-tiktok-2026
11. https://www.socialinsider.io/social-media-benchmarks/tiktok
12. https://www.socialinsider.io/social-media-benchmarks/instagram
13. https://www.rivaliq.com/blog/tiktok-benchmark-report/
14. https://metricool.com/youtube-trends/
15. https://www.kapwing.com/video-editor/tiktok/safe-zone — https://reap.video/blog/short-form-video-safe-zones

Limites : ces chiffres sont des moyennes de marques (pas de créateurs), d'outils vendeurs, souvent corrélationnels ;
aucune plateforme ne publie les poids de son classement. D'où des estimations prudentes et toujours étiquetées.

## 2. Note du moment (grille adoptée)

Claude note chaque clip sur six critères de 0 à 100 (50 = moyen, 80 = rare) ; **la note globale est calculée**, jamais
demandée au modèle :

| critère | poids | ce qu'il mesure | appui |
|---|---|---|---|
| `hook` accroche | 0,25 | les 1-3 premières secondes retiennent | « finir ou faire défiler » [4], « vu / balayé » [8], OpusClip *Hook*, Klap |
| `flow` rétention | 0,20 | rythme, pas de temps mort, tient seul | temps regardé [4][5], OpusClip *Flow* |
| `payoff` chute | 0,20 | fin qui récompense, boucle | Klap « closing payoff », finir la vidéo [4] |
| `emotion` | 0,15 | rire, surprise, désaccord | OpusClip *Value*, Klap |
| `share` partage | 0,15 | envie d'envoyer, d'enregistrer, de débattre | envois par personne touchée [5], partages [4] |
| `trend` tendance | 0,05 | actualité du sujet ou du format ; 50 par défaut | OpusClip *Trend* (faible poids : Claude ne voit pas les tendances du jour) |

`score = round(Σ poids × note − max(0, 40 − hook) × 0,5)`, borné à 0-100 (`analyze.score_from`) : une accroche sous 40
coûte en plus, un clip balayé dans la première seconde ne profite pas du reste. Claude rend aussi `why` (une phrase),
2-4 `advice` (conseils de montage concrets, à l'impératif) et `platforms` (adéquation 0-100 par plateforme, avec raison).

**Sans clé Anthropic** (`analyze.heuristic`) : même grille, estimée sur le texte du passage — accroche (mots d'accroche,
question ou chiffre dans la 1re phrase, phrase courte), rétention (débit de parole, idéal ~3 mots/s, pic d'audience),
chute (dernière phrase terminée, mot de conclusion), émotion (exclamations, mots forts), partage (adresse directe, pic
d'audience), tendance 50 — et marquée `estimated: true`.

## 3. Note du montage (`kpis.montage_score`)

Contrôles déterministes (points gagnés / points possibles ; un contrôle sans objet ne compte pas) :

| contrôle | max | règle |
|---|---|---|
| `safe_zone` | 20 | bas des sous-titres ≤ 0,80 (8) ; marge latérale ≥ 0,13, hors des boutons (8) ; haut de l'accroche entre 0,07 et 0,30 (4) |
| `hook` | 15 | accroche écrite présente (7), ≤ 8 mots (5 ; ≤ 12 : 2), ni générique ni coupée « … » (3) |
| `first_second` | 10 | calques visibles à 0 s couvrant ≥ 35 % de l'image |
| `face` | 15 | calques : calque « Tête / visage / cam… » ≥ 6 % de l'image et ≥ 25 % de la largeur ; cadrage « visage » : plein ; « cible » sans cible, cadre fixe, fond flou : partiel |
| `layers` | 10 | 1 à 4 calques |
| `overlap` | 15 | aucun calque important (visage ou calque au-dessus du fond) dans la bande des sous-titres (0,12 au-dessus de `sub_bottom`) ou sous la légende ; pas de visage sous les boutons (−7 par cas) |
| `tracking` | 10 | qualité du suivi (`track.quality` si le traqueur la donne, sinon densité des points) |
| `duration` | 15 | durée idéale pour ≥ 2 plateformes : 15 ; 1 : 11 ; acceptable : 7 ; sinon 3 |
| `subtitles` | 5 | sous-titres animés (Karaoké, Pop) [10] |

Note = 100 × points / max ; quand Claude a proposé le montage, son auto-critique (`composition["score"]`) compte pour
20 %. Les conseils viennent des contrôles ratés, du plus coûteux au moins coûteux, puis ceux de Claude (5 au plus).
Emplacement lu dans le clip, puis les options du projet, puis les réglages (défauts 0,71 / 0,14 / 0,13).

## 4. Plateformes et durées

| plateforme | idéal | acceptable | limite | poids de la grille (adéquation « contenu ») |
|---|---|---|---|---|
| TikTok | 21-60 s | 10-180 s | 600 s | hook 0,30 · flow 0,20 · payoff 0,10 · emotion 0,15 · share 0,10 · trend 0,15 |
| Reels | 15-45 s | 7-90 s | 180 s | hook 0,20 · flow 0,20 · payoff 0,10 · emotion 0,15 · share 0,30 · trend 0,05 |
| Shorts | 20-60 s | 10-120 s | 180 s | hook 0,30 · flow 0,25 · payoff 0,25 · emotion 0,05 · share 0,10 · trend 0,05 |

Adéquation = 0,6 × contenu (moyenne avec l'avis de Claude quand il y en a un) + 0,4 × durée (idéale 100, acceptable 70,
trop longue 40) ; au-delà de la limite : 0.

Durée d'un clip, partout dans ce document (indice de durée, contrôle `duration`, facteur de durée des vues) : durée
finale, bornes moins les coupes actives du dérush (`cuts.final_duration`, docs/PROTO_CUT.md « Dérush »).

## 5. Vues estimées

```
S    = 0,75 × note du moment + 0,25 × note du montage
z    = (S − 50) / 25, borné à [−2, 2]
mid  = médiane × exp(σ ρ z) × (0,75 + 0,5 × adéquation / 100) × facteur de durée (1 ; 0,85 ; 0,7 ; 0 hors limite)
low  = mid / exp(1,2816 σ √(1 − ρ²))     high = mid × exp(1,2816 σ √(1 − ρ²))      (10e et 90e centiles)
```

- **médiane** : celle des dernières vidéos du compte connecté à cm (`kpis.baselines`, ≥ 3 vidéos), sinon le repère public
  du palier d'abonnés (tableau du §1, moyenne ramenée à une médiane log-normale : × exp(−σ²/2) ≈ × 0,61). Paliers
  « moins de 1 000 abonnés » (TikTok 250, Reels 300, Shorts 300) et Shorts par palier : ordres de grandeur interpolés,
  sans source chiffrée directe.
- **σ** : dispersion des vues du compte (écart interquartile des log-vues / 1,349, mesuré dès 5 vidéos), 1,0 par défaut
  (10e-90e centile ≈ × 0,28 à × 3,6 de la médiane).
- **ρ = 0,5** : corrélation supposée entre une note avant publication et les vues. Une note de 75 (z = 1) donne × 1,65 la
  médiane, 100 (z = 2) × 2,7, 25 × 0,61 ; la fourchette reste large (× 0,33 à × 3 autour du milieu) parce que c'est la
  vérité de ces plateformes.
- **confiance** : `bonne` (≥ 15 vidéos du compte), `moyenne` (≥ 5), `faible` (moins, ou repères publics) ; la confiance du
  clip est la moins bonne des plateformes calées sur le compte (repères seuls : `faible`) ; une grille estimée sans IA
  plafonne à `moyenne`. Chaque plateforme a la sienne dans `model`.
- Arrondi à 2 chiffres significatifs ; `basis` le dit en clair : « Estimation, pas une promesse ».

**`kpis.baselines(db, user_id=None, org_ids=None, days=120, max_posts=30)`** : comptes Instagram / TikTok / YouTube non
révoqués de la personne (`owner_user_id`) et de ses organisations (`memberships`), vues de `cm_videos` publiées depuis
120 jours sauf les 2 derniers (vues pas encore stables), 30 plus récentes par plateforme ; YouTube : 3 min au plus
(Shorts) ; Instagram : vidéos seulement (durée connue). Abonnés : dernier relevé `cm_account_stats` de chaque compte (le
plus grand). Sans personne (`user_id` et `org_ids` absents) : `{}` — à appeler avec `job["owner_user_id"]`. Ne lève
jamais (`{}` sur toute erreur).

## 6. Formats

```jsonc
// clip (job.json)
{
  "score": 68,                                   // int 0-100, note du MOMENT (calculée)
  "scores": {"hook": 80, "flow": 70, "payoff": 75, "emotion": 60, "share": 50, "trend": 50,
             "why": "Chute nette, partage moyen.", "estimated": false},
  "advice": ["Coupe les 2 premières secondes d'hésitation.", "Mets la chute en accroche écrite."],
  "platforms": [{"id": "tiktok", "fit": 85, "why": "Avis tranché qui fera débattre."}],      // avis de Claude, facultatif
  "composition": {"…": "…", "score": 70, "advice": ["Agrandis la tête."]},                  // montage IA : auto-critique
  "montage_kpi": {
    "score": 92,
    "details": {"safe_zone": {"ok": true, "points": 20, "max": 20, "note": "Sous-titres et accroche dans les zones sûres."},
                "hook": {…}, "first_second": {…}, "face": {…}, "layers": {…}, "overlap": {…}, "tracking": {…},
                "duration": {…}, "subtitles": {…}, "ia": {"score": 70, "advice": ["Agrandis la tête."]}},
    "advice": ["Agrandis la tête."]
  },
  "kpis": {
    "platforms": [{"id": "tiktok", "fit": 86, "why": "…"}, {"id": "shorts", "fit": 82, "why": "…"}, {"id": "reels", "fit": 78, "why": "…"}],
    "views": {"tiktok": {"low": 2600, "mid": 8600, "high": 29000}, "reels": {…}, "shorts": {…}},
    "basis": "Estimation, pas une promesse : note combinée 74/100 (moment 68, montage 92) …",
    "confidence": "bonne",
    "advice": ["Publie d'abord sur TikTok (adéquation 86/100), puis décline sur les autres."],
    "duration_ok": {"tiktok": {"ok": true, "ideal": [21, 60], "max": 600, "note": "38 s : dans la durée idéale (21-60 s)."}, …},
    "score": {"moment": 68, "montage": 92, "combined": 74},
    "model": {"tiktok": {"median": 4000, "source": "compte", "sigma": 1.1, "multiplier": 2.1, "posts": 20,
                         "followers": 12000, "confidence": "bonne"}, …}
  }
}
```

`baselines` : `{"tiktok" | "reels" | "shorts": {"median_views": int, "followers": int | null, "posts": int,
"accounts": int, "sigma"?: float}}` (les clés « instagram » et « youtube » sont aussi acceptées par `for_clip`).

Le format de `composition` reste celui de `compose.py` ; `score` et `advice` y sont en plus (l'enregistrement d'un
brouillon par le routeur, `_check_composition`, ne les garde pas : `montage_score` s'en passe).
