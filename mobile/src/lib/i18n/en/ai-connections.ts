// Traductions anglaises (clé = texte français exact passé à t()).
// Réglages → IA & MCP : nom de la rubrique et de ses onglets, onglet MCP, textes de apps/espace/assistant/logic.ts et
// de core/socle/mcp-access.ts (passés à t() par variable, contrôlés par apps/espace/assistant/ai-connections-i18n.test.ts et
// apps/admin/users/mcp-access-i18n.test.ts).
const EN: Record<string, string> = {
  'IA & MCP': 'AI & MCP',
  'Chatbot': 'Chatbot',
  'Relier un assistant IA': 'Connect an AI assistant',
  'Ajouter à Claude': 'Add to Claude',
  'Ce que l’assistant peut faire': 'What the assistant can do',
  'Ouvre claude.ai avec le connecteur déjà rempli : il reste à confirmer.':
    'Opens claude.ai with the connector already filled in: you just need to confirm.',
  'Dans claude.ai ou un autre assistant compatible MCP, ajoutez un connecteur personnalisé avec cette adresse. Chapote vous demande ensuite quelles apps lui confier, en lecture ou en écriture.':
    'In claude.ai or another MCP-compatible assistant, add a custom connector with this address. Chapote then asks which apps to entrust to it, read-only or read and write.',
  'Adresse du connecteur': 'Connector address',
  'Copier l’adresse': 'Copy address',
  'Commande Claude Code': 'Claude Code command',
  'Copier la commande': 'Copy command',
  'Lancez la commande dans un terminal, puis autorisez la connexion dans le navigateur qui s’ouvre.':
    'Run the command in a terminal, then authorize the connection in the browser that opens.',
  'Autres assistants': 'Other assistants',
  'Copiez l’adresse du connecteur ci-dessus, puis ajoutez-la dans l’assistant :': 'Copy the connector address above, then add it in the assistant:',
  'Ouvrir {app}': 'Open {app}',
  'Paramètres → Applis et connecteurs → Créer (mode développeur selon l’offre), collez l’adresse, authentification OAuth.':
    'Settings → Apps & Connectors → Create (developer mode, depending on your plan), paste the address, OAuth authentication.',
  'Offres payantes : Paramètres → Connecteurs → Connecteur distant personnalisé, collez l’adresse.':
    'Paid plans: Settings → Connectors → Custom remote connector, paste the address.',
  'Connecteurs → Connecteur MCP personnalisé, collez l’adresse, authentification OAuth 2.1.':
    'Connectors → Custom MCP connector, paste the address, OAuth 2.1 authentication.',
  'VS Code et Cursor : depuis le site, sur ordinateur.': 'VS Code and Cursor: from the website, on a computer.',
  'Gemini et DeepSeek n’acceptent pas encore de connecteur personnalisé.': 'Gemini and DeepSeek don’t accept custom connectors yet.',
  'MCP temporairement coupé pour tous': 'MCP temporarily turned off for everyone',
  'Vos assistants IA ne peuvent rien faire pour l’instant. Vos connexions sont gardées et remarcheront à la réouverture.':
    'Your AI assistants can’t do anything for now. Your connections are kept and will work again once it reopens.',
  'Le MCP n’est pas disponible pour votre compte : vos assistants IA ne peuvent plus agir. Vous pouvez encore révoquer leurs connexions.':
    'MCP isn’t available for your account: your AI assistants can no longer act. You can still revoke their connections.',
  'Connexions': 'Connections',
  'Connexions · {n}': 'Connections · {n}',
  'Aucun assistant relié pour l’instant.': 'No assistant connected yet.',
  'Assistant sans nom': 'Unnamed assistant',
  '{app} : {niveau}': '{app}: {niveau}',
  'Lecture et actions': 'Read and act',
  'Une application de cet ordinateur ({host})': 'An application on this computer ({host})',
  'Créée {quand}': 'Created {quand}',
  'Dernier usage {quand}': 'Last used {quand}',
  '{creee} · {usage}': '{creee} · {usage}',
  'Révoquer': 'Revoke',
  'Révoquer « {nom} » ?': 'Revoke “{nom}”?',
  'Cet assistant ne pourra plus agir sur votre compte. Pour le relier de nouveau, il faudra refaire l’autorisation.':
    'This assistant will no longer be able to act on your account. To connect it again, you’ll need to authorize it again.',
  'Révoquer toutes les connexions': 'Revoke all connections',
  'Révoquer toutes les connexions ?': 'Revoke all connections?',
  '{n} assistants ne pourront plus agir sur votre compte.': '{n} assistants will no longer be able to act on your account.',
  'Tout révoquer': 'Revoke all',
  'Aucune connexion à révoquer.': 'No connection to revoke.',
  'Connexion révoquée.': 'Connection revoked.',
  '{n} connexions révoquées.': '{n} connections revoked.',
  'Aucune connexion': 'No connection',
  '1 connexion': '1 connection',
  '{n} connexions': '{n} connections',
  'Journal des appels': 'Call log',
  'Aucun appel pour l’instant.': 'No calls yet.',
  'Afficher plus': 'Show more',
  'Réussi': 'Succeeded',
  '1 élément': '1 item',
  '{n} éléments': '{n} items',
  '{n} ms': '{n} ms',
  'MCP non disponible pour ce compte': 'MCP not available for this account',
  'Compte en liste d’attente': 'Account on the waitlist',
  'Action non accordée à cette connexion': 'Action not granted to this connection',
  'App fermée aux assistants IA pour ce compte': 'App closed to AI assistants for this account',
  'Fonctionnalité fermée pour ce compte': 'Feature closed for this account',
  // Publier depuis un agent
  'Publier depuis un agent': 'Publish from an agent',
  'Un agent qui a la vidéo sur son disque et un shell (Claude Code…) la publie lui-même par le connecteur : il crée la publication, envoie le fichier, puis la valide.':
    'An agent that has the video on its disk and a shell (Claude Code…) publishes it itself through the connector: it creates the post, uploads the file, then submits it.',
  'Exemple pour un agent avec un shell': 'Example for an agent with a shell',
  'Copier l’exemple': 'Copy the example',
  'Depuis claude.ai ou une autre IA de chat': 'From claude.ai or another chat AI',
  'Sans shell, donnez l’adresse https publique de la vidéo : Chapote CM la télécharge, puis la programme seul.':
    'Without a shell, give the video’s public https address: Chapote CM downloads it, then schedules it on its own.',
  'Programme la vidéo https://exemple.fr/clip.mp4 sur mon compte Instagram demain à 18 h, avec la légende « Les coulisses du tournage ». Montre-moi le résumé avant de l’envoyer.':
    'Schedule the video https://example.com/clip.mp4 on my Instagram account tomorrow at 6 pm, with the caption “Behind the scenes of the shoot”. Show me the summary before sending it.',
  'Copier la demande': 'Copy the request',
  'Choisit le compte où publier.': 'Picks the account to publish to.',
  'Crée la publication avec le nom et la taille du fichier, et reçoit ses liens d’envoi, valables 2 h.':
    'Creates the post with the file’s name and size, and gets its upload links, valid for 2 h.',
  'Envoie le fichier en morceaux de 8 Mio, dans l’ordre, puis la couverture si besoin.': 'Uploads the file in 8 MiB parts, in order, then the cover if needed.',
  'Valide : le fichier est vérifié pour chaque réseau, puis programmé à son heure.': 'Submits it: the file is checked for each network, then scheduled at its time.',
  'Suit l’état de la publication sur chaque réseau.': 'Tracks the post’s status on each network.',
  'Brancher le connecteur, une fois :': 'Add the connector, once:',
  'content_list_accounts : identifiant du compte visé (account).': 'content_list_accounts: ID of the target account (account).',
  'content_create_media_post avec le nom et la taille exacte du fichier (wc -c < clip.mp4) :':
    'content_create_media_post with the file’s name and exact size (wc -c < clip.mp4):',
  'Réponse : post_id, parts_url et cover_url, valables 2 h.': 'Response: post_id, parts_url and cover_url, valid for 2 h.',
  'Morceaux de 8 Mio, dans l’ordre ; leur numéro, à partir de 0, remplace index dans parts_url.':
    '8 MiB parts, in order; their number, starting at 0, replaces index in parts_url.',
  'Couverture facultative : JPEG ou PNG, 8 Mo au plus.': 'Optional cover: JPEG or PNG, 8 MB max.',
  'content_submit_post : vérifie le fichier et programme la publication ; rien ne part avant.':
    'content_submit_post: checks the file and schedules the post; nothing goes out before.',
  'content_get_post : état de la publication sur chaque réseau.': 'content_get_post: the post’s status on each network.',
  'Exemple de demande': 'Example request',
}

export default EN
