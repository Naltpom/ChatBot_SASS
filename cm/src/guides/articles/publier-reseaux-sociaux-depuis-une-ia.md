# MCP pour les réseaux sociaux : publier depuis ChatGPT ou Claude

Un serveur MCP pour les réseaux sociaux permet à un assistant IA comme Claude, ChatGPT ou Mistral d'utiliser ton outil de programmation à ta place : créer et programmer des publications, lire tes statistiques, répondre aux commentaires. Avec celui de Chapote CM, tu écris « programme ma vidéo demain à 18 h sur YouTube et Instagram » (Instagram : bêta Meta), et l'assistant crée la publication dans ton planning, te montre le résumé, puis la programme avec ton accord. Il agit avec tes droits, jamais plus.

## Comment ça marche, en une minute

Le MCP (Model Context Protocol) est un standard ouvert : un service publie une liste d'outils, et ton assistant IA peut s'en servir quand tu le lui demandes. Le connecteur de Chapote CM se trouve à l'adresse `https://cm.chapote.fr/mcp`.

L'assistant ne publie rien lui-même sur Instagram ou YouTube. Il passe par Chapote CM, qui publie à l'heure prévue avec les comptes que tu as déjà reliés, exactement comme si tu avais cliqué dans l'app. La partie technique (adresse, liste complète des outils, exemple pour un agent) est sur la page du [connecteur MCP](/connecteur-mcp).

## Ce que tu peux demander à ton assistant

Les outils du connecteur se répartissent entre Content Manager (planning, publications, statistiques) et Community Manager (commentaires et messages). Quelques demandes concrètes, et ce que l'assistant fait derrière :

| Ta demande | Ce que fait l'assistant |
|---|---|
| « Programme cette vidéo demain à 18 h sur YouTube et Instagram » | Cherche tes comptes, crée la publication, la valide et la programme (Instagram : bêta Meta) |
| « Qu'est-ce qui part cette semaine ? » | Lit le planning de la période |
| « Décale le post de jeudi à 19 h et raccourcis la légende » | Modifie l'heure et le texte d'une publication pas encore partie |
| « Ma vidéo d'hier a échoué sur un réseau, relance-la » | Lit la publication, puis relance la cible en échec |
| « Publie tout de suite celle prévue ce soir » | Publie maintenant une publication programmée |
| « Quelles vidéos ont le mieux marché ce mois-ci ? » | Lit le tableau de bord, les vidéos publiées et leurs chiffres |
| « Écris un sondage Threads pour demain midi » | Crée un texte, un sondage ou un fil et le programme (Threads : bêta Meta) |
| « Montre-moi les commentaires à traiter et propose des réponses » | Lit les commentaires, puis répond, masque ou marque comme lu |
| « Quand quelqu'un écrit GUIDE en commentaire, réponds-lui » | Crée une règle de mots-clés (réponse automatique) |

Avant de créer quoi que ce soit, l'assistant peut demander à Chapote CM quelles natures de publication ton compte peut créer, et sur quels réseaux. Il ne te proposera donc pas un format que ton compte n'a pas.

## Exemple : « programme ma vidéo demain à 18 h sur YouTube et Instagram »

Voici ce qui se passe quand tu envoies cette demande dans Claude ou ChatGPT, avec le lien de ta vidéo :

1. L'assistant liste tes comptes reliés et choisit ta chaîne YouTube et ton compte Instagram.
2. Il crée la publication avec l'adresse de la vidéo, l'heure (demain, 18 h) et ta légende.
3. Il te montre le résumé : comptes, heure, texte. C'est le moment de corriger.
4. Avec ton accord, il valide : Chapote CM télécharge la vidéo, vérifie le fichier pour chaque réseau, puis la programme.
5. Tu retrouves la publication dans ton planning, et tu peux demander plus tard à l'assistant où elle en est.

Point important : **depuis un chat (claude.ai, ChatGPT, Le Chat), la vidéo doit être à une adresse https publique**, ou déjà dans la bibliothèque de Chapote CM. Un agent qui a accès à tes fichiers et à un terminal, comme Claude Code, peut envoyer lui-même une vidéo de ton disque, en morceaux.

