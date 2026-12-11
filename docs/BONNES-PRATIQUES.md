# Bonnes pratiques du site cm et de l'app Chapote CM

Deux grilles (site : 31 points `S01`…`S31` ; app : 10 points `A01`…`A10`), les linters qui les appliquent, le stock
d'écarts gelé et les procédures pour le faire baisser sans gêner les branches en cours. Les identifiants sont stables :
le script `node shared/bonnes-pratiques.mjs score` les reprend tels quels.

Règles générales de code : [CONVENTIONS.md](CONVENTIONS.md). Organisation et sens des imports :
[ARCHITECTURE.md](ARCHITECTURE.md).

## 1. Objectif « 100 % »

Le site et l'app sont à 100 % quand les deux conditions sont vraies :

1. chaque grille est à 100 % : tous ses points « adoptés » ;
2. `cm/eslint-suppressions.json` et `mobile/eslint-suppressions.json` sont vides : plus aucune violation gelée.

On y va par petits lots (une PR par lot, voir §8.9). Tout nouveau code respecte déjà les règles : le lint et le cliquet
bloquent en CI.

## 2. Cibles et outils

### Navigateurs : Baseline « Widely available »

- Cible du site : **Baseline « Widely available »** (fonction disponible dans tous les navigateurs principaux depuis au
  moins 30 mois). CLAUDE.md l'écrit (« This project's Baseline target is Widely available. ») ; c'est aussi la cible
  par défaut du plugin Modern Web Guidance.
- Une fonction encore « Newly available » ou absente d'un navigateur : **amélioration progressive**. En CSS, dans un
  `@supports` qui teste la fonction ; en JS, derrière un test de fonction (`if (document.startViewTransition)`,
  `'popover' in HTMLElement.prototype`). Sans la fonction, la page reste utilisable.
- `css/use-baseline` vérifie le CSS (données web-features embarquées dans `@eslint/css`) ; le JS et le HTML se
  vérifient en relecture, avec le plugin des agents.
- Statut d'une fonction : [webstatus.dev](https://webstatus.dev), [Baseline sur web.dev](https://web.dev/baseline).

### Plugins des agents

Déclarés dans `.claude/settings.json`, actifs dans toutes les sessions Claude Code du dépôt
(`mobile/.claude/settings.json` active aussi `expo` pour une session ouverte dans `mobile/`).

