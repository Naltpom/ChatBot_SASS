// FICHIER COPIÉ depuis shared/cm-core/apps/accueil/landing/mcp-tools.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Outils du MCP utilisateur de cm (docs/CM_MCP_UTILISATEUR.md), listés par la page publique /connecteur-mcp : nom
// technique, app (null : outil commun), niveau et libellé court en français, traduit par t() côté site.
// Instantané du registre de l'API (`TOOLS` de api/src/services/cm_user_mcp.py) : api/tests/test_cm_user_mcp_tools_list.py
// le compare au registre et échoue si un outil manque ici, n'existe plus ou a changé d'app ou de niveau.
import { MCP_TOOL_APPS, type McpLevel, type McpToolApp } from '../../../socle/mcp-access.ts'

/** Page publique du site qui présente le connecteur et ces outils. */
export const MCP_CONNECTOR_PAGE = '/connecteur-mcp'

export interface McpTool { name: string; app: McpToolApp | null; level: McpLevel; label: string }

/** Le bloc entre les deux marqueurs est du JSON, une ligne par outil, lu tel quel par le test de l'API. */
export const MCP_TOOLS: readonly McpTool[] = [
  // MCP_TOOLS:debut
  {"name": "my_access", "app": null, "level": "read", "label": "Savoir ce que la connexion permet : apps confiées et niveau"},
  {"name": "content_list_accounts", "app": "content", "level": "read", "label": "Voir vos comptes de réseaux sociaux, leur état et leurs derniers chiffres"},
  {"name": "content_list_groups", "app": "content", "level": "read", "label": "Voir vos groupes de comptes"},
  {"name": "content_calendar", "app": "content", "level": "read", "label": "Lire le planning d’une période : vidéos publiées et publications programmées"},
  {"name": "content_list_posts", "app": "content", "level": "read", "label": "Lister les publications du planning : à venir, publiées, en échec"},
  {"name": "content_get_post", "app": "content", "level": "read", "label": "Lire une publication en entier, avec ses réglages par réseau"},
  {"name": "content_list_drafts", "app": "content", "level": "read", "label": "Lister les brouillons"},
  {"name": "content_list_assets", "app": "content", "level": "read", "label": "Parcourir les vidéos de la bibliothèque"},
  {"name": "content_get_asset", "app": "content", "level": "read", "label": "Lire une vidéo de la bibliothèque en entier"},
  {"name": "content_stats", "app": "content", "level": "read", "label": "Lire les statistiques : vues, interactions, abonnés"},
  {"name": "content_overview", "app": "content", "level": "read", "label": "Lire le tableau de bord : totaux, évolution, vidéos phares"},
  {"name": "content_list_videos", "app": "content", "level": "read", "label": "Lister les vidéos publiées sur vos comptes, avec leurs chiffres"},
  {"name": "content_video_sheet", "app": "content", "level": "read", "label": "Lire la fiche d’une vidéo, plateforme par plateforme"},
  {"name": "content_post_kinds", "app": "content", "level": "read", "label": "Savoir quelles publications vous pouvez créer, et sur quels réseaux"},
  {"name": "content_list_proposals", "app": "content", "level": "read", "label": "Lister les brouillons proposés par la bibliothèque"},
  {"name": "content_create_post", "app": "content", "level": "write", "label": "Créer et programmer une publication : texte, ou vidéo de la bibliothèque"},
  {"name": "content_update_target", "app": "content", "level": "write", "label": "Changer l’heure, le texte ou les réglages d’une publication pas encore partie"},
  {"name": "content_publish_now", "app": "content", "level": "write", "label": "Publier tout de suite une publication programmée"},
  {"name": "content_cancel_target", "app": "content", "level": "write", "label": "Annuler une publication pas encore partie"},
  {"name": "content_retry_target", "app": "content", "level": "write", "label": "Relancer une publication en échec"},
  {"name": "content_remove_published", "app": "content", "level": "write", "label": "Retirer du planning une publication déjà en ligne, qui reste sur le réseau"},
  {"name": "content_hold_post", "app": "content", "level": "write", "label": "Mettre une publication programmée en brouillon"},
  {"name": "content_schedule_post", "app": "content", "level": "write", "label": "Programmer un brouillon"},
  {"name": "content_add_targets", "app": "content", "level": "write", "label": "Ajouter des comptes à une publication existante"},
  {"name": "content_update_post", "app": "content", "level": "write", "label": "Modifier les droits d’auteur ou les références d’une publication"},
  {"name": "content_delete_post", "app": "content", "level": "write", "label": "Supprimer une publication du planning"},
  {"name": "content_launch_proposal", "app": "content", "level": "write", "label": "Valider un brouillon proposé et le programmer"},
  {"name": "content_dismiss_proposal", "app": "content", "level": "write", "label": "Écarter un brouillon proposé"},
  {"name": "content_update_asset", "app": "content", "level": "write", "label": "Modifier le titre ou la légende d’une vidéo de la bibliothèque"},
  {"name": "content_create_media_post", "app": "content", "level": "write", "label": "Créer une publication avec un fichier envoyé par l’assistant ou pris à une adresse web"},
  {"name": "content_upload_links", "app": "content", "level": "write", "label": "Obtenir de nouveaux liens d’envoi du fichier et de la couverture"},
  {"name": "content_set_cover", "app": "content", "level": "write", "label": "Poser la couverture d’une publication depuis une image en ligne"},
  {"name": "content_submit_post", "app": "content", "level": "write", "label": "Valider le fichier envoyé et programmer la publication"},
  {"name": "community_list_accounts", "app": "community", "level": "read", "label": "Voir les comptes de la boîte de réception et les commentaires à traiter"},
  {"name": "community_list_comments", "app": "community", "level": "read", "label": "Lire et filtrer les commentaires reçus"},
  {"name": "community_comment_thread", "app": "community", "level": "read", "label": "Lire le fil complet d’un commentaire"},
  {"name": "community_list_conversations", "app": "community", "level": "read", "label": "Lister les conversations privées d’un compte Instagram ou Facebook"},
  {"name": "community_get_conversation", "app": "community", "level": "read", "label": "Lire les messages d’une conversation privée"},
  {"name": "community_list_flags", "app": "community", "level": "read", "label": "Voir le catalogue des étiquettes de commentaires"},
  {"name": "community_list_keyword_rules", "app": "community", "level": "read", "label": "Voir les règles de mots-clés (réponses automatiques)"},
  {"name": "community_reply", "app": "community", "level": "write", "label": "Répondre publiquement à un commentaire"},
  {"name": "community_private_reply", "app": "community", "level": "write", "label": "Répondre en privé à l’auteur d’un commentaire"},
  {"name": "community_hide", "app": "community", "level": "write", "label": "Masquer un commentaire"},
  {"name": "community_reopen", "app": "community", "level": "write", "label": "Remettre un commentaire à traiter, et le démasquer"},
  {"name": "community_ignore", "app": "community", "level": "write", "label": "Marquer un commentaire comme lu, sans répondre"},
  {"name": "community_mark_contacted", "app": "community", "level": "write", "label": "Marquer l’auteur d’un commentaire comme contacté"},
  {"name": "community_mark_read", "app": "community", "level": "write", "label": "Marquer plusieurs commentaires comme lus"},
  {"name": "community_sync", "app": "community", "level": "write", "label": "Relire tout de suite les commentaires sur les plateformes"},
  {"name": "community_set_flags", "app": "community", "level": "write", "label": "Poser des étiquettes sur un commentaire"},
  {"name": "community_remove_flag", "app": "community", "level": "write", "label": "Retirer une étiquette d’un commentaire"},
  {"name": "community_confirm_flag", "app": "community", "level": "write", "label": "Confirmer une étiquette posée par une IA"},
  {"name": "community_flags_batch", "app": "community", "level": "write", "label": "Étiqueter plusieurs commentaires d’un coup"},
  {"name": "community_create_keyword_rule", "app": "community", "level": "write", "label": "Créer une règle de mots-clés"},
  {"name": "community_update_keyword_rule", "app": "community", "level": "write", "label": "Modifier une règle de mots-clés"},
  {"name": "community_delete_keyword_rule", "app": "community", "level": "write", "label": "Supprimer une règle de mots-clés"},
  {"name": "community_send_message", "app": "community", "level": "write", "label": "Envoyer un message privé dans une conversation"},
  {"name": "community_send_dm", "app": "community", "level": "write", "label": "Écrire en privé sur Instagram à une personne qui a écrit au compte dans les dernières 24 h"},
  {"name": "community_comment_media", "app": "community", "level": "write", "label": "Commenter sa propre publication Instagram, et épingler ce commentaire"},
  {"name": "community_messages_seen", "app": "community", "level": "write", "label": "Marquer les notifications de messages privés comme lues"},
  // MCP_TOOLS:fin
]

export const MCP_LEVELS: readonly McpLevel[] = ['read', 'write']

/** Outils d'une app à un niveau, dans l'ordre de l'instantané ; `app` null : outils communs, toujours permis. */
export const mcpToolsOf = (app: McpToolApp | null, level?: McpLevel): McpTool[] =>
  MCP_TOOLS.filter(x => x.app === app && (level == null || x.level === level))

/** Sections de la page : chaque app (Content, puis Community), puis ses niveaux non vides, lecture d'abord. */
export function mcpToolSections(): { app: McpToolApp; levels: { level: McpLevel; tools: McpTool[] }[] }[] {
  return MCP_TOOL_APPS.map(app => ({
    app,
    levels: MCP_LEVELS.map(level => ({ level, tools: mcpToolsOf(app, level) })).filter(l => l.tools.length > 0),
  }))
}

/** Libellés de l'instantané, à traduire par le site. */
export const MCP_TOOLS_TEXTS: readonly string[] = MCP_TOOLS.map(x => x.label)
