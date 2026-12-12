// Textes affichés pour l'état d'un commentaire face à une règle de mot-clé (GET /inbox/comments → keyword.state,
// aperçu d'une règle → skipped[].reason) et pour le « Traité MCP » d'un commentaire (champ `agent`).
// Lecture des valeurs : core/references.ts (commun avec l'app) ; ici seulement les phrases traduites.
import type { CommentAgent } from '../api'
import { AGENT_BY_ASSISTANT, agentActionLabel, agentBy, keywordState } from '../core/references.ts'
import { t } from '../i18n'

/** « partira au prochain passage », « référence « url_music » sans valeur pour cette publication »… */
export function keywordStateText(state: string | null | undefined): string {
  const { kind, detail } = keywordState(state)
  switch (kind) {
    case 'will_send': return t('partira au prochain passage')
    case 'manual': return t('à envoyer depuis la liste (mot-clé sans « Auto »)')
    case 'missing_reference':
      if (detail === 'pseudo') return t('pseudo inconnu dans un message privé : rien n’est envoyé')
      return t('référence « {key} » sans valeur pour cette publication : rien n’est envoyé', { key: detail || '?' })
    case 'reply_never': return t('étiquette « personne ne répond » : rien n’est envoyé')
    case 'already_sent': return t('déjà envoyé à cette personne')
    case 'queued': return t('en file pour la routine')
    case 'sent': return t('réponse envoyée')
    case 'failed': return t('envoi refusé : {error}', { error: keywordErrorText(detail) })
    case 'message_too_long': return t('message trop long une fois rempli : rien n’est envoyé')
    default:
      if (state === 'no_public_reply') return t('pas de réponse publique dans la règle pour cette plateforme : rien n’est envoyé')
      if (state === 'no_message') return t('pas de message privé dans la règle : rien n’est envoyé')
      return state || ''
  }
}

/** Erreur d'un envoi : codes du moteur traduits, message de la plateforme tel quel. */
export function keywordErrorText(error: string | null | undefined): string {
  switch (error) {
    case 'dm_window_closed': return t('délai de réponse de la plateforme dépassé')
    case 'quota': return t('plafond d’envois atteint')
    case 'reconnect_required': return t('compte à reconnecter')
    default: return error || t('Erreur')
  }
}

/** « Traité MCP (routine) · répondu » ; la note et l'heure vont dans l'infobulle (appelant). */
export function agentText(a: CommentAgent): string {
  const by = agentBy(a)
  const action = agentActionLabel(a.action)
  const head = by ? t('Traité MCP ({by})', { by: by === AGENT_BY_ASSISTANT ? t(AGENT_BY_ASSISTANT) : by }) : t('Traité MCP (une personne)')
  return action ? `${head} · ${t(action)}` : head
}
