// Appels à l'API de cm.chapote.fr, les mêmes que le site (copie de cm/src/api.ts), avec la session
// de l'application mobile (voir ./http.ts) : /api/cm/..., /api/tiktok/..., /api/youtube/..., /api/auth/...
import * as WebBrowser from 'expo-web-browser'
import { getLang } from './i18n'
import { appClient } from './app-info'
import { API_URL, ApiError, authHeaders, call, callPage, fetchLaunchStatus, send, type Page } from './http'
export { ApiError, type Page }


// Types communs au site et à l'app : module partagé (src/core, copie de shared/cm-core).
import type { AccountStatus, CmRole, CommentStatus, GroupColor, Platform, Retention, Rights, StorageState, TargetStatus } from '../core/types.ts'
import { PLATFORM_IDS, type PostKind, type StatMetric } from '../core/platforms.ts'
import type { Transport } from '../core/api-base.ts'
// Types et appels par domaine (publications, chiffres, comptes, groupes, bibliothèque, Drive, assistant, boîte de
// réception, partage, compte, notifications, lancement, application) : communs avec le site (core/api-*.ts), branchés
// plus bas sur le transport de l'app.
import {
  accountAdminCalls, accountsCalls, type Account, type AccountCapability, type AccountRequest, type AccountRequests, type Capabilities, type Creator,
  type CreatorInfo, type RequestStatus, type Transfer,
} from '../core/api-accounts.ts'
import {
  assistantCalls, ASSISTANT_TOKEN_PATH, type AiAccount, type AiConsent, type AiKind, type AiPublic, type AiSource, type AiStatus,
  type AssistantToken,
} from '../core/api-assistant.ts'
import { driveCalls, type DriveArchive, type Storage, type StorageItem, type Storages } from '../core/api-drive.ts'
import { groupsCalls, type Group, type GroupAddResult, type GroupAddStatus } from '../core/api-groups.ts'
import {
  libraryCalls, type Analysis, type Asset, type AssetState, type DatePattern, type FolderView, type Identities, type Proposal, type Recipe,
  type RecipeExample, type Source,
} from '../core/api-library.ts'
import { planningCalls, type Calendar, type CalendarDay, type CalendarItem, type Post, type RemovedOnline, type Target } from '../core/api-planning.ts'
import {
  statsCalls, type AccountStats, type DetailedStats, type GroupStats, type Overview, type PlatformStats, type SeriesPoint, type SeriesValues,
  type SheetVideo, type Stats, type StatRow, type Video, type VideoSheet,
} from '../core/api-stats.ts'
import { appCalls, type AbandonReason, type Config, type LegalKind, type NewsItem, type PendingLegal, type Profile, type Space } from '../core/api-app.ts'
import { authCalls, type Identity, type Me, type TwoFAChallenge } from '../core/api-auth.ts'
import {
  inboxCalls, type Comment, type Conversation, type DmMessage, type DmPlatform, type InboxAccount, type KeywordMatch, type KeywordRule,
  type KeywordRuleIn, type KeywordSend,
} from '../core/api-inbox.ts'
import {
  launchCalls, type BetaAccounts, type BetaEntry, type BetaForm, type BetaPrice, type BetaRole, type LaunchAccess, type LaunchMe, type LaunchStatus,
} from '../core/api-launch.ts'
import { notificationsCalls, type Notif, type NotifKind } from '../core/api-notifications.ts'
import { invitationCalls, sharingCalls, type Invitation, type InviteLink } from '../core/api-sharing.ts'
export type { AccountStatus, CmRole, CommentStatus, GroupColor, Platform, Retention, Rights, StorageState }
// Plateformes : registre partagé (src/core/platforms.ts) ; ces exports restent pour les écrans qui les importent d'ici.
/** Les plateformes, dans l'ordre du registre. */
export const PLATFORMS: Platform[] = [...PLATFORM_IDS]
/** Nom affiché (jamais traduit) : commun avec le site (core/platforms.ts). */
export { PLATFORM_LABEL } from '../core/platforms.ts'
export type { PostKind }
// Droits d'auteur (libellés, avertissement, risque) et couleurs de groupe : communs avec le site.
export { RIGHTS_LABEL, RIGHTS_WARNING, isRisky } from '../core/rights.ts'
export { GROUP_COLORS } from '../core/groups.ts'
// Périmètre (Scope : l'app passe la vue combinée dans `sel`) et sens du tri : communs avec le site.
export type { Order, Scope } from '../core/api-base.ts'
export type {
  Account, AccountCapability, AccountRequest, AccountRequests, AccountStats, AiAccount, AiConsent, AiKind, AiPublic, AiSource, AiStatus, Analysis,
  Asset, AssetState, Calendar, CalendarDay, CalendarItem, Capabilities, Creator, CreatorInfo, DatePattern, DetailedStats, DriveArchive, FolderView,
  Group, GroupAddResult, GroupAddStatus, GroupStats, Identities, Overview, PlatformStats, Post, Proposal, Recipe, RecipeExample, RemovedOnline,
  RequestStatus, SeriesPoint, SeriesValues, SheetVideo, Source, StatRow, Stats, Storage, StorageItem, Storages, Target, Transfer, Video, VideoSheet,
}
export type {
  AbandonReason, BetaAccounts, BetaEntry, BetaForm, BetaPrice, BetaRole, Comment, Config, Conversation, DmMessage, DmPlatform, Identity, InboxAccount,
  Invitation, InviteLink, KeywordMatch, KeywordRule, KeywordRuleIn, KeywordSend, LaunchAccess, LaunchMe, LaunchStatus, LegalKind, Me, NewsItem, Notif,
  NotifKind, PendingLegal, Profile, Space, TwoFAChallenge,
}
/** Messages privés (Instagram par défaut, Messenger des Pages Facebook) et accusé de lecture : communs avec le site. */
export { DM_DEFAULT, isDmPlatform, seenId } from '../core/api-inbox.ts'
/** Jeton d'un lien d'invitation collé : commun avec le site. */
export { inviteToken } from '../core/api-sharing.ts'
/** État d'une cible : type commun (core/types.ts), réexporté pour les importeurs existants. */
export type { TargetStatus }