## Ce que ça donne réseau par réseau

L'assistant ne peut jamais faire plus que l'app. Il hérite donc de ses limites :

- **YouTube** : Shorts et vidéos partent à l'heure choisie.
- **Instagram, Threads, Facebook** : les publications partent à l'heure choisie pour les comptes de la bêta. L'ouverture à tous attend la validation de Meta.
- **TikTok** : tant que l'audit de TikTok est en cours, la vidéo arrive dans ton app TikTok en brouillon ou publiée en privé, et tu valides la publication toi-même. Détails : [programmer une vidéo TikTok](/guides/programmer-video-tiktok).
- **LinkedIn** : publication sur ton profil personnel.
- **Podcast** : les épisodes se programment dans l'app, pas par l'assistant. Voir [programmer un épisode de podcast](/guides/programmer-episode-podcast).

L'état exact de chaque fonction, réseau par réseau, est sur la page [fonctionnalités](/fonctionnalites), et les formats acceptés sur [types de publication](/types-de-publication).

## Brancher ton assistant

L'adresse à coller est toujours `https://cm.chapote.fr/mcp`. À la connexion, une page de Chapote CM s'ouvre : tu choisis les apps que tu confies (Content Manager, Community Manager) et le niveau, lecture seule ou lecture et actions.

1. **Claude** : Customize → Connectors → « Add custom connector », colle l'adresse, puis autorise l'accès. Possible sur toutes les offres, avec un seul connecteur personnalisé sur l'offre gratuite ([aide d'Anthropic](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp)). La page du connecteur propose aussi un lien qui pré-remplit le formulaire.
2. **ChatGPT** : sur le web, Plugins → « + » → « Add custom MCP server ». D'après l'aide d'OpenAI, c'est réservé aux espaces Business, Enterprise et Edu, où un administrateur crée le connecteur ([aide d'OpenAI](https://help.openai.com/en/articles/12584461-developer-mode-and-mcp-connectors)).
3. **Mistral (Le Chat)** : Connectors → « Add Connector » → onglet du connecteur MCP personnalisé, colle l'adresse, puis connecte-toi par OAuth. Tu peux ensuite laisser chaque fonction en validation manuelle ([documentation de Mistral](https://docs.mistral.ai/le-chat/knowledge-integrations/connectors/mcp-connectors)).
4. **Claude Code** : une commande dans le terminal, `claude mcp add --transport http cm https://cm.chapote.fr/mcp`.
5. **VS Code (Copilot), Cursor, Perplexity** (offres payantes) : un lien d'installation ou l'ajout d'un connecteur distant, détaillés sur la page du [connecteur MCP](/connecteur-mcp).

Gemini et DeepSeek n'acceptent pas encore de connecteur personnalisé.

## Sécurité : tu gardes la main

- **Pas de mot de passe donné à l'IA.** La connexion passe par OAuth : tu te connectes sur la page de Chapote CM, et l'assistant reçoit un jeton d'accès.
- **Jamais plus que toi.** L'assistant agit en ton nom, avec tes droits. Tu peux lui en laisser moins : une seule app, ou la lecture seule.
- **Ton accord avant d'agir.** Les outils qui agissent sont signalés comme tels à l'assistant, et Chapote CM lui demande de te faire confirmer avant de publier, d'annuler ou de supprimer.
- **Révocable à tout moment.** Dans Réglages → IA & MCP, tu vois chaque assistant connecté et le journal de ses appels, sans le contenu échangé. Tu en révoques un, ou tous, et l'accès s'arrête aussitôt.
- **Coupure générale.** L'équipe de Chapote CM peut couper le connecteur pour tout le monde en quelques secondes.

Un assistant peut se tromper d'heure ou de compte : relis toujours le résumé avant de dire oui. Commencer en lecture seule est une bonne façon de tester.

## Ce qui ne marche pas encore

- **Le connecteur n'est pas encore ouvert à tous les comptes.** Il est développé, et l'accès s'ouvre compte par compte. Si l'onglet MCP n'apparaît pas dans Réglages → IA & MCP, il n'est pas encore ouvert pour toi.
- **Pas de fichier de ton ordinateur depuis un chat** : il faut une adresse publique, ou un agent avec un terminal.
- **Pas d'épisode de podcast** par l'assistant.
- **Chapote CM ne crée pas les visuels** : l'assistant programme ce que tu lui donnes.

## Les autres serveurs MCP pour les réseaux sociaux

Plusieurs outils de programmation ont maintenant leur propre serveur MCP. D'après leurs pages publiques, relevées le 11 décembre 2026 :

| Outil | Serveur MCP | Offre nécessaire |
| --- | --- | --- |
| Metricool | Metricool MCP ([tarifs](https://metricool.com/fr/nos-tarifs/)) | Toutes les offres, gratuite comprise |
| Buffer | Buffer MCP ([page MCP](https://buffer.com/mcp)) | Toutes les offres, gratuite comprise |
| Hootsuite | Connecteurs MCP pour ChatGPT, Claude, Gemini et Copilot ([forfaits](https://www.hootsuite.com/fr/forfaits)) | Toutes les offres ; pas d'offre gratuite, à partir de 69 $ par mois en annuel |
| Chapote CM | `https://cm.chapote.fr/mcp`, avec OAuth | Gratuit pendant la bêta ; ouvert compte par compte |

Au relevé du 4 décembre 2026, Planable, Iconosquare, Publer et Vista Social réservaient leur assistant IA ou leur connexion MCP à une offre payante. Le serveur de Chapote CM couvre à la fois la programmation (Content Manager) et les commentaires et messages (Community Manager), et tu choisis pour chaque app la lecture seule ou la lecture et les actions. Les comparaisons détaillées sont sur [Chapote CM ou Metricool](/alternatives/metricool), [Chapote CM ou Buffer](/alternatives/buffer) et [Chapote CM ou Hootsuite](/alternatives/hootsuite).

Chapote CM est gratuit pendant la bêta. Si tu veux essayer avec ton assistant : [crée ton compte](/inscription), relie tes réseaux, puis regarde si l'onglet MCP est ouvert.

## Questions fréquentes

### C'est quoi un MCP pour les réseaux sociaux ?

C'est une adresse que tu ajoutes à ton assistant IA pour qu'il puisse utiliser les outils d'un service, ici ton planning, tes statistiques et tes commentaires. Le MCP (Model Context Protocol) est un standard ouvert, accepté par Claude, ChatGPT, Mistral et d'autres.

### Quelle est la différence entre un LLM et un MCP ?

Le LLM est le modèle qui comprend ta demande et rédige la réponse, comme celui de Claude ou de ChatGPT. Le MCP est le pont vers un service extérieur : il donne au modèle des outils à appeler, comme « créer une publication » ou « lire les commentaires », dans la limite des droits que tu as accordés.

### Existe-t-il un MCP gratuit pour les réseaux sociaux ?

Oui. D'après leurs pages relevées le 11 décembre 2026, Metricool et Buffer incluent leur serveur MCP dans leur offre gratuite, et celui de Chapote CM est gratuit pendant la bêta, mais ouvert compte par compte. Celui de Hootsuite n'existe que dans ses offres payantes.

### Peut-on publier sur Instagram avec ChatGPT ?

Oui, si ChatGPT est relié à un outil de programmation par un connecteur MCP. Avec Chapote CM, ChatGPT crée et programme la publication, et Chapote CM la publie avec ton compte Instagram relié ; l'ouverture d'Instagram à tous les comptes attend la validation de Meta.

### L'assistant peut-il publier sans me demander ?

Les outils qui publient, annulent ou suppriment sont signalés comme des actions, et Chapote CM demande à l'assistant de te faire confirmer avant. Tu peux aussi ne lui donner que la lecture seule.

### Comment retirer l'accès à mon assistant ?

Ouvre Réglages → IA & MCP, onglet MCP, et révoque la connexion de cet assistant, ou toutes. Son accès s'arrête aussitôt.
