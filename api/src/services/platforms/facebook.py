"""Adaptateur Pages Facebook (SQUELETTE Phase 1 : identité et textes ; méthodes à reprendre en Phase 2 depuis
cm_service, cm_jobs, cm_inbox, routers/cm_inbox et routers/cm_meta, voir le document de conception).

Client Meta (`facebook_service`, sur meta_graph) appelé par attribut de module : les tests remplacent
meta_graph._transport. Les rappels Meta (signed_request) sont vérifiés avec la clé de l'app Facebook
(META_APP_SECRET, via fb.parse_signed_request). Jetons de Page : sans expiration (pas de rafraîchissement).
"""
from src.models.cm import FacebookPage
from src.services import facebook_service as fb
from src.services.platforms.base import PlatformAdapter


class Adapter(PlatformAdapter):
    name = "facebook"
    label = "Facebook"
    account_label = "Page Facebook"
    access_label = "Cette Page Facebook"
    ext_key = "page_id"
    name_cols = ("name", "username", "page_id")
    model = FacebookPage
    service = fb
    kinds = ("video", "image", "text")
    error_name = "FacebookError"

    oauth_state_scope = "facebook_oauth"
    pulls_media = True
    clears_token_on_invalid = True
    meta_user_attr = "fb_user_id"
    deletion_subject = "vos Pages Facebook"
    inbox_rank = 3
    inbox_reconnect_conflict = True
    supports_private_reply = True
    supports_dm = True
    dm_pending_code = "messages_fb"
    oauth_unavailable_message = "La connexion Facebook n'est pas encore disponible (configuration Meta en cours)."
    oauth_too_many_message = "Trop de tentatives de connexion Facebook. Réessayez dans une heure."
    oauth_bad_state_message = ("Lien de connexion Facebook invalide ou expiré : relancez « Connecter une Page "
                               "Facebook ».")
    oauth_incomplete_message = "Réponse Facebook incomplète : réessayez."