/** Chiffre relevé : même union que le registre commun (core/platforms.ts). */
export type Metric = StatMetric

// Transport de l'app pour les appels communs (core/api-*.ts) : call et callPage de ./http (session mobile).
const transport = { call, callPage } satisfies Transport

// Appels communs avec le site (mêmes chemins, mêmes corps : core/api-*.ts et leurs tests), sous leurs noms d'avant.
export const {
  getPosts, getCalendar, getPost, createPost, submitPost, deletePost, patchTarget, publishNow, cancelTarget, removePublished, removeVideo,
  getDrafts, getDraftCount, holdPost, scheduleDraft, retryTarget, markPublished, publishedByHand, fixLink, resendDraft, patchPost, downloadLink,
} = planningCalls(transport)
export const { getOverview, getVideos, getVideosPage, getStats, getVideoSheet } = statsCalls(transport)
export const {
  getAccounts, syncAccount, setYoutubeAccount, startOAuth, exchangeOAuth, addRoutineAccount, disconnect, creatorInfo,
  transferAccount, getTransfers, acceptTransfer, declineTransfer, cancelTransfer, getCapabilities,
} = accountsCalls(transport)
export const {
  getAccountRequests, requestAccount, acceptAccountRequest, declineAccountRequest, cancelAccountRequest, disputeAccountRequest,
} = accountAdminCalls(transport)
export const { getGroups, getAllGroups, createGroup, updateGroup, deleteGroup, addAccountsToGroup } = groupsCalls(transport)
export const {
  getRobot, getSources, addSource, patchSource, scanSource, removeSource, getFolders, getAssetsPage, getAsset, patchAsset,
  analyzeSource, previewRecipe, saveRecipe, getProposalsPage, getProposalCount, getProposal, archiveProposals, dismissProposal, launchProposal,
  getIdentities, addIdentity, removeIdentity,
} = libraryCalls(transport)
export const { getDriveArchive, startDriveOAuth, exchangeDriveOAuth, disconnectDriveArchive, getStorage, putStorage, getStorages } = driveCalls(transport)
export const { getAiPublic, getAiStatus, putAiConsent, putAiPermissions, eraseAiConversations } = assistantCalls(transport)
export const { getMe, saveName, changePassword, forgotPassword, deleteAccount, getIdentity, putIdentity } = authCalls(transport)
export const {
  getUnread, markMessagesSeen, getInboxAccounts, getCommentsPage, syncInbox, commentAction, getKeyword, getRulePeople, getKeywordRules,
  getKeywordTargets, createKeywordRule, updateKeywordRule, deleteKeywordRule, getKeywordSends, getConversations, getConversation, waitDm, sendDm,
} = inboxCalls(transport)
/** Notifications (même liste que la cloche du site) : 50 dernières, lues ou non. Réglages : ./api-notifications.ts. */
export const { getNotifications, readNotifications } = notificationsCalls(transport)
// Invitations reçues et liens d'invitation à un groupe (écran Partage : ./api-partage.ts).
export const { getInvitations, acceptInvitation, declineInvitation, requestEmailVerification } = invitationCalls(transport)
export const { createInviteLink, revokeInviteLinks } = sharingCalls(transport)
// Lancement (bêta privée, liste d'attente, maintenance : api/src/services/cm_launch.py). L'état seul se lit sans
// session (fetchLaunchStatus, même chemin : LAUNCH_STATUS_PATH).
export const { getLaunchMe, saveBetaForm, leaveWaitlist } = launchCalls(transport, getLang)
export const getLaunchStatus = () => fetchLaunchStatus<LaunchStatus>()
// Configuration, tiroirs, version de l'API, textes légaux à accepter, « Quoi de neuf » (nouveautés de l'app), avis
// (avec la version de l'app, son build, la mise à jour en cours et le téléphone : app-info.ts), apparence du compte.
export const {
  getConfig, getSpaces, getApiVersion, getLegalPending, acceptLegal, getNews, getNewsUnseen, markNewsSeen, sendGeneralFeedback,
  sendAbandonFeedback, getProfile, patchAppearance,
} = appCalls(transport, { newsPlatform: 'app', client: appClient })