| plugin | source | partie | à quoi il sert |
|---|---|---|---|
| `modern-web-guidance@claude-plugins-official` ([GoogleChrome/modern-web-guidance](https://github.com/GoogleChrome/modern-web-guidance), [doc](https://developer.chrome.com/docs/modern-web-guidance)) | marketplace officielle d'Anthropic, version figée par un commit | site (`cm/`) | Guides de l'équipe Chrome : l'agent cherche (`search`) puis lit (`retrieve`) le guide d'un besoin (modale, popover, dark mode, formulaires, passkeys, performance…) avant d'écrire du HTML, du CSS ou du JS client. Il suit la cible Baseline écrite dans CLAUDE.md, qui est aussi sa cible par défaut, et donne le repli à écrire. `legacy-scan` liste le code à moderniser d'un dossier (pour un lot de correction seulement). |
| `expo@claude-plugins-official` ([expo/skills](https://github.com/expo/skills)) | marketplace officielle d'Anthropic, version figée par un commit | app (`mobile/`) | Guides Expo : Expo Router, modules du SDK, mise à jour de SDK, build et déploiement. |
| `building-react-native-apps@callstack-agent-skills` ([callstackincubator/agent-skills](https://github.com/callstackincubator/agent-skills)) | marketplace externe `callstack-agent-skills` (`extraKnownMarketplaces`), branche `main` du dépôt (la marketplace n'accepte qu'une branche ou un tag) ; le plugin se relit à chaque mise à jour | app (`mobile/`) | Bonnes pratiques React Native de Callstack : performance, listes, animations, rendus inutiles, taille du bundle. |

Modern Web Guidance ne s'applique pas à l'app (ni DOM ni CSS) ; les plugins Callstack et Expo ne s'appliquent pas au
site.

### Linters

ESLint (configuration plate) : `cm/eslint.config.js` et `mobile/eslint.config.mjs`. Règles et portée : §6.

| commande | dossier | effet |
|---|---|---|
| `npm run lint` | `cm/`, `mobile/` | `eslint --pass-on-unpruned-suppressions` : échoue sur toute violation non gelée ; ne bloque pas une violation gelée corrigée |
| `npm run lint:prune` | `cm/`, `mobile/` | `eslint --prune-suppressions` : retire du fichier de suppressions ce qui ne se produit plus |
| `node shared/bonnes-pratiques.mjs cliquet --base origin/master` | racine | refuse une entrée nouvelle ou un compteur en hausse dans un fichier de suppressions (§8.3) |
| `node shared/bonnes-pratiques.mjs score [--json]` | racine | mesure les deux grilles et le stock gelé par règle |

## 3. Score

- Chaque point est **adopté** (1), **partiel** (0,5) ou **absent** (0), d'après sa mesure (§4.2, §5.2).
- Score d'une grille = (adoptés + 0,5 × partiels) / nombre de points, arrondi à l'entier.
- Mesuré sur `cm/src` et `mobile/src` hors `core/` (copies générées de `shared/cm-core`).

| grille | adoptés | partiels | absents | score sur 5b12133a |
|---|---|---|---|---|
| site (31) | 31 | 0 | 0 | 100 % |
| app (10) | 10 | 0 | 0 | 100 % |

## 4. Grille du site (cm/)

### 4.1 Points

| id | point | faire / ne pas faire | source | vérification | état |
|---|---|---|---|---|---|
| S01 | Dark mode natif | Faire : `color-scheme` sur `:root` et les zones qui changent de thème. Ne pas faire : recolorer à la main les contrôles natifs. | [MDN](https://developer.mozilla.org/en-US/docs/Web/CSS/color-scheme), guide `dark-mode` | mesure | adopté |
| S02 | Mouvement réduit | Faire : toute animation non essentielle coupée sous `prefers-reduced-motion: reduce` (CSS ou `matchMedia`). Ne pas faire : animation sans repli. | [MDN](https://developer.mozilla.org/en-US/docs/Web/CSS/@media/prefers-reduced-motion), guide `motion` | mesure, relecture | adopté |
| S03 | `:focus-visible` | Faire : anneau de focus sur `:focus-visible`. Ne pas faire : `outline: none` sans style de remplacement. | [MDN](https://developer.mozilla.org/en-US/docs/Web/CSS/:focus-visible), guides `natural-interactions`, `accessibility` | mesure, relecture | adopté |
| S04 | Unités `dvh` / `svh` | Faire : `dvh`, `svh`, `lvh` pour la hauteur d'écran ; `vh` seulement en repli juste avant. Ne pas faire : `100vh` seul sur mobile. | [MDN](https://developer.mozilla.org/en-US/docs/Web/CSS/length#relative_length_units_based_on_viewport), guide `responsive-design` | mesure | adopté |
| S05 | `aspect-ratio` | Faire : `aspect-ratio`. Ne pas faire : astuce du `padding-top` en %. | [MDN](https://developer.mozilla.org/en-US/docs/Web/CSS/aspect-ratio), guide `responsive-design` | mesure | adopté |
| S06 | Images différées | Faire : `loading="lazy"` sur les images hors du premier écran, `width`/`height` posés. Ne pas faire : chargeur JS maison. | [MDN](https://developer.mozilla.org/en-US/docs/Web/HTML/Element/img#loading), guide `optimize-image-priority` | mesure, relecture | adopté |
| S07 | Formulaires et autofill | Faire : `autoComplete` exact (`email`, `current-password`, `one-time-code`…) et `inputMode` adapté. Ne pas faire : champ sans indication. | [MDN autocomplete](https://developer.mozilla.org/en-US/docs/Web/HTML/Attributes/autocomplete), [MDN inputmode](https://developer.mozilla.org/en-US/docs/Web/HTML/Global_attributes/inputmode), guide `autofill-sign-in-form` | mesure, relecture | adopté |
| S08 | Passkeys | Faire : WebAuthn (`navigator.credentials`) pour la connexion forte. Ne pas faire : second facteur maison quand une passkey suffit. | [MDN](https://developer.mozilla.org/en-US/docs/Web/API/Web_Authentication_API), guide `passkeys` | mesure | adopté |
| S09 | Presse-papiers asynchrone | Faire : `navigator.clipboard.writeText`. Ne pas faire : `document.execCommand('copy')`. | [MDN](https://developer.mozilla.org/en-US/docs/Web/API/Clipboard_API), guide `copy-button` | mesure | adopté |
| S10 | `<details>` natif | Faire : `<details>`/`<summary>` pour plier et déplier. Ne pas faire : accordéon en JS avec état React seul. | [MDN](https://developer.mozilla.org/en-US/docs/Web/HTML/Element/details), guide `accordion` | mesure, relecture | adopté |
| S11 | Scroll snap | Faire : `scroll-snap-type` / `scroll-snap-align` pour les carrousels. Ne pas faire : calcul de position au défilement en JS. | [MDN](https://developer.mozilla.org/en-US/docs/Web/CSS/CSS_scroll_snap), guide `carousel` | mesure | adopté |
| S12 | `accent-color` | Faire : `accent-color` pour teinter cases, radios, curseurs. Ne pas faire : contrôle natif redessiné pour la couleur. | [MDN](https://developer.mozilla.org/en-US/docs/Web/CSS/accent-color), guide `brand-consistent-forms` | mesure | adopté |
| S13 | Observers | Faire : `IntersectionObserver`, `ResizeObserver`, `MutationObserver`. Ne pas faire : mesures dans un écouteur `scroll` ou `resize`. | [MDN](https://developer.mozilla.org/en-US/docs/Web/API/Intersection_Observer_API), guide `lazy-load-video-and-audio` (`IntersectionObserver`) | mesure, relecture | adopté |
| S14 | Syntaxe JS propre | Faire : `let`/`const`, `fetch` par le module d'appels HTTP. Ne pas faire : `var`, `XMLHttpRequest`, `eval`. | [MDN fetch](https://developer.mozilla.org/en-US/docs/Web/API/Fetch_API), guide `js` | `no-var`, mesure | adopté |
| S15 | PWA | Faire : manifeste lié dans `cm/index.html` et `theme-color` clair et sombre. Ne pas faire : retirer l'un ou l'autre. | [MDN](https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Manifest), guide `install-web-app` | mesure, relecture (`theme-color` clair et sombre) | adopté |
| S16 | `<dialog>` | Faire : toute modale est un `<dialog>` ouvert par `showModal()` (focus, Échap, fond inerte natifs). Ne pas faire : `div` avec `aria-modal`, piège à focus et blocage du défilement à la main. Motif : §8.7 ter. | [MDN](https://developer.mozilla.org/en-US/docs/Web/HTML/Element/dialog), guides `dialog`, `prevent-page-scroll-under-modal-dialog` | mesure, relecture | adopté |
| S17 | Container queries | Faire : un composant réutilisable se met en page selon la zone qui le contient (`container: zone / inline-size` sur la zone, `@container zone (…)` dans le composant, §8.7 quinquies). `@media` de largeur seulement pour la page : coque de l'app et de /promo, authentification, sections des pages publiques, calques posés sur l'écran (feuille, panneau, toast, bandeau), sélecteurs listés au §4.2. Ne pas faire : `@media` de largeur sur un composant (carte, grille, tableau, contenu d'une feuille ou d'une colonne) ; zone posée sur `.app`, `body` ou `html` pour retrouver la largeur de l'écran. | [MDN](https://developer.mozilla.org/en-US/docs/Web/CSS/CSS_containment/Container_queries), guide `size-aware-styling` | mesure, relecture (toute entrée nouvelle de la liste « page ») | adopté |
| S18 | `:has()` | Faire : style d'un parent selon son contenu par `:has()` (bulle de l'assistant cachée par `body:has(> .sheet-back, …)`). Ne pas faire : écrire `document.body.style` ou une classe de parent depuis JS pour ça ; bloquer le défilement de la page sous une modale par `overflow` sur `html` ou `body` (§8.7 ter). | [MDN](https://developer.mozilla.org/en-US/docs/Web/CSS/:has), guide `child-state-based-styling` | mesure | adopté |
| S19 | Barre de défilement | Faire : `scrollbar-width` ; `scrollbar-gutter` et `scrollbar-color`, chacune dans un `@supports` qui la teste ; `::-webkit-scrollbar` seulement en repli dans `@supports not (scrollbar-color: auto)` (barre cachée : `scrollbar-width: none`, et `::-webkit-scrollbar { display: none }` dans ce repli, §8.7). Ne pas faire : `::-webkit-scrollbar` seul. | [MDN](https://developer.mozilla.org/en-US/docs/Web/CSS/scrollbar-color), guide `customize-scrollbar-color-and-thickness` | `css/use-baseline`, mesure | adopté |
| S20 | Dates | Faire : affichage par `Intl` (`DateTimeFormat`, `RelativeTimeFormat`), calcul par une fonction de `shared/cm-core` ; `Temporal` derrière un test de fonction. Ne pas faire : date assemblée à la main (`getMonth() + 1`, `padStart`). Date au format machine (clé AAAA-MM-JJ, valeur d'un `datetime-local`, cases de saisie) : seulement par `dayKey`, `toLocalInput`, `partsOf` de `shared/cm-core/dates.ts`, seul endroit où elle s'assemble à la main (hors mesure : copie dans `cm/src/core`, §3). | [MDN Intl](https://developer.mozilla.org/en-US/docs/Web/JavaScript/Reference/Global_Objects/Intl), [MDN Temporal](https://developer.mozilla.org/en-US/docs/Web/JavaScript/Reference/Global_Objects/Temporal), guide `support-global-calendar-systems` | mesure | adopté |
| S21 | Propriétés logiques | Faire : propriété logique à la place de la physique, une pour une (`left` → `inset-inline-start`, `margin-right` → `margin-inline-end`, `border-left` → `border-inline-start`, `text-align: left` → `start`). Ne pas faire : `left`/`right` par habitude. Restent physiques : ce qui suit un repère physique (coordonnées posées en % par le code, poignée, tête de lecture, frise de temps, calque sur une vidéo, graphique, dégradé), un départ qu'un `translateX` déplace ou recentre (bouton d'interrupteur, `left: 50%` + `translateX(-50%)`), un centrage par marge négative d'un seul côté, une propriété dont le code écrit la jumelle physique (`borderLeftColor`). Les raccourcis physiques (`margin: 0 8px 0 0`) ne s'inversent pas : la cohérence de droite à gauche n'est pas assurée. | [MDN](https://developer.mozilla.org/en-US/docs/Web/CSS/CSS_logical_properties_and_values), guide `css` | mesure, relecture | adopté |
| S22 | Nesting CSS | Faire : états et enfants d'un composant imbriqués dans sa règle (`&:hover`, `.x { .y {} }`). Ne pas faire : répéter le sélecteur parent sur dix règles. | [MDN](https://developer.mozilla.org/en-US/docs/Web/CSS/CSS_nesting), guide `css` | mesure | adopté |
| S23 | `@layer` | Faire : ordre des couches déclaré une fois, en tête de `cm/src/styles.css` (`@layer reset, base;`) ; une couche nouvelle s'ajoute à cette déclaration (§8.7 bis). Ne pas faire : gagner la cascade par `!important` ou des sélecteurs alourdis. | [MDN](https://developer.mozilla.org/en-US/docs/Web/CSS/@layer), guide `css` | mesure, relecture | adopté |
| S24 | Popover API | Faire : menus et panneaux non modaux en `popover="auto"` derrière un test de fonction (`'popover' in HTMLElement.prototype`), par `usePopover` de `cm/src/components/popover.ts` (motif : §8.7 quater) ; sans la fonction, écouteurs clic dehors et Échap. Ne pas faire : `div` `role="dialog"` positionné et fermé en JS sans essayer le popover ; `:popover-open` hors `@supports selector(:popover-open)` (`[popover]` suffit). | [MDN](https://developer.mozilla.org/en-US/docs/Web/API/Popover_API), guides `menu`, `declarative-dialog-popover-control` | mesure, `css/use-baseline` (`:popover-open`), relecture | adopté |
| S25 | Anchor positioning | Faire : `anchor-name` / `position-anchor` / `anchor()` dans `@supports (anchor-name: --a) and (position-anchor: --a) and (top: anchor(bottom))` (même texte que `ANCHOR_SUPPORTS` de `popover-logic.ts`, vérifié par son test), sur le panneau marqué `data-anchored` par le JS ; position calculée en repli (`placePanel`, `placeMenu`). Ne pas faire : position calculée en JS sans essayer l'ancrage ; ancre déplacée par `transform` (Firefox ancre à la boîte sans la transformation). Motif : §8.7 quater. | [MDN](https://developer.mozilla.org/en-US/docs/Web/CSS/CSS_anchor_positioning), guide `viewport-aware-dropdowns` | `css/use-baseline`, mesure | adopté |
| S26 | View Transitions | Faire : `document.startViewTransition` derrière un test de fonction (`typeof document.startViewTransition === 'function'`) et seulement sans `prefers-reduced-motion: reduce`, pour un changement d'état de toute la page (couleur ou thème choisis dans Réglages : `setAppearance` de `cm/src/palette.ts`, règle `fadeAppearance` de `appearance-logic.ts`) ; le démarrage et la synchronisation du compte restent immédiats ; réglage du fondu dans `@supports selector(::view-transition-group(root))`. Ne pas faire : animation de page en JS ; transition au chargement. | [MDN](https://developer.mozilla.org/en-US/docs/Web/API/View_Transition_API), guide `same-document-transitions` | `css/use-baseline` (`::view-transition-*`), mesure, relecture | adopté |
| S27 | `@starting-style` | Faire : transition d'entrée en CSS par `@starting-style` (sans lui, l'élément apparaît sans transition) ; valeur d'arrivée passée par une variable CSS (`style={{ '--pct': … }}`), jamais par la propriété animée en `style` en ligne, qui l'emporterait sur `@starting-style`. Ne pas faire : `setTimeout` ou état React « affiché » pour poser la valeur après le premier rendu. | [MDN](https://developer.mozilla.org/en-US/docs/Web/CSS/@starting-style), guide `animate-element-entry-exit` | `css/use-baseline` (§8.7), mesure | adopté |
| S28 | `text-wrap` | Faire : `text-wrap-style: balance` sur les titres, `pretty` sur les paragraphes ; `balance` dans `@supports (text-wrap-style: balance)`, `pretty` dans `@supports (text-wrap-style: pretty)` ; la propriété longue `text-wrap-style`, pas le raccourci `text-wrap`, qui remettrait `text-wrap-mode` (hérité) à sa valeur initiale. Ne pas faire : `<br>` posés pour équilibrer (un `<br>` qui sépare deux phrases d'un titre est une coupure de sens, permise). | [MDN](https://developer.mozilla.org/en-US/docs/Web/CSS/text-wrap-style), guide `improve-text-layout-and-legibility` | `css/use-baseline`, mesure | adopté |
| S29 | `fetchPriority` | Faire : `fetchPriority="high"` sur l'image principale du premier écran (attribut ignoré sans dommage ailleurs). Ne pas faire : précharger toutes les images. | [MDN](https://developer.mozilla.org/en-US/docs/Web/API/HTMLImageElement/fetchPriority), guide `optimize-image-priority` | mesure | adopté |
| S30 | `:user-invalid` | Faire : erreur de champ affichée par `:user-invalid` (après interaction), limitée aux champs sans `aria-invalid` (`.input:user-invalid:not([aria-invalid])`) ; un champ validé en JS porte `aria-invalid` (§8.7 bis). Ne pas faire : `:invalid` nu (rouge dès l'ouverture) ou état d'erreur tenu en JS pour le seul style. | [MDN](https://developer.mozilla.org/en-US/docs/Web/CSS/:user-invalid), guide `validate-input-after-interaction` | mesure, relecture | adopté |
| S31 | `light-dark()` | Faire : couleurs claires et sombres côte à côte par `light-dark()` dans `@supports`, `@media (prefers-color-scheme: dark)` en repli. Ne pas faire : palette sombre recopiée bloc par bloc. | [MDN](https://developer.mozilla.org/en-US/docs/Web/CSS/color_value/light-dark), guide `component-specific-light-dark-theme` | `css/use-baseline`, mesure | adopté |

« guide `x` » : guide de Modern Web Guidance, lisible par `npx -y modern-web-guidance@latest retrieve x`.

### 4.2 Mesures (site)

Fichiers : `cm/src/**/*.{css,ts,tsx}` hors `cm/src/core/`, tests compris ; commentaires `/* … */` retirés des CSS avant
comptage. « css » = fichiers `.css`, « ts » = `.ts` et `.tsx`, « tsx » = `.tsx`. Un compte est le nombre de
correspondances de l'expression régulière JS (drapeaux `g` et `m`), sommé sur les fichiers.

Types de mesure (M = motif moderne, A = motif ancien) :

- **présence** : adopté si M ≥ 1, sinon absent ;
- **présence des deux** (M1, M2) : adopté si M1 ≥ 1 et M2 ≥ 1 ; partiel si un seul des deux ≥ 1 ; absent si M1 = M2 = 0 ;
- **remplacement** : adopté si M ≥ 1 et A = 0 ; partiel si M ≥ 1 et A ≥ 1 ; absent si M = 0 ;
- **majorité** : adopté si M ≥ 1 et M ≥ A ; partiel si 1 ≤ M < A ; absent si M = 0 ;
- **interdit** : adopté si A = 0, sinon partiel.

Comptes sur 5b12133a entre crochets.

- **S01** présence — M : `(?<![-\w])color-scheme\s*:` (css) [5]
- **S02** présence — M : `prefers-reduced-motion` (css + ts) [39]
- **S03** présence — M : `:focus-visible` (css) [29]
- **S04** majorité — M : `\b\d*\.?\d+[dsl]vh\b` (css + ts) [39] ; A : `\b\d*\.?\d+vh\b` (css + ts) [15]
- **S05** présence — M : `aspect-ratio\s*:` (css) [28]
- **S06** présence — M : `loading=["']lazy["']` (tsx) [26]
- **S07** présence des deux — M1 : `autoComplete=` (tsx) [39] ; M2 : `inputMode=` (tsx) [22]
- **S08** présence — M : `navigator\.credentials|\bPublicKeyCredential\b` (ts) [12]
- **S09** remplacement — M : `navigator\.clipboard` (ts) [11] ; A : `\bexecCommand\(` (ts) [0]
- **S10** présence — M : `<details\b` (tsx) [26]
- **S11** présence — M : `scroll-snap-(?:type|align|stop)\s*:` (css) [11]
- **S12** présence — M : `accent-color\s*:` (css) [9]
- **S13** présence — M : `\b(?:Intersection|Resize|Mutation)Observer\b` (ts) [21]
- **S14** interdit — A : `\bvar\s+[\w$]` + `\bXMLHttpRequest\b` + `\beval\(` (ts) [0]
- **S15** présence des deux, dans `cm/index.html` — M1 : `<link[^>]+rel="manifest"` [1] ; M2 : `<meta[^>]+name="theme-color"` [2]
- **S16** remplacement — M : `<dialog\b` (tsx) [6] ; A : `aria-modal=` (tsx) [0]
- **S17** remplacement — M : `@container\b` (css) [87] ; A : blocs dont l'en-tête commence par `@media` et contient « width », sauf les blocs « page » (css) [0] ; à titre d'information (sans effet sur l'état), blocs « page » [58]. Bloc « page » : au moins un sélecteur, chacun dans la liste « Sélecteurs « page » de S17 » ci-dessous ; sélecteurs d'un bloc = ceux des règles qu'il contient à toute profondeur, imbrication résolue (« & » vaut le sélecteur parent ; sans « & », parent, espace, enfant), plus celui de la règle qui le contient ; liste coupée aux virgules hors parenthèses et crochets, espaces réduits à un. Un bloc vide compte dans A ; un bloc dans `@supports` ou dans un autre `@media` compte pour lui-même
- **S18** remplacement — M : `:has\(` (css) [8] ; A : `document\.(?:body|documentElement)\.style\.[a-zA-Z]+\s*=(?!=)` (ts) [0]
- **S19** remplacement — M : `(?<![-\w])scrollbar-(?:width|color|gutter)\s*:` (css) [31] ; A : `::-webkit-scrollbar` compté hors des blocs dont l'en-tête commence par `@supports not (scrollbar-color` (css) [0]
- **S20** remplacement — M : `\bIntl\.` (ts) [18] ; A : `getMonth\(\)\s*\+\s*1` (ts) [0]
- **S21** majorité — M : `(?<![-\w])(?:(?:margin|padding|border|inset)-inline-(?:start|end)|inset-inline|border-(?:start|end)-(?:start|end)-radius)\b|text-align\s*:\s*(?:start|end)\b|float\s*:\s*inline-` (css) [164] ; A : `(?<![-\w])(?:left|right|margin-left|margin-right|padding-left|padding-right|border-left|border-right)(?:-[a-z]+)?\s*:|text-align\s*:\s*(?:left|right)\b|float\s*:\s*(?:left|right)\b` (css) [142]
- **S22** présence — M : nombre de blocs `{` ouverts à l'intérieur d'une règle de style (un bloc dont l'en-tête ne commence pas par `@`), à n'importe quelle profondeur ; en-tête = texte depuis le dernier `{`, `}` ou `;` (css) [161]
- **S23** présence — M : `@layer\b` (css) [3]
- **S24** présence — M : `\bpopover(?:Target)?(?=[\s=>/])` (tsx) [10] ; à titre d'information (sans effet sur l'état), panneaux non modaux maison = compte de `role=["']dialog["']` (tsx) moins compte de `aria-modal=` (tsx) [4], un popover `role="dialog"` (§8.7 quater) compris
- **S25** présence — M : `anchor-name\s*:|position-anchor\s*:|position-area\s*:|\banchor\(` (css) [21]
- **S26** présence — M : `startViewTransition` (ts) + `view-transition` (css) [4]
- **S27** présence — M : `@starting-style\b` (css) [1]
- **S28** présence — M : `text-wrap(?:-style)?\s*:\s*(?:balance|pretty)` (css) [12]
- **S29** présence — M : `fetchPriority=` (tsx) [2]
- **S30** remplacement — M : `:user-invalid` (css) [2] ; A : `(?<!user-):invalid\b` (css) [0]
- **S31** présence — M : `light-dark\(` (css) [13]

Sélecteurs « page » de S17 (`S17_PAGE_SELECTORS` de shared/bonnes-pratiques-grilles.mjs), par catégorie ; chacune
suit la largeur de l'écran, et non celle d'un conteneur :

- coque de l'app, qui suit l'écran et donne leur largeur aux zones (barre latérale, barres du haut, d'onglets et de
  filtres, colonne de contenu, barre d'action de page, titre de la barre du haut, bascule téléphone / ordinateur) :
  `.actionbar`, `.actionbar .row-nw .btn`, `.actionbar.adm-actionbar`, `.adm-actionbar .btn.icon-btn`,
  `.adm-actionbar-btns`, `.adm-actionbar-btns > .btn`, `.admin-editor`, `.app`, `.app .page-head h1`,
  `.app .pc-home .page-head h1`, `.appbar`, `.appbar .brand`, `.appbar .brand > small`, `.appbar .brand > span`,
  `.content`, `.content.no-tabbar`, `.only-desktop`, `.only-mobile`, `.scopebar`, `.scopebar-in`, `.side-foot`,
  `.side-label`, `.side-nav`, `.side-nav a`, `.side-nav a.active`, `.side-nav a.active svg`, `.side-nav a:hover`,
  `.side-version`, `.sidebar`, `.sidebar .brand`, `.tabbar`, `:root:has(.tabbar)` ;
- coque de /promo, même rôle (barre latérale, tiroir, barre du haut) : `.pr`, `.pr-chip-etat`, `.pr-contenu`,
  `.pr-fil > span`, `.pr-fil a`, `.pr-menu-ouvert .pr-side`, `.pr-menu-ouvert .pr-voile`, `.pr-seul-mobile`, `.pr-side`,
  `.pr-tb`, `.pr-tb-l` ;
- authentification, mise en page de l'écran entier (colonne du formulaire, panneau latéral) : `.auth`, `.auth-aside`,
  `.auth-aside .em`, `.auth-aside h2`, `.auth-main` ;
- pages publiques, sections et enveloppes pleine largeur (accueil, /test-accueil, /fonctionnalites, liste d'attente,
  inscription, en-tête public) : `.fx .lp-brand`, `.fx .lp-brand > span`, `.fx .lp-login`, `.fx .lp-top-row`,
  `.fx-hero-in`, `.fx-wrap`, `.lp-act`, `.lp-feat`, `.lp-feat.rev .lp-ft`, `.lp-foot-in`, `.lp-founder`, `.lp-hero`,
  `.lp-hero .lp-shot`, `.lp-hero-in`, `.lp-lead`, `.lp-nav`, `.lp-nav.fx-nav`, `.lp-nav.fx-nav a`, `.lp-sec`,
  `.lp-steps`, `.lp-top .brand > span`, `.lp-wrap`, `.lw-aside`, `.lw-main`, `.ta-bn-chiffres`, `.ta-bn-ligne`,
  `.ta-bn-ligne:first-child`, `.ta-bn-mot`, `.ta-bn-n`, `.ta-bn-texte`, `.ta-fn h2`, `.ta-fn-etape`, `.ta-fn-legende p`,
  `.ta-fn-moniteur`, `.ta-fn-scene`, `.ta-pb`, `.ta-pb-in`, `.ta-pb-lead`, `.ta-pd h2`, `.ta-pd-app`,
  `.ta-pd-app-txt b`, `.ta-pd-in`, `.ta-pd-lanceur`, `.ta-pd-lead`, `.ta-pd-marque`, `.ta-pd-scene`, `.ta-pd-texte`,
  `.ta-pm h2`, `.ta-pm-in`, `.ta-wrap`, `.wz-aside`, `.wz-cta-in`, `.wz-icon-btn.wz-recap-open`, `.wz-main`,
  `.wz-recap-open` ;
- calques posés sur l'écran (position fixe ou couche du dessus), qu'aucune zone ne contient (feuille, fenêtre, panneau
  de compte, panneau des notifications, toast, bandeau) : `.acc-panel`, `.acc-panel-head`, `.adm-user-sheet`,
  `.confirm-actions > .btn`, `.confirm-sheet`, `.consent`, `.notif-foot`, `.notif-pop`, `.notif-pop::backdrop`,
  `.notif-pop[data-anchored]`, `.notif-scrim`, `.pc-sheet-actions`, `.sheet`, `.sheet-back`, `.sheet-head`,
  `.sheet::before`, `.toast`, `.wz-time-sheet`, `.wz-time-sheet .wz-time`, `.wz-time-sheet[open]` ;
- typographie de base, taille des titres selon l'écran (titre de feuille compris, aligné sur h2) : `.sheet-title`,
  `h1`, `h2`.

Une mesure ne remplace pas la relecture : la colonne « vérification » dit ce que la review contrôle en plus (bonne
balise, repli présent, usage justifié).

## 5. Grille de l'app (mobile/)

### 5.1 Points

| id | point | faire / ne pas faire | source | vérification | état |
|---|---|---|---|---|---|
| A01 | Stack à jour | Faire : dernier SDK Expo, avec React et React Native qu'il fixe (`npx expo install --check`). Ne pas faire : rester un SDK en arrière. | [Expo : mise à jour du SDK](https://docs.expo.dev/workflow/upgrading-expo-sdk-walkthrough/), [expo/skills](https://github.com/expo/skills) | mesure | adopté |
| A02 | `Pressable` | Faire : `Pressable` pour toute zone touchable. Ne pas faire : `TouchableOpacity`, `TouchableHighlight`, `TouchableWithoutFeedback`, `TouchableNativeFeedback`. | [React Native](https://reactnative.dev/docs/pressable), [Callstack](https://github.com/callstackincubator/agent-skills) | `no-restricted-imports`, mesure | adopté |
| A03 | `expo-image` | Faire : `Image` d'`expo-image` (cache, formats modernes, transitions). Ne pas faire : `Image` de `react-native`. | [Expo Image](https://docs.expo.dev/versions/latest/sdk/image/), [expo/skills](https://github.com/expo/skills) | `no-restricted-imports`, mesure | adopté |
| A04 | Composants fonctions | Faire : composants fonctions et hooks. Ne pas faire : `class … extends Component` (une limite d'erreur passe par celle d'Expo Router). | [react.dev](https://react.dev/reference/react/Component) | mesure | adopté |
| A05 | TypeScript strict | Faire : `"strict": true` dans `mobile/tsconfig.json`. Ne pas faire : le retirer ou désactiver une de ses options. | [TypeScript](https://www.typescriptlang.org/tsconfig/#strict) | mesure, `npm run typecheck`, relecture (aucune option de `strict` désactivée) | adopté |
| A06 | Animations | Faire : `react-native-reanimated` (animations sur le fil UI). Ne pas faire : `Animated` de `react-native`. | [Reanimated](https://docs.swmansion.com/react-native-reanimated/), [Callstack](https://github.com/callstackincubator/agent-skills) | `no-restricted-imports`, mesure | adopté |
| A07 | Listes longues | Faire : `List` de `mobile/src/ui/list.tsx` (FlashList v2, liste recyclée) pour toute liste de données ; règles de cellule au §8.2. Ne pas faire : `FlatList`, `SectionList`, `VirtualizedList` de react-native ; `ScrollView` + `map` sur une liste longue. | [FlashList](https://shopify.github.io/flash-list/), [Callstack](https://github.com/callstackincubator/agent-skills) | mesure, relecture | adopté |
| A08 | Pas de `any` | Faire : type précis, `unknown` réduit par un garde de type (`catch (e)` sans annotation). Ne pas faire : `any`, `as any`, `catch (e: any)`. | [typescript-eslint](https://typescript-eslint.io/rules/no-explicit-any/), [CONVENTIONS](CONVENTIONS.md#typescript-et-react-site-et-app) | `@typescript-eslint/no-explicit-any`, mesure | adopté |
| A09 | Pas de `forwardRef` | Faire : React 19, `ref` passée comme une prop. Ne pas faire : `forwardRef` / `React.forwardRef`. | [React 19 : ref comme prop](https://react.dev/blog/2024/12/05/react-19#ref-as-a-prop), [react.dev](https://react.dev/reference/react/forwardRef) | `no-restricted-syntax`, mesure | adopté |
| A10 | Scripts de WebView modernes | Faire : `const`/`let`, fonctions fléchées dans les scripts injectés dans une WebView (WebView système à jour). Ne pas faire : `var`, style ES5. | [MDN let](https://developer.mozilla.org/en-US/docs/Web/JavaScript/Reference/Statements/let), [react-native-webview](https://github.com/react-native-webview/react-native-webview/blob/master/docs/Guide.md) | mesure (le lint ne voit pas l'intérieur des chaînes) | adopté |

Sources générales de la grille : [Callstack, react-native-best-practices](https://github.com/callstackincubator/agent-skills),
[expo/skills](https://github.com/expo/skills),
[Vercel, react-best-practices](https://github.com/vercel-labs/agent-skills),
[react.dev, React Compiler](https://react.dev/learn/react-compiler).

### 5.2 Mesures (app)

Fichiers : `mobile/src/**/*.{ts,tsx}` hors `mobile/src/core/`, tests compris. « Noms importés de react-native » = chaque
nom entre accolades d'un import de `'react-native'`, sur plusieurs lignes, y compris quand l'accolade suit un import par
défaut (`import RN, { … } from 'react-native'`) ; `type X` et `X as Y` comptent pour X. Une règle qui porte sur un nom
s'applique à chacun de ces noms. Un import par défaut ou en espace de noms (`import RN from`, `import * as RN from`) est
lu aussi : ses usages `RN.X` comptent pour X. Dépendances = `dependencies` + `devDependencies` de `mobile/package.json`.

Comptes sur 2666f05e entre crochets.

- **A01** — majeure d'`expo` ≥ 58, majeure de `react` ≥ 19 et version de `react-native` ≥ 0.88 : adopté ; majeure d'`expo` = 57 : partiel ; sinon absent. Seuils remontés dans ce document à chaque nouveau SDK Expo. [~58.0.26, 19.3.0, 0.88.1]
- **A02** remplacement — M : `<Pressable\b` [144] ; A : noms importés de react-native qui commencent par `Touchable` [0]
- **A03** remplacement — M : `from\s*['"]expo-image['"]` [19] ; A : nom `Image` importé de react-native [0]
- **A04** interdit — A : `\bextends\s+(?:React\.)?(?:Pure)?Component\b` [0]
- **A05** — `compilerOptions.strict` vaut `true` dans `mobile/tsconfig.json`, lu en JSONC (commentaires et virgules finales
  tolérés) : adopté ; sinon absent ; fichier illisible : erreur du script [true]
- **A06** — A : nom `Animated` importé de react-native [0] ; adopté si A = 0 ; partiel si A ≥ 1 et `react-native-reanimated` dans les dépendances [oui] ; absent sinon
- **A07** — A : noms `FlatList`, `SectionList`, `VirtualizedList` importés de react-native [0] ; M : `from\s*['"](?:@shopify/flash-list|@legendapp/list)['"]` [2] ; adopté si A = 0 et M ≥ 1 ; partiel si A ≥ 1 ; absent si A = 0 et M = 0
- **A08** interdit — A : `:\s*any\b|\bas\s+any\b|<any>|\bany\[\]` [0]
- **A09** interdit — A : `\bforwardRef\b` [0]
- **A10** — A : `\bvar\s+[\w$]` [0] (le lint interdit `var` dans le code mais ne lit pas les scripts injectés en chaîne) ; adopté si A = 0, partiel si 1 ≤ A ≤ 9, absent si A ≥ 10

## 6. Règles ESLint

### Communes au site et à l'app

| règle ou jeu | bloque |
|---|---|
| `@eslint/js` `recommended`, `no-var`, `prefer-const` | la syntaxe d'avant ES2015, les erreurs courantes |
| `typescript-eslint` `strict` (sans typage) | `any` explicite, assertion non nulle `!`, variable inutilisée, `delete` dynamique, `void` mal placé |
| `eslint-plugin-react-hooks` `configs.flat.recommended`, plus `exhaustive-deps`, `incompatible-library` et `unsupported-syntax` passées en erreur | hook hors composant (`rules-of-hooks`), dépendances d'effet (`exhaustive-deps`), bibliothèque incompatible avec la mémoïsation (`incompatible-library`), syntaxe que le React Compiler ne sait pas compiler (`unsupported-syntax`), et règles du React Compiler : `static-components`, `use-memo`, `preserve-manual-memoization`, `immutability`, `globals`, `refs`, `set-state-in-effect`, `error-boundaries`, `purity`, `set-state-in-render`, `config`, `gating` ([doc](https://react.dev/reference/eslint-plugin-react-hooks), [pas besoin d'effet](https://react.dev/learn/you-might-not-need-an-effect)) |
| `depend/ban-dependencies` | une dépendance remplaçable par du natif ([e18e](https://github.com/es-tooling/eslint-plugin-depend)) |
| `@eslint-community/eslint-comments/require-description` | un `eslint-disable` sans `-- pourquoi` (§8.6) |
| `@eslint-community/eslint-comments/no-unlimited-disable` | un `eslint-disable` sans règle nommée, de ligne ou de fichier (§8.6) |
| `unicorn/prefer-at`, `prefer-string-replace-all`, `prefer-includes`, `prefer-object-from-entries`, `prefer-date-now`, `prefer-keyboard-event-key`, `prefer-query-selector`, `prefer-dom-node-append`, `prefer-add-event-listener`, `prefer-modern-dom-apis` | les API anciennes quand une API moderne existe ([unicorn](https://github.com/sindresorhus/eslint-plugin-unicorn)) |

Le React Compiler n'est pas activé ; ses règles préparent le code à l'être.

### Site (`cm/eslint.config.js`)

- Portée : `src/**/*.{ts,tsx}` (globales du navigateur, `src/core` compris) et `src/**/*.css` (langage `css/css`).
  Hors portée : `scripts/`, `vite.config.ts`, `dist/`, `dist-ssr/`, `public/`.
- `css/use-baseline` avec `available: "widely"` : une propriété, une valeur, un sélecteur ou une fonction CSS qui n'est
  pas « Widely available » est une erreur, sauf dans un `@supports` qui la teste ([doc](https://github.com/eslint/css/blob/main/docs/rules/use-baseline.md)).
  Exceptions : §8.7.
- `tsconfig.json` en `lib: ES2022` (pour `.at()` et `.replaceAll()`), `target` inchangé : aucun effet sur le code produit.
- Directive `eslint-disable` inutile (aucune violation sur la ligne) : avertissement d'ESLint, sans bloquer (§7).

### App (`mobile/eslint.config.mjs`)

- Portée : `src/**/*.{ts,tsx}`. `src/core` ignoré (même code que `cm/src/core`, lint côté site ; on corrige dans
  `shared/cm-core`). Hors portée : `plugins/`, `scripts/`, `app.config.js`.
- `no-restricted-imports` : `Animated` (→ Reanimated), `TouchableOpacity`, `TouchableHighlight`,
  `TouchableWithoutFeedback`, `TouchableNativeFeedback` (→ `Pressable`), `Image` (→ `expo-image`) de `react-native`.
- `no-restricted-syntax` : `forwardRef(…)` et `React.forwardRef(…)` (React 19 : `ref` est une prop).
- `linterOptions: { reportUnusedDisableDirectives: 'error' }` : une directive `eslint-disable` inutile (aucune violation
  sur la ligne) fait échouer `npm run lint`. Elle ne se gèle pas (ESLint ne gèle que les messages d'une règle) : on la
  retire.

## 7. Stock gelé

Stock gelé restant : violations enregistrées par `eslint --suppress-all` dans `cm/eslint-suppressions.json` et
`mobile/eslint-suppressions.json` (clé = chemin du fichier, puis règle, puis compteur) et pas encore corrigées. Chiffres
du tableau sur ad34ca00 ; chiffres à jour : `node shared/bonnes-pratiques.mjs score`.

| | total | fichiers | principales règles |
|---|---|---|---|
| site | 0 | 0 | aucune : fichier de suppressions vide |
| app | 0 | 0 | aucune : fichier de suppressions vide |

- `react-hooks/exhaustive-deps`, `incompatible-library` et `unsupported-syntax` sont sous le cliquet comme les autres
  règles : site 0, 0 et 0 violations gelées ; app 0, 0 et 0.
- Directives `eslint-disable` devenues inutiles (aucune violation sur la ligne) : site 0, une nouvelle est signalée en
  avertissement par `npm run lint` sans le faire échouer ; app 0, une nouvelle fait échouer le lint (§6).
- On ne gèle jamais une violation nouvelle : `--suppress-all` n'est permis que sur le chemin d'un fichier déplacé
  (§8.5), jamais sur tout l'arbre.
- On n'édite jamais un fichier de suppressions à la main.

## 8. Procédures

### 8.1 Sur une branche : ses violations, rien d'autre

- Une branche corrige **ses** violations, jamais celles des autres fichiers : pas de nettoyage au passage, qui crée des
  conflits avec les branches en cours.
- Comptent comme les siennes : une violation qui apparaît dans un composant ou une fonction que la branche modifie (par
  exemple révélée par une règle du React Compiler qui analyse tout le composant), et les violations gelées du code
  qu'elle extrait vers un autre fichier ([§8.5 bis](#85-bis-code-extrait-vers-un-autre-fichier)).
- `npm run lint` ne bloque pas une branche qui corrige par hasard une violation gelée (`--pass-on-unpruned-suppressions`).
  L'étape CI « Suppressions à jour » le signale sans échouer.
- Le compteur d'une règle a monté dans un fichier qui avait déjà des violations gelées : ESLint liste **toutes** les
  occurrences de cette règle dans le fichier, il ne sait pas laquelle est nouvelle. On retire seulement celle qu'on a
  ajoutée ou révélée (voir `git diff` et le composant touché).

### 8.2 Corriger une violation gelée

1. Corriger le code.
2. `npm run lint` : passe (code 0).
3. `npm run lint:prune` : le compteur baisse (entrée retirée à zéro).
4. Commiter le fichier de suppressions avec la correction.

`set-state-in-effect`, état qui suit une entrée : setState au rendu sous `if (useChanged(a, b))` (vrai si une valeur
change, pas au montage) ou `useChangedOrMount` (aussi au montage), de `cm/src/hooks.ts` et `mobile/src/lib/hooks.ts`.
Comparées par `Object.is` : primitives ou références stables ; objet ou tableau créé au rendu : « Too many re-renders ».
Seuls les setState du composant lui-même ; réseau, DOM, stockage, navigation, refs et minuteurs restent des effets.

`purity`, heure courante : `useNow(ms)` de `cm/src/hooks.ts` ou `useNow(ms, on)` de `mobile/src/lib/hooks.ts` (heure du
montage, puis minuterie ; un avertissement lié à l'heure suit avec au plus `ms` de retard). Heure lue dans un
gestionnaire ou un effet : permise ; heure du montage seule : `useState(() => Date.now())`.

`refs`, valeur qui bouge (chrono) : un état écrit par la minuterie et les gestionnaires ; la ref n'est jamais lue au
rendu.

File partagée hors composant : magasin de module lu par `useSyncExternalStore` (modèle : `mobile/src/lib/news.ts`).

Geste : `usePanGesture` de react-native-gesture-handler, pas `PanResponder`. `immutability` sur un objet natif rendu par
un hook (lecteur expo-video) : une fonction de module l'affecte, appelée dans un effet ou un gestionnaire, avec le
« pourquoi » en commentaire.

Animation (app) : Reanimated, `useSharedValue` lu par `useAnimatedStyle` ; `.get()` et `.set()`, jamais `.value`, et
`.get()` seulement dans un worklet, jamais au rendu. `Easing` de react-native-reanimated ;
`reduceMotion: ReduceMotion.Never` sur chaque animation, `withSequence` et `withRepeat` compris : les animations de l'app
se jouent quel que soit le réglage système de mouvement réduit. Ressort : `mass` explicite (un ressort
`bounciness`/`speed` se convertit par les formules de `SpringConfig.js` de react-native). Fin d'animation : le rappel
appelle le code JS par `scheduleOnRN` de react-native-worklets, sans tester `finished`. Boucle `withRepeat(…, -1)` d'un
composant qui reste monté : arrêtée par `cancelAnimation` à la fin de son usage et dans le nettoyage de son effet.

Liste (app) : toute liste de données passe par `List` de `mobile/src/ui/list.tsx` (FlashList v2 de
`@shopify/flash-list`, sans maintien de position, défilement retrouvé au retour sur l'écran), jamais par `FlatList`.
Props à ne pas poser (FlatList ou FlashList v1) : `estimatedItemSize`, `columnWrapperStyle`, `initialNumToRender`,
`windowSize`, `removeClippedSubviews`. Plusieurs sortes de lignes (en-tête de groupe, carte) : `getItemType`. La liste
recycle ses cellules : `recyclingKey` sur l'`Image` d'expo-image, sinon l'image de la ligne précédente reste affichée
pendant le chargement ; état local d'une cellule en `useRecyclingState(…, [id])` de `@shopify/flash-list`, ou remonté
dans l'écran et rangé par id s'il doit survivre à la sortie de la cellule (réponse en cours : `useCommentDrafts` de
`mobile/src/features/insights/CommentCard.tsx`) ; jamais de `key` posée dans `renderItem`, qui démonte la cellule au
lieu de la recycler. `gap` du conteneur ignoré : espacement par marge ou padding de la cellule (grille à deux colonnes :
padding du côté intérieur de chaque colonne), ou par `ItemSeparatorComponent`. Trait d'un pixel entre les lignes :
`CellDivider` dans la cellule (même hauteur sur la dernière ligne), jamais en `ItemSeparatorComponent` : FlashList garde
la mesure d'une cellule dont la hauteur change d'un pixel physique ou moins (`areDimensionsEqual`), et le trait ajouté à
l'ancienne dernière ligne quand la page suivante arrive décalerait les cellules d'après. Liste dans une feuille qui suit la hauteur de son contenu : `style={{ flex: -1 }}` (FlashList pose
`flex: 1` sur sa vue), avec un `minHeight` si la feuille peut se remplir.

Faux positif prouvé du React Compiler sur un appel impur exécuté seulement dans un gestionnaire : fonction de module
appelée dans ce gestionnaire, jamais au rendu. Ne s'étend pas à une lecture au rendu : la fonction de module la
cacherait au compilateur.

### 8.3 Cliquet

`node shared/bonnes-pratiques.mjs cliquet --base origin/master` compare chaque fichier de suppressions à celui de la
base (`git show <base>:…`) et refuse :

- une entrée nouvelle (fichier ou règle absent de la base) ;
- un compteur en hausse, règle par règle.

Pour ces deux refus, il cite le fichier, la règle et les deux compteurs. Il accepte une baisse et un fichier de
suppressions absent de la base, ou absent de l'arbre (le lint échoue alors sur tout le stock).

Fichier renommé :

- renommage détecté par git : un seul diff entre la base et l'arbre de la branche
  (`git -c diff.renameLimit=0 diff -M --name-status <base>`), pas commit par commit ; git reconnaît un renommage si le
  fichier reste semblable à 50 % au moins entre la base et l'arbre. Accepté si aucun compteur par règle ne monte entre
  l'ancienne et la nouvelle entrée ;
- sinon, repli : un fichier ajouté n'est apparié à un fichier supprimé que s'ils sont les seuls, l'un parmi les fichiers
  ajoutés, l'autre parmi les fichiers supprimés, à porter ce nom de base (`Liste.tsx` déplacé dans un autre dossier ;
  `.ts` ↔ `.tsx` permis) ; plusieurs fichiers ajoutés ou supprimés de même nom de base (`index.tsx`, `styles.css`) :
  pas de paire. Compteurs comparés règle par règle dans la paire ;
- sinon : refus. Faire la réécriture dans une autre PR que le déplacement, ou corriger les violations du nouveau
  fichier au lieu de les geler (§8.5) ;
- l'ancien chemin d'un fichier renommé ou d'une paire est resté dans le fichier de suppressions à côté du nouveau :
  refus « entrée d'un fichier renommé » (il cite les deux chemins, la règle et le compteur gelé sous l'ancien chemin ;
  `npm run lint:prune` le retire).

Étape CI « Cliquet » : bloquante.

### 8.4 Conflit sur `eslint-suppressions.json` au merge de master

1. Garder la version de master du fichier en conflit (merge de master dans la branche : `git checkout --theirs
   cm/eslint-suppressions.json`, ou `mobile/…`).
2. `npm run lint` dans la partie concernée.
3. Corriger les violations nouvelles de la branche, jamais les geler.
4. `npm run lint:prune`, puis `git add` du fichier et fin du merge.
5. Si la branche avait déplacé des fichiers, refaire §8.5 pour eux.

### 8.5 Fichier déplacé

Les clés sont des chemins : un `git mv` laisse les violations gelées sous l'ancien chemin, et le nouveau échoue au lint.

1. `git mv ancien nouveau`.
2. `npx eslint --suppress-all <nouveau chemin>`, lancé dans `cm/` ou `mobile/`, chemin relatif à ce dossier (ce
   chemin seulement : jamais l'arbre entier).
3. `npm run lint:prune` : retire l'entrée de l'ancien chemin.
4. Aucun compteur par règle ne monte entre l'ancienne et la nouvelle entrée : le cliquet passe. Un compteur qui monte
   veut dire que le déplacement a ajouté une violation : la corriger.

Le cliquet compare la base à l'arbre de la branche en un seul diff : le déplacement passe si le fichier reste
semblable à 50 % au moins (renommage reconnu par git) ou si la paire de même nom de base s'applique (§8.3). Sinon, faire
la réécriture dans une autre PR que le déplacement (un découpage : dans la PR suivante, §8.5 bis), ou corriger les
violations du nouveau fichier au lieu de les geler.
Mettre le déplacement dans son propre commit, sans autre modification que la mise à jour des fichiers de suppressions,
garde un historique lisible (`git log --follow`), sans effet sur le cliquet.
Les étapes de migration d'ARCHITECTURE §7 qui déplacent des fichiers suivent cette procédure.

### 8.5 bis Code extrait vers un autre fichier

Découpage d'un composant, sous-composant sorti dans son fichier : les violations gelées du code extrait ne le suivent
pas (compteurs par chemin), le nouveau fichier échoue au lint et le cliquet refuse de les y geler, hors déplacement
reconnu dans la même PR, où git peut apparier l'ancien fichier au code extrait. Vers un fichier existant qui a déjà des
violations gelées de la même règle, son compteur monte : mêmes règles, on les corrige. Elles comptent comme celles de
la branche :

1. Les corriger dans le fichier d'arrivée.
2. `npm run lint:prune` : baisse les compteurs du fichier d'origine.
3. `npm run lint` et le cliquet passent ; le fichier de suppressions se commite avec la correction (§8.2).

Déplacer et découper dans la même PR n'est permis que si le cliquet reconnaît encore le déplacement entre la base et
l'arbre final (§8.3 : fichier semblable à 50 % au moins, ou paire de nom de base unique) ; sinon le découpage passe
dans la PR suivante.

Si la correction est trop large, ne pas extraire : le code reste dans le fichier d'origine (déplacé tel quel par §8.5
si besoin) ; le découpage se fait dans le lot qui corrige la règle (§8.9) ou dans la PR qui suit ce lot. Une
extraction exigée par une étape d'ARCHITECTURE §7 (`MoreMenu` à l'étape 5) ne se reporte pas : le lot de la règle passe
avant l'étape (§8.9), ou l'étape corrige les violations du code extrait.

### 8.6 `eslint-disable`

- Dernier recours, sur une ligne : `// eslint-disable-next-line <règle> -- <pourquoi>` (CSS :
  `/* eslint-disable-next-line <règle> -- <pourquoi> */`).
- La description après `--` est obligatoire et suit [CONVENTIONS « Commentaires »](CONVENTIONS.md#commentaires) : le
  « pourquoi » non évident, sans date ni historique. `require-description` la vérifie dans les `.ts` et `.tsx` ; dans
  le CSS, elle se contrôle en relecture.
- Directive sans règle nommée (`// eslint-disable-line`, `/* eslint-disable */`) : bloquée par `no-unlimited-disable`
  dans les `.ts` et `.tsx` ; dans le CSS, contrôlée en relecture.
- Jamais de `/* eslint-disable <règle> */` de fichier entier, même avec sa règle : contrôlé en relecture (aucune règle
  ne l'interdit).
- Directive devenue inutile : on la retire (app : le lint échoue ; site : avertissement, §7).

### 8.7 `css/use-baseline` : exceptions et `@supports`

Propriétés, valeurs et règles @ permises hors `@supports` (`allowProperties`, `allowPropertyValues`, `allowAtRules` de
`cm/eslint.config.js`) : un navigateur qui ne les connaît pas les ignore sans casser la page.

| permis | sans la fonction |
|---|---|
| `accent-color` | cases et radios gardent la couleur du système |
| `overscroll-behavior`, `overscroll-behavior-x` | le défilement s'enchaîne normalement avec la page |
| `resize` | Safari iOS garde la taille du champ |
| `scrollbar-width` | barre de défilement par défaut |
| `user-select` | le texte reste sélectionnable |
| `font-family: ui-monospace` | la pile de polices passe à la suivante |
| `@starting-style` | l'élément paraît directement dans son état final, sans transition d'entrée |

Une nouvelle exception s'ajoute à la configuration et à ce tableau dans la même PR, avec son effet sans la fonction.
`@starting-style` est dans `allowAtRules` : `css/use-baseline` le signale même dans un `@supports`.

Correction d'une fonction hors Baseline sans changer le rendu des navigateurs cibles ni ajouter de repli : déclaration
non préfixée dans un `@supports` qui la teste, placé juste après sa règle, préfixe `-webkit-` laissé dans la règle là
où il y est (`backdrop-filter`, `background-clip: text`, `field-sizing`) ; `clip` → `clip-path: inset(50%)` ;
`:fullscreen` : règles enveloppées telles quelles dans `@supports selector(:fullscreen)` ; `word-break: break-word` →
`overflow-wrap: anywhere`.

Formes de `@supports` acceptées par la règle : une condition par fonction utilisée, par exemple
`@supports (anchor-name: --a) and (position-anchor: --a) and (top: anchor(bottom))` et, imbriqué dans ce bloc,
`@supports (position-try-fallbacks: flip-block)`, `@supports selector(:popover-open)`,
`@supports selector(::view-transition-group(root))` (pseudo-éléments des View Transitions ;
`@supports (view-transition-name: none)` autour de `::view-transition-group(…)` reste signalé),
`@supports (color: light-dark(#000, #fff))`, `@supports (text-wrap-style: balance)` et
`@supports (text-wrap-style: pretty)` (la condition teste la propriété que le bloc déclare : `@supports (text-wrap: …)`
autour de `text-wrap-style` reste signalé).

`anchor()` n'est reconnu par la règle que pour la propriété testée (`top`) : sur une autre propriété, il s'écrit dans
une fonction mathématique (`right: max(8px, anchor(right))`, `left: calc(anchor(left) + 32px)`), qui est aussi la forme
du décalage ou de la marge au bord de la fenêtre.

Barre de défilement cachée (S19) : `scrollbar-width: none` dans la règle, et le repli des moteurs qui ne connaissent pas
les propriétés standard dans `@supports not (scrollbar-color: auto) { X::-webkit-scrollbar { display: none } }`, au
premier niveau du fichier ou dans un `@media`, jamais imbriqué dans une règle de style (erreur d'analyse du lint). Hors
de ce repli, `::-webkit-scrollbar` compte dans la mesure A de S19 (§4.2).

### 8.7 bis Couches CSS et champs invalides (site)

Ordre des couches (S23) : celui de leur première mention dans tout le CSS de la page, dans l'ordre de chargement des
fichiers. `@layer reset, base;` en tête de `cm/src/styles.css` ne le fixe que si aucun fichier chargé plus tôt (comme
`admin.css`) ne nomme une couche : on n'en nomme aucune ailleurs, une couche nouvelle s'ajoute à cette déclaration.
Toute règle hors couche, même un sélecteur d'élément ou `:where()`, l'emporte sur les règles de `reset` et `base`, quelle
que soit leur spécificité (déclarations sans `!important`).

Champs invalides (S30) : `.input:user-invalid:not([aria-invalid]), .textarea:user-invalid:not([aria-invalid])` prend la
bordure `--danger`. La règle tient si chaque champ suit ces conventions :

- un champ validé en JS porte toujours `aria-invalid`, sous forme de booléen (`aria-invalid={!!err}`) : l'attribut est
  présent même sans erreur, ce qui sort le champ de cette règle ;
- `aria-invalid={false}` seulement pour un champ dont toute valeur affichée est valable pour l'app (bornes corrigées
  par le code ; un `step` qui ne règle que le pas des flèches n'est pas une contrainte) ; un champ où une valeur tapée
  peut rester fausse (décimale dans un nombre entier) n'a pas `aria-invalid` et garde le contour rouge de
  `:user-invalid` ;
- un champ vidé par le code après une interaction est remis à zéro : `form.reset()` si le formulaire n'a aucun autre
  champ non contrôlé, sinon une `key` qui remonte le champ ;
- jamais `:invalid` nu.

### 8.7 ter Feuille modale (site)

Toute fenêtre modale du site est un `<dialog>` ouvert par `showModal()` (S16), d'après les guides `dialog` et
`prevent-page-scroll-under-modal-dialog` :

- feuille, fenêtre, demande de confirmation : `Sheet` de `cm/src/components/ui.tsx` (API : `title`, `onClose`,
  `labelledBy`, `describedBy`, `role`, `initialFocus`, `className`, `locked`). Le `<dialog>` porte la classe
  `sheet-back`, le rôle (`alertdialog` seulement s'il est demandé), le nom et la description ; la boîte visible est la
  `div.sheet` à l'intérieur, qui reçoit le focus à l'ouverture (sinon `initialFocus`) ;
- titre : un `h1` (premier titre de la fenêtre, même niveau dans toutes les modales), à l'allure d'un `h2` par sa
  classe (`.sheet-title`, `.acc-panel-title`, `.wz-sheet-title` et `.wz-time-title` de la liste d'attente), jamais par
  un sélecteur de balise ;
- autre modale (fiche compte, visionneuse plein écran) : un `<dialog>` rendu dans `<body>` par un portail, ouvert par
  `showModal()` dans un effet ; avec le plein écran, seulement après la promesse de `requestFullscreen()` (le plein écran
  met `<html>` dans la couche du dessus), et fermée avec lui (`fullscreenchange`) ;
- CSS : la classe du `<dialog>` figure dans la remise à zéro des styles du navigateur de `cm/src/styles.css`
  (`:is(.sheet-back, .acc-panel-back, .vfull)` et son `::backdrop`), avec `overflow: hidden` (jamais `visible` :
  `overscroll-behavior` ne s'applique qu'à un conteneur de défilement) ; `display` d'auteur seulement sur `[open]` (une
  fenêtre fermée resterait affichée) ; pas de `z-index` (la couche du dessus l'ignore) ;
- Échap : natif, sans gestionnaire de touche. La fenêtre fermée par le navigateur envoie `close`, qui appelle `onClose`
  (ignoré si la fenêtre a été rouverte entre-temps : effet rejoué par React en développement). `cancel` et `close` d'une
  fenêtre ouverte par-dessus remontent l'arbre React à travers les portails : chaque gestionnaire ne traite que les
  siens (`e.target === e.currentTarget`). Une visionneuse peut prendre `cancel` pour fermer aussi le plein écran ;
- feuille gardée (envoi en cours, suppression du compte, programmation d'une série Proto Cut) : `locked`, rendu en
  `closedby="none"` (ni Échap ni clic à côté) ; l'appelant garde son `onClose` qui refuse. Repli des navigateurs sans
  `closedby` : `cancel` refusé, et la fenêtre fermée de force au 2ᵉ `cancel` sans geste est rouverte tant que le parent
  la rend. Une tentative de fermeture vue par `Sheet` (clic à côté, ✕, `cancel` refusé ou fermeture forcée) affiche
  pourquoi la fenêtre reste ouverte, en bas de la feuille, dans une zone `role="status"` présente tant qu'elle est
  gardée. Échap avec `closedby="none"` n'envoie aucun `cancel` : il n'est pas signalé (un écouteur `keydown` serait le
  gestionnaire d'Échap que le guide exclut) ;
- fermeture : `dialog.close()` (au démontage, dans le nettoyage de l'effet) rend le focus à l'élément d'origine ; aucun
  `focus()` écrit pour ça. Une fenêtre retirée du document encore ouverte ne le rendrait pas ;
- défilement de la page sous la modale : `dialog:modal { overscroll-behavior: contain }` et
  `dialog::backdrop { overflow: hidden; overscroll-behavior: contain }`, plus `overscroll-behavior: contain` sur la zone
  qui défile (`.sheet`, `.acc-panel`). Amélioration progressive, sans test de fonction (`@supports` répond oui même là
  où un conteneur sans débordement l'ignore) ; jamais `overflow` ni `position: fixed` sur `html` ou `body` ;
- couche du dessus : pendant une modale, tout élément hors d'elle (message « Enregistré », menu d'actions, bandeau) est
  inerte et dessous ; ce qui doit rester utilisable s'affiche dans la fenêtre. `showModal()` ferme les popovers ouverts ;
- bulle de l'assistant cachée par `body:has(> .sheet-back, > .acc-panel-back, …, .vfull)` : une nouvelle modale garde
  une de ces classes, ou s'ajoute à ce sélecteur.

### 8.7 quater Panneau non modal (site)

Menu, panneau ou petite fenêtre qui s'ouvre sous un bouton sans bloquer la page (S24, S25) : `usePopover(ref, open,
options)` de `cm/src/components/popover.ts`, qui rend la valeur de l'attribut `popover` du panneau (`'auto'`, ou
`undefined` sans la fonction). Exemples : `ActionMenu`, `NotificationBell`, `scope-pop` de `Layout.tsx`, `pr-pop-panel`
de `Promo.tsx`, `wz-pop` de `Waitlist.tsx`.

- rendu : le panneau n'existe que pendant `open` ; `<div ref={panel} popover={popover} …>`. React 18 rend `popover`
  tel quel (type déclaré dans `popover.ts`) ; pas de prop `popoverTarget` (avertissement de React 18) ni d'`onToggle`
  (non branché sur un `div`) : le hook écoute `toggle` lui-même ;
- invoqueur : `trigger` est le `<button>` qui ouvre le panneau. Avec le popover natif, le hook lui pose
  `popovertarget` (`setAttribute`, l'`id` du panneau, créé s'il manque), après la tâche du clic d'ouverture (posé
  pendant, l'activation du clic refermerait aussitôt le panneau montré par `showPopover()`) ; il le retire à la
  fermeture. Un appui sur le bouton ne compte donc pas comme un clic dehors, son clic referme le panneau. Une autre
  zone n'est jamais `trigger` : un clic sur une autre puce de la barre de filtres ferme le choix des comptes (clic
  dehors) ;
- popover natif : `showPopover()` à l'ouverture ; clic dehors et Échap fermés par le navigateur, l'état React suit par
  `toggle` → `onClose('outside' | 'escape')`. Un appui commencé avant l'ouverture (clic droit, appui long, Ctrl+clic
  sur Mac) : le navigateur prend son relâché pour un clic dehors, le hook rouvre le panneau (`keepOpen`). Le navigateur
  ne ferme qu'au bouton principal : un clic droit ailleurs ferme par le hook ;
- sans popover : écouteurs `pointerdown` dehors (hors `trigger`) et Échap (document), mêmes raisons ;
- position : avec `anchor` et le popover natif, ancrage CSS si `CSS.supports(ANCHOR_SUPPORTS)` (et `FLIP_SUPPORTS`
  avec `flip`) : le JS pose `data-pop-anchor` et `--pop-anchor` sur l'élément de référence, `data-anchored` sur le
  panneau ; les règles du panneau (`[data-anchored]`) sont dans le `@supports` de §8.7. L'ancrage garde 8 px au bord
  droit (`max(8px, anchor(right))`) ; au bord gauche il faudrait `@position-try`, signalé par `css/use-baseline` même
  dans un `@supports` : un panneau ancré qui s'affiche à moins de 8 px du bord gauche (`anchorFits`) repasse en
  position calculée. Sinon position calculée
  (`place` : `{ align, gap, offset }` pour `placePanel`, ou une fonction) écrite dans `--pop-left` / `--pop-top`, relue
  au défilement et au redimensionnement ; `inline` : sans popover, le CSS place le panneau dans son parent (absolu) ;
- CSS : `:where([popover])` remet à zéro le style du navigateur (marge, bordure, couleur, `inset`) ; une règle
  `display` d'auteur l'emporterait sur le masquage du popover fermé, d'où
  `@supports selector(:popover-open) { [popover]:not(:popover-open) { display: none } }` ; règle `[popover]` du
  panneau : `position: fixed` et les variables ; voile d'un volet (cloche sur téléphone) par `::backdrop`, élément de
  voile seulement sans popover (le `::backdrop` d'un popover laisse passer les clics, comme le voile retiré au
  `pointerdown`) ;
- focus : option `initialFocus` (sélecteur d'un élément du panneau), focalisé par le hook juste après
  `showPopover()` ; un `autoFocus` de React joue avant l'affichage du popover et reste sans effet. Échap natif rend le
  focus à l'élément focalisé à l'ouverture ;
- couche du dessus : un popover n'est jamais coupé par un parent (`overflow`, `z-index`) ; `showModal()` ferme les
  popovers ouverts ;
- exception au guide `menu` (`ActionMenu`) : le guide construit le menu sur `focusgroup="menu"` (rôles et flèches
  natifs) et des boutons invoqueurs `commandfor` / `command="toggle-popover"`. `focusgroup` est en disponibilité
  limitée (Chromium seulement) et les commandes d'invocation sont « Newly available », hors de la cible « Widely
  available » ; le guide demande alors un repli pour chacun (rôles `menu` / `menuitem` et flèches en script, polyfill
  des commandes chargé sur test). `ActionMenu` garde donc ce repli comme comportement unique : motif WAI-ARIA du bouton
  de menu (`role="menu"`, `role="menuitem"`, séparateurs en `<hr>`, un seul arrêt de tabulation, ↑ ↓ en boucle, Début / Fin, Échap rend le
  focus au bouton, Tab ferme), et `popovertarget`, livré avec le popover lui-même (même test de fonction), comme
  invoqueur à la place de `commandfor`. À reprendre quand `focusgroup` et les commandes d'invocation seront dans la
  cible.

### 8.7 quinquies Container queries (site)

Un composant se met en page selon la zone qui le contient, la page selon l'écran (S17) :

- zone : élément qui donne sa largeur aux composants, `container: zone / inline-size`. Zones : `.content` (colonne de
  l'app), `.sheet` (feuille et fenêtre), `.acc-panel` (panneau de compte), `.pr-contenu` (/promo), `.fx-wrap`
  (/fonctionnalites, /vision), `.lw-col` (liste d'attente, inscription), `.wz-aside` et `.wz-sheet-in` (récap),
  `.wz-intro-in` (intro de la liste d'attente), `.auth-form` (authentification, parcours), `.lr-zone`
  (en-tête de l'accueil /accueil/result). Sa largeur ne dépend pas de
  son contenu (bloc, élément étiré, largeur posée) : jamais `width: fit-content`, `inline-*`, ni piste de grille
  `auto` ;
- composant : `@container zone (width >= Npx)`. Un composant rendu par un portail n'a que la zone de son calque ;
  sans zone, la requête n'est jamais vraie et le composant garde sa mise en page étroite ;
- mobile first : le style du téléphone est dans la règle de base, et seules des requêtes montantes l'élargissent
  (`width >= N`, ou `width > N` pour le complément exact d'un palier `max-width`), `@media` de page compris ; jamais
  `max-width`, `width <=` ni `width <` ;
- seuil : largeur de la zone au palier d'écran d'origine (ou la plus étroite qu'elle prend au-delà sur ordinateur),
  moins 17 px pour la barre de défilement classique que la zone ne compte pas : une fenêtre d'ordinateur n'est jamais
  plus étroite qu'avec le palier d'écran, barre ou non, et la mise en page large peut arriver plus tôt, dans la bande
  de 17 px ou sur une tablette dont la zone est large. Pour un écran de largeur W, `.content` mesure W − 32 sous
  1024 px, W − 320 de 1024 à 1599 px, W − 352 au-delà ; un seuil de 687 px au plus (largeur de `.content` à 1024 px,
  moins la barre) garde le rendu d'ordinateur ;
- décalage qui suit la barre d'onglets : jetons `--tabbar-space` et `--dock-gap`, posés sur `.app` et remis dans le
  bloc de la coque ; jamais un `@media` dans le composant ;
- `@media` de largeur : sélecteurs de `S17_PAGE_SELECTORS` seulement (§4.2). Une entrée nouvelle (coque,
  authentification, section de page publique, calque) s'ajoute à la liste du script et à celle du doc, dans sa
  catégorie, et se justifie dans la PR ; un composant n'y entre jamais, même posé dans une page.

### 8.8 Erreur dans `cm/src/core`

`cm/src/core` est une copie générée : on ne l'édite jamais. On corrige dans `shared/cm-core/`, puis
`node shared/sync.mjs`, puis `npm run lint:prune` dans `cm/` ; on commite la source, les copies et le fichier de
suppressions ensemble.

### 8.9 Corriger l'existant par lots

- Une PR par lot : une règle ou un petit groupe de règles, ou un point de grille.
- D'abord les dossiers qu'aucune branche ouverte ne touche ; jamais en même temps qu'une étape d'ARCHITECTURE §7 qui
  déplace les mêmes fichiers.
- Le lot finit par `npm run lint:prune`, le cliquet et le score : le stock baisse, le score monte ou reste stable.

## 9. CI

Jobs `cm-web` et `mobile` de `.github/workflows/ci.yml`, après l'installation des dépendances :

| étape | commande | bloquante |
|---|---|---|
| Lint | `npm run lint` | oui |
| Cliquet | `node shared/bonnes-pratiques.mjs cliquet --base <base>` (base de la PR ; push sur master : le commit d'avant ; lancement manuel ou hebdomadaire : `origin/master`) | oui |
| Suppressions à jour | `npm run lint:prune` puis `git diff --exit-code eslint-suppressions.json` | non : signale l'écart dans le résumé du run |
| Test du script | `node --test shared/bonnes-pratiques.test.mjs shared/bonnes-pratiques-grilles.test.mjs` | oui (`cm-web` seulement) |
| Score | `node shared/bonnes-pratiques.mjs score`, dans le résumé du run | non |

En local, avant de rendre une tâche : `npm run lint` dans chaque partie touchée, puis le cliquet depuis la racine.
