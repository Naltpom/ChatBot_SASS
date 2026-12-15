// Page publique /connecteur-mcp, sans React (testée : mcp-connector-logic.test.ts) : un guide par assistant, fait des
// liens et des textes de core/socle/mcp-access.ts et de ceux de Réglages → IA & MCP, et les points de sécurité. Adresse de
// production en dur : la page est pré-rendue au build, sans `window`, et elle décrit le connecteur public.
import {
  OTHER_ASSISTANTS, claudeCodeCommand, claudeConnectorLink, cursorInstallLink, mcpConnectorUrl, vscodeInstallLink,
} from '../../../core/socle/mcp-access.ts'

export const CM_SITE = 'https://cm.chapote.fr'
export const CONNECTOR_URL = mcpConnectorUrl(CM_SITE)

/** Textes français à traduire par t() ; `label` du lien peut contenir `{app}`, remplacé par le nom de l'assistant. */
export interface AssistantGuide {
  id: string
  name: string
  link: { href: string; label: string; newTab: boolean } | null
  command: string | null
  steps: string[]
}

const INSTALL = 'Installer dans {app}'
const INSTALL_NOTE = 'S’ouvre dans l’application installée sur cet ordinateur.'

/** Claude, Claude Code, VS Code, Cursor, puis les assistants à brancher à la main (core/socle/mcp-access.ts). */
export function assistantGuides(url: string = CONNECTOR_URL): AssistantGuide[] {
  return [
    { id: 'claude', name: 'Claude', command: null,
      link: { href: claudeConnectorLink(url), label: 'Ajouter à Claude', newTab: true },
      steps: [
        'Ouvre claude.ai avec le connecteur déjà rempli : il reste à confirmer.',
        'claude.ai : Paramètres → Connecteurs → « Ajouter un connecteur personnalisé », collez cette adresse, puis autorisez l’accès sur la page de Chapote CM qui s’ouvre.',
      ] },
    { id: 'claude-code', name: 'Claude Code', link: null, command: claudeCodeCommand(url),
      steps: ['À lancer dans un terminal ; Claude Code ouvre ensuite la page d’autorisation dans votre navigateur.'] },
    { id: 'vscode', name: 'VS Code (Copilot)', command: null,
      link: { href: vscodeInstallLink(url), label: INSTALL, newTab: false }, steps: [INSTALL_NOTE] },
    { id: 'cursor', name: 'Cursor', command: null,
      link: { href: cursorInstallLink(url), label: INSTALL, newTab: false }, steps: [INSTALL_NOTE] },
    ...OTHER_ASSISTANTS.map(a => ({
      id: a.id, name: a.name, command: null, link: { href: a.url, label: 'Ouvrir {app}', newTab: true }, steps: [a.steps],
    })),
  ]
}

/** Points de sécurité : titre et texte (docs/CM_MCP_UTILISATEUR.md : OAuth, pont au nom de la personne, révocation,
 *  annotations et consignes du serveur, interrupteur global). */
export const SECURITY_POINTS: readonly [string, string][] = [
  ['Votre mot de passe reste chez vous', 'La connexion passe par OAuth : vous vous connectez sur la page de Chapote CM et autorisez l’assistant, qui reçoit un jeton d’accès, jamais votre mot de passe.'],
  ['Jamais plus que vous', 'L’assistant agit en votre nom et avec vos droits : il ne fait rien que vous ne puissiez faire dans l’app. Vous pouvez lui en laisser moins : certaines apps seulement, ou la lecture seule.'],
  ['Révocable à tout moment', 'Dans Réglages → IA & MCP, vous voyez chaque assistant connecté et le journal de ses appels, sans le contenu échangé. Révoquez-en un, ou tous : son accès s’arrête aussitôt.'],
  ['Votre accord avant d’agir', 'Les outils qui agissent sont signalés comme tels à l’assistant, pour qu’il vous demande votre accord. Chapote CM lui demande aussi de vous faire confirmer avant de publier, d’annuler ou de supprimer.'],
  ['Coupure générale', 'En cas de besoin, l’équipe de Chapote CM peut couper le connecteur pour tout le monde en quelques secondes. Vos connexions sont gardées et refonctionnent à la réouverture.'],
]

/** Textes de la page passés à t() par variable, pour le test des traductions. */
export const pageTexts = (): string[] =>
  [...new Set([...assistantGuides().flatMap(g => [...g.steps, ...(g.link ? [g.link.label] : [])]), ...SECURITY_POINTS.flat()])]
