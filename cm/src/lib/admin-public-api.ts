// Ce que l'administration publie pour tout le monde : textes légaux versionnés (lecture publique, acceptation),
// « Quoi de neuf » et « Notre vision ». Contrats : api/src/cm/apps/admin/admin_public/router.py, cm_vision.py.
import { call } from './api'
import type { VisionPublique } from '../core/apps/accueil/landing/vision.ts'
import type { AdminDiffusion, AdminLevels, AdminNews, AdminNotifType, DraftFields, LegalDraft, LegalKind, MemberRole, MemberStatus, NewsFields, QuotaRule, QuotaUsage, RgpdAccount, RgpdArchive, RgpdSearch, StoryActor, StoryComment, StoryFields, StoryPriority, StoryStatus, UserStory, UsersFilter, UsersSort } from '../core/socle/types-admin.ts'
import type { NewsItem, NewsUnseen } from '../core/socle/news.ts'
import type { AdminDashboard, AdminFeature, AdminQuotas, AdminUser, AdminUsers, AppKey, FeatureSource, FeatureState, KnownLimit, LegalDoc, LegalVersionRow, PendingLegal, ProfileApp, ProfileFeature, QuotaAccount, QuotaPlatform, QuotaSettings, StoryEvent, StoryEventKind, StoryMedia, StoryMediaKind } from '../core/socle/types-admin.ts'
import type { AdminLegal, AdminProfile, UserStoryDetail } from '../core/socle/types-admin.ts'
export type { AdminLegal, AdminProfile, UserStoryDetail }
export type { AdminDashboard, AdminFeature, AdminQuotas, AdminUser, AdminUsers, AppKey, FeatureSource, FeatureState, KnownLimit, LegalDoc, LegalVersionRow, PendingLegal, ProfileApp, ProfileFeature, QuotaAccount, QuotaPlatform, QuotaSettings, StoryEvent, StoryEventKind, StoryMedia, StoryMediaKind }
export type { AdminDiffusion, AdminLevels, AdminNews, AdminNotifType, DraftFields, LegalDraft, LegalKind, MemberRole, MemberStatus, NewsFields, QuotaRule, QuotaUsage, RgpdAccount, RgpdArchive, RgpdSearch, StoryActor, StoryComment, StoryFields, StoryPriority, StoryStatus, UserStory, UsersFilter, UsersSort }

const send = <T>(method: string, path: string, body?: unknown) =>
  call<T>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) })

/** Version en vigueur (ou la version demandée) ; null s'il n'y en a pas : la page garde son texte d'origine. */
export async function getLegal(kind: LegalKind, version?: number | null): Promise<LegalDoc | null> {
  try { return await call<LegalDoc>(`/api/cm/legal/${kind}${version ? `?version=${version}` : ''}`) }
  catch (e) { if ((e as { status?: number }).status === 404) return null; throw e }
}
export const getLegalPending = () => call<{ pending: PendingLegal[] }>('/api/cm/legal/pending')
export const acceptLegal = (ids: number[]) => send<{ pending: PendingLegal[] }>('POST', '/api/cm/legal/accept', { ids })

// ---------- Quoi de neuf ----------
export const getNews = () => call<NewsItem[]>('/api/cm/changelog?platform=web')
export const getNewsUnseen = () => call<NewsUnseen>('/api/cm/changelog/unseen?platform=web')
export const markNewsSeen = () => send<{ ok: boolean }>('POST', '/api/cm/changelog/seen')

// ---------- « Notre vision » : feuille de route des réseaux ----------
/** Lignes publiques (sans compte) : la page /vision les affiche à la place de son contenu de repli. */
export const getVision = () => call<VisionPublique>('/api/cm/vision')