// Connexion, inscription, double authentification, déconnexion : lib/auth.ts (callPublic, jeton de l'appareil).
/** Avant connexion (sans session) : boutons Google et Apple, lien vers chapote.fr. */
export const publicConfig = () => call<{ google_client_id: string | null; app_url: string }>('/api/cm/public-config')

// Connexion des comptes
/** Ouvre l'autorisation de la plateforme dans le navigateur du téléphone, connecté d'abord au compte de
 * l'app (lien à usage unique) : sinon la page de retour du site échoue si le navigateur est connecté à
 * un autre compte Chapote, ou à aucun. */
export async function openAuthorize(authorizeUrl: string) {
  let url = authorizeUrl
  try {
    const { path } = await send<{ path: string }>('POST', '/api/cm/mobile/web-link', { next: authorizeUrl })
    url = `${API_URL}${path}`
  } catch { /* serveur pas encore à jour : ancienne ouverture directe */ }
  await WebBrowser.openBrowserAsync(url)
}

/** Jeton court de l'assistant « mes données » (null : accord IA pas donné, le bot reste en mode public). Lu sans
 *  call : pas de 200 = mode public, jamais une erreur (chemin et type communs : core/api-assistant.ts). */
export async function assistantToken(): Promise<AssistantToken | null> {
  try {
    const r = await fetch(`${API_URL}${ASSISTANT_TOKEN_PATH}`, { credentials: 'omit', headers: await authHeaders() })
    if (r.status !== 200) return null
    return await r.json() as AssistantToken
  } catch { return null }
}

// Empreinte gérée par l'app (clé secrète dans la puce sécurisée) : à la place du code de double authentification.
export interface BioKey { id: number; name: string | null; created_at: string; last_used_at: string | null }
export const bioEnable = (name: string) => send<BioKey & { secret: string; recovery_codes: string[] | null }>('POST', '/api/cm/mobile/biometric/enable', { name })
export const getBioKeys = () => call<BioKey[]>('/api/cm/mobile/biometric/keys')
export const deleteBioKey = (id: number) => send<{ ok: boolean }>('DELETE', `/api/cm/mobile/biometric/keys/${id}`)
