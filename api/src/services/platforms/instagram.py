"""Adaptateur Instagram (SQUELETTE Phase 1 : identité et textes ; méthodes à reprendre en Phase 2 depuis
cm_service, cm_jobs, cm_inbox et les routeurs, voir le document de conception).

Deux modes de compte : API officielle (IG_MODE_API) et « routine » (IG_MODE_ROUTINE, compte géré par l'outil
de bureau). Client appelé par attribut de module (`ig.profile(...)` ; monkeypatch des tests : ig.profile,
ig.all_media, ig.media_insights, ig._request, ig._transport, ig.private_reply, ig.reply_comment,
ig.media_comments, ig.recent_media, ig.conversation_messages, ig.send_message, ig.subscribe_messages,
ig.conversation_with, ig.is_enabled).
"""
from src.models.cm import InstagramAccount
from src.services import instagram_service as ig
from src.services.platforms.base import PlatformAdapter


class Adapter(PlatformAdapter):
    name = "instagram"
    label = "Instagram"
    account_label = "Compte Instagram"
    access_label = "Ce compte Instagram"
    ext_key = "ig_user_id"
    name_cols = ("username", "name", "ig_user_id")
    model = InstagramAccount
    service = ig
    kinds = ("video",)
    error_name = "InstagramError"

    health_key = "instagram_api"
    oauth_state_scope = "instagram_oauth"
    reconnect_by_member = False
    pulls_media = True
    serves_cover = True
    supports_full_sync = True
    clears_token_on_invalid = True
    stats_metrics = ("followers", "views", "likes", "comments", "shares", "saves")
    thumbnail_option = "thumb_offset_ms"
    space_models = (InstagramAccount,)
    inbox_rank = 0
    inbox_routine_fallback = True
    supports_private_reply = True
    supports_dm = True
    dm_read_receipts = True
    dm_pending_code = "messages_ig"
    supports_keywords = True
    match_by_username = True
    app_user_attr = "ig_app_user_id"
    oauth_unavailable_message = "La connexion Instagram n'est pas encore disponible (validation Meta en cours)."
    oauth_too_many_message = "Trop de tentatives de connexion Instagram. Réessayez dans une heure."
    oauth_bad_state_message = "Lien de connexion Instagram invalide ou expiré : relancez « Connecter Instagram »."
    oauth_incomplete_message = "Réponse Instagram incomplète : réessayez."
    signed_request_bad_status = 400
    manual_link_example = "https://www.instagram.com/reel/…"
