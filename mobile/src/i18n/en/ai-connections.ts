// Traductions anglaises (clé = texte français exact passé à t()).
// Réglages → IA & MCP : nom de la rubrique et de ses onglets, onglet MCP, textes de features/ai-connections/logic.ts et
// de core/mcp-access.ts (passés à t() par variable, contrôlés par lib/ai-connections-i18n.test.ts et
// lib/mcp-access-i18n.test.ts).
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
}

export default EN
