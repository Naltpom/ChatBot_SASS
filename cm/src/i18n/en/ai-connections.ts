// Traductions anglaises (clé = texte français exact passé à t()) : Réglages → IA & MCP, onglet MCP.
const EN: Record<string, string> = {
  'IA & MCP': 'AI & MCP',
  'Chatbot': 'Chatbot',
  'Les assistants IA (Claude…) que vous avez autorisés à utiliser Chapote CM pour vous.': 'The AI assistants (Claude…) you allowed to use Chapote CM on your behalf.',
  // Sommaire et bandeaux
  'Aucune connexion': 'No connections',
  '1 connexion': '1 connection',
  '{n} connexions': '{n} connections',
  'MCP temporairement coupé pour tous : vos assistants ne peuvent rien faire pour l’instant. Vos connexions sont gardées.':
    'MCP is temporarily off for everyone: your assistants can’t do anything for now. Your connections are kept.',
  'Le MCP n’est pas disponible pour votre compte : vos assistants ne peuvent plus rien faire. Vous pouvez révoquer leurs connexions.':
    'MCP isn’t available for your account: your assistants can’t do anything anymore. You can revoke their connections.',
  // Connecteur
  'Connecter un assistant': 'Connect an assistant',
  'Ajouter à Claude': 'Add to Claude',
  'Ouvre claude.ai avec le connecteur déjà rempli : il reste à confirmer.':
    'Opens claude.ai with the connector already filled in: you just need to confirm.',
  'Adresse du connecteur': 'Connector URL',
  'claude.ai : Paramètres → Connecteurs → « Ajouter un connecteur personnalisé », collez cette adresse, puis autorisez l’accès sur la page de Chapote CM qui s’ouvre.':
    'claude.ai: Settings → Connectors → “Add custom connector”, paste this URL, then allow access on the Chapote CM page that opens.',
  'Commande Claude Code': 'Claude Code command',
  'À lancer dans un terminal ; Claude Code ouvre ensuite la page d’autorisation dans votre navigateur.':
    'Run it in a terminal; Claude Code then opens the authorization page in your browser.',
  // Autres assistants
  'Autres assistants': 'Other assistants',
  'Installer dans {app}': 'Install in {app}',
  'S’ouvre dans l’application installée sur cet ordinateur.': 'Opens in the app installed on this computer.',
  'Pour les assistants suivants, copiez l’adresse du connecteur avec le bouton de la carte ci-dessus.':
    'For the assistants below, copy the connector URL with the button on the card above.',
  'Ouvrir {app}': 'Open {app}',
  'Paramètres → Applis et connecteurs → Créer (mode développeur selon l’offre), collez l’adresse, authentification OAuth.':
    'Settings → Apps & Connectors → Create (developer mode, depending on your plan), paste the URL, OAuth authentication.',
  'Offres payantes : Paramètres → Connecteurs → Connecteur distant personnalisé, collez l’adresse.':
    'Paid plans: Settings → Connectors → Custom remote connector, paste the URL.',
  'Connecteurs → Connecteur MCP personnalisé, collez l’adresse, authentification OAuth 2.1.':
    'Connectors → Custom MCP connector, paste the URL, OAuth 2.1 authentication.',
  'Gemini et DeepSeek n’acceptent pas encore de connecteur personnalisé.': 'Gemini and DeepSeek don’t accept custom connectors yet.',
  // Assistants connectés
  'Assistants connectés · {n}': 'Connected assistants · {n}',
  'Aucun assistant connecté.': 'No connected assistants.',
  'Assistant sans nom': 'Unnamed assistant',
  'Une application de cet ordinateur ({host})': 'An application on this computer ({host})',
  '{app} : {level}': '{app}: {level}',
  'Lecture et actions': 'Read and act',
  'Créée le {date}': 'Created {date}',
  'dernier usage {ago}': 'last used {ago}',
  'jamais utilisée': 'never used',
  'Révoquer': 'Revoke',
  'Tout révoquer': 'Revoke all',
  'Révoquer « {name} » ? Cet assistant perdra l’accès à Chapote CM ; il faudra l’autoriser de nouveau pour le reconnecter.':
    'Revoke “{name}”? This assistant will lose access to Chapote CM; you’ll need to allow it again to reconnect it.',
  'Révoquer toutes vos connexions IA ? Les assistants connectés perdront l’accès à Chapote CM.':
    'Revoke all your AI connections? Connected assistants will lose access to Chapote CM.',
  'Connexion « {name} » révoquée.': 'Connection “{name}” revoked.',
  '1 connexion révoquée.': '1 connection revoked.',
  '{n} connexions révoquées.': '{n} connections revoked.',
  // Journal
  'Journal des appels': 'Call log',
  'Aucun appel pour l’instant.': 'No calls yet.',
  'Afficher plus': 'Show more',
  'Réussi': 'Succeeded',
  'objet {object}': 'object {object}',
  '{n} ms': '{n} ms',
  'MCP non disponible pour ce compte': 'MCP not available for this account',
  'MCP temporairement coupé pour tous': 'MCP temporarily off for everyone',
  'Compte en liste d’attente': 'Account on the waitlist',
  'Action non accordée à cette connexion': 'Action not granted to this connection',
  'App fermée aux assistants IA pour ce compte': 'App closed to AI assistants for this account',
  'Fonctionnalité fermée pour ce compte': 'Feature closed for this account',
}
export default EN
