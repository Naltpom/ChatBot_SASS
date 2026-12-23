// Nouvelle publication (même parcours que l'app) : 1. la vidéo (ou une image, un texte seul, un carrousel, une story,
// un son seul pour un podcast : compose-kinds.ts ; ou un sondage, un texte long, un fil Threads : ThreadsKindFields),
// puis titre et légende, public, droits, IA ;
// 2. les comptes et le jour / l'heure ; puis « Planifier » directement, ou « Réglages » (un onglet par compte,
// carrousel) quand un réseau en demande. Une fenêtre fait valider chaque compte avant l'envoi.
// Ce qui dépend de la plateforme (réglages, panneau d'options, problèmes, récapitulatif, conditions à accepter :
// TikTok et ses Content Sharing Guidelines…) vient du registre du Composer (apps/content/composer/platforms.ts).
// Rien n'est publié avant l'heure choisie (une vidéo YouTube longue peut partir à l'avance, privée jusque-là).
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { PlatformLogo } from '../../../ui/PlatformLogo'
import { AccountPicker } from '../../../ui/AccountPicker'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { ALL, ApiError, creatorInfo, createPost, getAccounts, putPart, submitPost, PLATFORM_LABEL, type Account, type Asset, type PostKind, type Rights, type Proposal } from '../../../lib/api'
import { deletePost, getAsset, getProposal, getRobot, putCover, RIGHTS_LABEL, RIGHTS_WARNING } from '../api'
import {
  accountAccepts, availableKinds, DOCUMENT_ACCEPT, isImageFile, isVideoFile, KIND_LABEL, mediaProblems, type MediaProblem,
} from './compose-kinds'
import { Avatar, Icon, Loading, Msg, Seg, Sheet } from '../../../ui/ui'
import { confirmDialog } from '../../../ui/confirm'
import { AssetGrid } from '../library'
import { NoAccount } from '../../espace/accounts'
import { fmtDuration, fmtSize, num, toLocalInput } from '../../../lib/format'
import { peekHandoff, takeFromHandoff } from '../../../lib/handoff'
import { KindGrid } from './KindGrid'
import { useLoad, useRole, useSession } from '../../../lib/session'
import { useChanged, useNow } from '../../../lib/hooks'
import { myDrawer, parseDrawer } from '../../../core/socle/spaces.ts'
import { driveVisible, isRotationCancelled } from '../../../core/socle/storage.ts'
import { platformOffMessage, postBlockedReason } from '../../../core/socle/networks.ts'
import { askRotation, depositError } from '../../espace/settings'
import { isThreadsTextKind, threadsKindLimits, THREADS_TEXT_KINDS } from '../../../core/apps/content/composer/threads-kinds'
import { emptyThreadsKind, threadsKindMessages, threadsKindRecap, threadsKindTargetOptions, type ThreadsKindValue } from './threads-kind-logic'
import { timeProblems } from './composer-time-logic'
import { ThreadsKindFields } from './ThreadsKindFields'
import { DateParts } from '../../../ui/DateParts'
import { AccountPager } from '../../../ui/AccountPager'
import { ReviewSheet } from './ReviewSheet'
import { dateLocale } from '../../../lib/dates'
import { t } from '../../../lib/i18n'
import { CM_PLATFORMS, platformDef, platformOfKey, PLATFORM_IDS } from '../../../platforms'
import { COMPOSER, mediaLimits, type Opts } from './platforms'
import { Section, type Common, type CommonChoices, type CreatorState, type Media } from './parts'
import type { InstaOpts } from './instagram'
import { sendCaptions, type YouTubeOpts } from './youtube'
import { Check } from '../../../ui/Check'
import { track } from '../../../lib/analytics'

// Réglages, panneaux et règles par plateforme : registre du Composer (apps/content/composer/platforms.ts). Repris par les
// parcours (pages/parcours) sous les noms d'avant.
export type { Opts } from './platforms'
export type { TikTokOpts } from './tiktok'
export type { YouTubeOpts } from './youtube'
export type { InstaOpts } from './instagram'
export type { ReplyControl, ThreadsOpts } from './threads'
export type { FacebookOpts } from './facebook'
export type { Common, Media } from './parts'
export { TikTokPanel } from './tiktok'
export { YouTubePanel } from './youtube'

const key = (a: Account) => `${a.platform}:${a.id}`
const handedOver = () => (new URLSearchParams(window.location.search).get('depuis') ? peekHandoff() : null)
const withCommon = (o: Record<string, Opts>, c: CommonChoices) => Object.fromEntries(Object.entries(o).map(([k, v]) => {
  const p = platformOfKey(k), common = p ? COMPOSER[p].applyCommon : undefined
  return [k, common ? common(v, c) : v]
}))

export function defaults(a: Account): Opts {
  return COMPOSER[a.platform].defaults(a)
}

/** Réglages d'un compte (écran) → options de cible de l'API. Repris par le parcours « planifier » (pages/parcours).
 *  `kind` : nature de la publication (lien joint : texte seul ; texte alternatif : image et carrousel). */
export function apiOptions(a: Account, o: Opts, hasCover = false, kind: PostKind = 'video'): Record<string, unknown> {
  return COMPOSER[a.platform].toApi(o, hasCover, kind)
}

const STEP_LABELS = ['Votre vidéo', 'Comptes et date', 'Réglages']

/** Problème du contenu (compose-kinds.ts) → phrase. */
function mediaText(m: MediaProblem, l: { imageMax: number; carouselMax: number; carouselImageMax: number }): string {
  if (m === 'need_image') return t('Choisissez une image.')
  if (m === 'image_type') return t('Image JPEG, PNG ou WebP seulement.')
  if (m === 'need_story') return t('Choisissez une photo ou une vidéo.')
  if (m === 'story_type') return t('Story : une photo (JPEG, PNG, WebP) ou une vidéo (MP4, MOV).')
  if (m === 'need_audio') return t('Choisissez un son (MP3 ou M4A).')
  if (m === 'audio_type') return t('Son MP3 ou M4A seulement.')
  if (m === 'audio_kind') return t('Un son seul se publie en nature « Son » (podcast).')
  if (m === 'need_document') return t('Choisissez un document PDF.')
  if (m === 'document_type') return t('Document PDF seulement.')
  if (m === 'image_size') return t('Image trop lourde ({max} au plus).', { max: fmtSize(l.imageMax) })
  if (m === 'carousel_count') return t('Un carrousel compte de 2 à {max} images ou vidéos.', { max: l.carouselMax })
  if (m === 'carousel_type') return t('Carrousel : images JPEG, PNG ou WebP et vidéos MP4 ou MOV seulement.')
  return t('Carrousel : chaque image fait {max} au plus.', { max: fmtSize(l.carouselImageMax) })
}

export default function Composer() {
  const { org: home, config, groups, group: currentGroup, account: currentAccount, ownerOf, spaces } = useSession()
  const nav = useNavigate()
  const { canEdit } = useRole()
  // Tous mes comptes (et ceux partagés avec moi) ; une publication = un seul propriétaire (espace).
  const accounts = useLoad(() => getAccounts(ALL), ['all'])
  const [file, setFile] = useState<File | null>(() => handedOver()?.file ?? null)        // vidéo, ou image (nature « image »)
  // Nature de la publication (compose-kinds.ts) et éléments d'un carrousel (Threads).
  const [kind, setKind] = useState<PostKind>('video')
  const [items, setItems] = useState<File[]>([])
  // Choix du sondage, texte long ou suites du fil : une saisie pour tous les comptes Threads, la légende en tête.
  const [threadsKind, setThreadsKind] = useState<ThreadsKindValue>(() => emptyThreadsKind(threadsKindLimits(config)))
  const [preview, setPreview] = useState<string | null>(() => handedOver()?.preview ?? null)
  const [duration, setDuration] = useState<number | null>(null)
  const [title, setTitle] = useState(() => handedOver()?.title.slice(0, 200) ?? '')
  const [caption, setCaption] = useState(() => handedOver()?.caption ?? '')
  const [rights, setRights] = useState<Rights | ''>('')       // droits d'auteur de l'œuvre (vide = non précisés)
  const [rightsNote, setRightsNote] = useState('')
  const [picked, setPicked] = useState<string[]>([])
  const [opts, setOpts] = useState<Record<string, Opts>>({})
  // Autre vidéo : les miniatures choisies (instants de l'ancienne vidéo) sont oubliées.
  const forgetCovers = () => setOpts(o => Object.fromEntries(Object.entries(o).map(([k, v]) => [k, 'coverMs' in v ? { ...v, coverMs: null } : v])))
  const [creators, setCreators] = useState<Record<string, CreatorState>>({})
  const [when, setWhen] = useState<'now' | 'at'>('at')
  // Heure proposée : dans une heure au moins, arrondie au quart d'heure suivant.
  const [at, setAt] = useState(() => { const d = new Date(Date.now() + 3600000); d.setMinutes(Math.ceil(d.getMinutes() / 15) * 15, 0, 0); return toLocalInput(d) })
  const [sameTime, setSameTime] = useState(true)
  const [times, setTimes] = useState<Record<string, string>>({})
  const [progress, setProgress] = useState<number | null>(null)
  const [cover, setCover] = useState<File | null>(null)          // image Instagram à part (facultative)
  const [coverUrl, setCoverUrl] = useState<string | null>(null)
  useEffect(() => () => { if (coverUrl) URL.revokeObjectURL(coverUrl) }, [coverUrl])
  const [err, setErr] = useState('')
  // Vidéo de la bibliothèque (dossier Drive) : rien à envoyer, téléchargée à l'heure de publication.
  const [params] = useSearchParams()
  const [asset, setAsset] = useState<Asset | null>(null)
  const [picking, setPicking] = useState(false)
  // Téléphone : en 3 étapes comme l'app (contenu → comptes et heure → réglages par réseau). Ordinateur : tout sur une vue.
  const [step, setStep] = useState<1 | 2 | 3>(1)
  const go = (n: 1 | 2 | 3) => { setStep(n); window.scrollTo(0, 0) }
  // Communs à tous les comptes (étape 1), recopiés dans les réglages des réseaux qui les connaissent.
  const [kids, setKids] = useState<'' | 'yes' | 'no'>('')
  const [ai, setAi] = useState(false)
  const [review, setReview] = useState(false)
  const [titleHelp, setTitleHelp] = useState(false)   // explication du titre, ouverte par le « i »
  const [captionOpen, setCaptionOpen] = useState(false)
  const textCard = useRef<HTMLElement>(null)
  const [pickQ, setPickQ] = useState('')
  const robot = useLoad(() => getRobot(), [])
  const [draft, setDraft] = useState<Proposal | null>(null)
  const [pendingAsset, setPendingAsset] = useState<Asset | null>(null)
  const all = accounts.data || []
  const chosen = all.filter(a => picked.includes(key(a)))
  // Tiroir de la publication (une publication = les comptes d'une seule personne) : celui des comptes choisis, sinon
  // celui du brouillon / de la vidéo (?org= : « perso », -N pour le tiroir de la personne N), sinon celui affiché.
  const fixed = parseDrawer(params.get('org'))
  const baseOrg = fixed !== undefined ? fixed : home
  const org = chosen.length ? chosen[0].org_id ?? null : draft && draft.org_id !== undefined ? draft.org_id ?? null : baseOrg
  const sameOrg = (a: Account) => (a.org_id ?? null) === org
  // Bibliothèque (dossiers Google Drive) : seulement pour un tiroir qui a déjà relié un Drive.
  const library = !!robot.data?.enabled && driveVisible(org == null ? myDrawer(spaces)?.storage : spaces.find(x => x.org_id === org)?.storage)
  // Nature acceptée par ce compte (Instagram géré par la routine : le Reel seulement).
  const accepts = (a: Pick<Account, 'platform' | 'mode'>, k: PostKind = kind) => accountAccepts(config?.post_kinds, k, a)
  const why = (a: Account): string | null => {
    const closed = postBlockedReason(a)
    if (closed) return t(closed)
    if (!a.can_publish) return a.needs_reconnect ? t('Indisponible : à reconnecter') : t('Indisponible')
    if (a.role === 'viewer') return t('Lecture seule')
    if (!accepts(a)) return a.platform === 'instagram' && a.mode === 'routine' && kind !== 'video'
      ? t('Reel seulement : compte géré par la routine')
      : t('Pas de « {kind} » sur {platform}', { kind: t(KIND_LABEL[kind]), platform: PLATFORM_LABEL[a.platform] })
    if ((chosen.length || asset || draft) && !sameOrg(a)) return t('Autre propriétaire : publication à part')
    return null
  }
  const busy = progress != null

  const add = (list: Account[]) => {
    const first = picked.length ? all.find(a => key(a) === picked[0]) : null
    // Brouillon (assistant, « À valider ») : l'espace du brouillon, pas celui affiché (ses comptes y sont).
    const where = first ? first.org_id ?? null : draft ? (draft.org_id ?? null)
      : (asset ? baseOrg : list.find(a => a.can_publish && a.role !== 'viewer')?.org_id ?? null)
    const fresh = list.filter(a => a.can_publish && a.role !== 'viewer' && accepts(a) && (a.org_id ?? null) === where && !picked.includes(key(a)))
    if (!fresh.length) return
    setPicked(p => [...p, ...fresh.map(key)])
    setOpts(o => {
      const n = { ...o }
      for (const a of fresh) {
        if (n[key(a)]) continue
        const d = defaults(a), common = COMPOSER[a.platform].applyCommon
        n[key(a)] = common ? common(d, { kids, ai }) : d
      }
      return n
    })
    for (const a of fresh) {
      if (!COMPOSER[a.platform].needsCreatorInfo) continue
      const k = key(a)
      setCreators(c => ({ ...c, [k]: 'loading' }))
    }
  }
  const toggle = (a: Account) => {
    const k = key(a)
    if (picked.includes(k)) setPicked(p => p.filter(x => x !== k))
    else add([a])
  }
  const groupAccounts = (gid: number) => {
    const g = groups.find(x => x.id === gid)
    return g ? all.filter(a => g.accounts.some(x => x.platform === a.platform && x.id === a.id)) : []
  }
  const onFile = (f: File | null) => {
    setFile(f); setDuration(null); setErr(''); setAsset(null); forgetCovers()
    if (preview) URL.revokeObjectURL(preview)
    setPreview(f ? URL.createObjectURL(f) : null)
    if (f && !title) setTitle(f.name.replace(/\.[^.]+$/, '').slice(0, 100))
  }
  const applyAsset = (a: Asset) => {
    setAsset(a); setPicking(false); setErr('')
    setFile(null); setPreview(null)
    setDuration(a.duration_sec); forgetCovers()
    setTitle(a.title.slice(0, 200))
    setCaption(a.caption || '')
    if (a.group_id) add(groupAccounts(a.group_id))
  }
  useEffect(() => {
    const id = Number(params.get('video'))
    if (!id || asset) return
    getAsset(baseOrg, id).then(a => { if (accounts.data) applyAsset(a); else setPendingAsset(a) }).catch(e => setErr((e as Error).message))
  }, [params]) // eslint-disable-line react-hooks/exhaustive-deps -- ?video= lu quand l'adresse change ; asset (une vidéo déjà choisie reste), baseOrg, accounts.data et applyAsset sont lus à ce moment
  // Vidéo passée par une autre page (Proto Cut, « Programmer » : ?depuis=proto-cut) : fichier, titre et légende pré-remplis.
  // Sa référence ne vaut que pour ce fichier-là : une autre vidéo choisie ensuite part sans référence.
  const [handoff] = useState<{ file: File; ref: string } | null>(() => { const h = handedOver(); return h?.ref ? { file: h.file, ref: h.ref } : null })
  useEffect(() => { if (params.get('depuis')) takeFromHandoff() }, [params])
  // Brouillon automatique (« À valider ») : vidéo, comptes, heure, titre et légende pré-remplis.
  useEffect(() => {
    const id = Number(params.get('brouillon'))
    if (!id) return
    // Lien de l'assistant : le brouillon peut être d'un autre espace que celui affiché, le serveur retrouve le sien.
    getProposal(baseOrg, id).catch(() => getProposal(null, id)).then(setDraft).catch(e => setErr((e as Error).message))
  }, [params]) // eslint-disable-line react-hooks/exhaustive-deps -- ?brouillon= lu quand l'adresse change ; baseOrg est lu à ce moment
  const draftChanged = useChanged(draft, accounts.data)
  const draftAsset = draftChanged && draft && accounts.data && draft.asset
  if (draftAsset) {
    const a = draftAsset
    setAsset(a); setFile(null); setDuration(a.duration_sec)
    setTitle((draft.title || a.title).slice(0, 200))
    setCaption(draft.caption ?? a.caption ?? '')
    add(all.filter(x => draft.accounts.some(k => k.key === key(x))))
    if (draft.scheduled_at) { setWhen('at'); setAt(toLocalInput(new Date(draft.scheduled_at))) }
  }
  if (pendingAsset && accounts.data) { applyAsset(pendingAsset); setPendingAsset(null) }

  const shown = useRef<string | null>(null)
  useLayoutEffect(() => { shown.current = preview; return () => { shown.current = null } }, [preview])
  useEffect(() => () => { if (preview) setTimeout(() => { if (shown.current !== preview) URL.revokeObjectURL(preview) }) }, [preview])

  // Filtre choisi sur l'accueil / le planning (un compte ou un groupe) : proposé d'office (une fois).
  const [preset, setPreset] = useState(false)
  if (!preset && accounts.data && (currentGroup || currentAccount)) {
    setPreset(true)
    add(currentAccount ? accounts.data.filter(a => key(a) === currentAccount) : currentGroup ? groupAccounts(currentGroup.id) : [])
  }
  if (draftAsset) {
    // Réglages par compte préparés (assistant) : repris dans les réglages de chaque réseau.
    const o = draft.options || {}
    // Limite d'âge : lue dans les options du premier compte d'un réseau qui la demande (YouTube).
    const kidsOf = (k: string) => { const p = platformOfKey(k); return p ? COMPOSER[p].kidsFromApi : undefined }
    const withKids = Object.entries(o).find(([k]) => kidsOf(k))
    const fromApi = withKids ? kidsOf(withKids[0]) : undefined
    const draftKids = withKids && fromApi?.(withKids[1])
    if (draftKids) setKids(draftKids)
    const anyAi = Object.values(o).some(v => v.is_aigc === true || v.synthetic_media === true)
    if (anyAi) setAi(true)
    const choices = { kids: draftKids || kids, ai: anyAi || ai }
    setOpts(cur => {
      const next = choices.kids !== kids || choices.ai !== ai ? withCommon(cur, choices) : { ...cur }
      for (const [k, v] of Object.entries(o)) { const p = platformOfKey(k); if (next[k] && p) next[k] = COMPOSER[p].fromApi(v, next[k]) }
      return next
    })
  }
  const asked = useRef(new Set<string>())
  useEffect(() => {
    for (const k of asked.current) if (creators[k] !== 'loading' || !picked.includes(k)) asked.current.delete(k)
    for (const a of accounts.data || []) {
      const k = key(a)
      if (!picked.includes(k) || creators[k] !== 'loading' || asked.current.has(k)) continue
      asked.current.add(k)
      creatorInfo(a.id).then(ci => setCreators(c => ({ ...c, [k]: ci })))
        .catch(e => setCreators(c => ({ ...c, [k]: { error: (e as Error).message } })))
    }
  }, [creators, picked, accounts.data])
  const set = <T extends Opts>(k: string, patch: Partial<T>) => setOpts(o => ({ ...o, [k]: { ...(o[k] as T), ...patch } }))

  // Natures de la grille : celles qu'une plateforme reçoit ; KindGrid grise celles qu'aucun de mes comptes ne reçoit.
  const kinds = availableKinds(config?.post_kinds, [...PLATFORM_IDS], THREADS_TEXT_KINDS)
  // Autre nature : le contenu choisi ne vaut plus, et les comptes qui ne l'acceptent pas sont retirés.
  const changeKind = (k: PostKind) => {
    if (busy || k === kind) return
    setKind(k); onFile(null); setItems([])
    setPicked(p => p.filter(x => { const a = all.find(y => key(y) === x); return !a || accepts(a, k) }))
  }
  const addItems = (list: FileList | null) => {
    if (!list?.length) return
    const add = [...list]
    setItems(cur => [...cur, ...add].slice(0, mediaLimits(config).carouselMax))
    if (!title) setTitle(add[0].name.replace(/\.[^.]+$/, '').slice(0, 100))
  }

  // Communs → réglages de chaque compte qui les connaît (YouTube : enfants, synthétique ; TikTok : IA).
  const changeCommon = (c: CommonChoices) => {
    if (c.kids === kids && c.ai === ai) return
    setKids(c.kids); setAi(c.ai)
    setOpts(o => withCommon(o, c))
  }
  // Contenu choisi (vidéo, image, éléments du carrousel ; texte seul, sondage, texte long, fil : rien à choisir) : la
  // carte du titre et de la légende apparaît, la page descend jusqu'à elle.
  const hasVideo = kind === 'text' || isThreadsTextKind(kind) || (kind === 'carousel' ? items.length > 0 : !!file || !!asset)   // story : le fichier
  useEffect(() => { if (hasVideo) setTimeout(() => textCard.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 150) }, [hasVideo])

  // Problèmes bloquants : contenu (étape 1), comptes et heure (étape 2), puis réglages de chaque compte.
  const accProblems = (a: Account): string[] => {
    const k = key(a), o = opts[k]
    if (!o) return []
    return COMPOSER[a.platform].problems(o, { ci: creators[k], duration, config, kind, file, title, caption, items })
  }
  const contentProblems = useMemo(() => {
    const out: string[] = []
    if (kind === 'video' && !file && !asset) out.push(t('Choisissez une vidéo.'))
    const limits = mediaLimits(config)
    for (const m of mediaProblems(kind, file, items, limits)) out.push(mediaText(m, limits))
    out.push(...threadsKindMessages(kind, caption, threadsKind, threadsKindLimits(config), t, num))
    if (!title.trim()) out.push(t('Donnez un titre à la publication.'))
    const size = kind === 'carousel' ? items.reduce((n, f) => n + f.size, 0) : file?.size || 0
    if (config && size > config.max_upload_bytes) {
      const max = fmtSize(config.max_upload_bytes)
      out.push(kind === 'audio' ? t('Son trop volumineux ({max} au plus).', { max })
        : kind === 'document' ? t('Document trop volumineux ({max} au plus).', { max }) : t('Vidéo trop volumineuse ({max} au plus).', { max }))
    }
    return out
  }, [file, asset, title, config, kind, items, caption, threadsKind])
  const now = useNow(30_000)
  const [clickedAt, setClickedAt] = useState(0)
  const targetProblems = useMemo(() => {
    const out: string[] = []
    if (!chosen.length) out.push(t('Choisissez au moins un compte.'))
    out.push(...timeProblems(Math.max(now, clickedAt), { when, at, sameTime, times, chosen }, t))
    if (chosen.some(a => COMPOSER[a.platform].requiresKids) && !kids) out.push(t('Indiquez la limite d’âge à l’étape 1 (YouTube le demande).'))
    return out
  }, [chosen, when, at, sameTime, times, kids, now, clickedAt])
  const problems = [...contentProblems, ...targetProblems, ...chosen.flatMap(a => accProblems(a).map(p => t('{account} : {problem}', { account: a.name || PLATFORM_LABEL[a.platform], problem: p })))]
  // Réglages compte par compte seulement si un réseau en demande (TikTok direct : visibilité à choisir à la main).
  const needSettings = chosen.some(a => COMPOSER[a.platform].needsSettings?.(opts[key(a)]))
    || chosen.some(a => accProblems(a).length > 0)

  const buildTarget = (a: Account) => {
    const k = key(a)
    const scheduled_at = when === 'now' ? null : new Date(sameTime ? at : (times[k] || at)).toISOString()
    return { platform: a.platform, account_id: a.id, scheduled_at, options: { ...apiOptions(a, opts[k], !!cover, kind), ...threadsKindTargetOptions(a.platform, kind, caption, threadsKind) } }
  }

  // Versions d'essai (Reels d'essai Instagram : capacité `trials`) : une publication chacune, reliée à la principale
  // (variant_of), en Reel d'essai sur le même compte ; vidéo de l'étape 1 si aucune autre n'est choisie.
  const sendVersions = async (mainId: number, rightsBody: Record<string, unknown>) => {
    if (kind !== 'video') return            // Reels d'essai : vidéo seulement
    let n = 1
    for (const a of chosen) {
      const i = opts[key(a)] as InstaOpts
      if (!platformDef(a.platform).trials || !i?.trial) continue
      for (const v of i.versions || []) {
        n += 1
        const target = { ...buildTarget(a), options: { ...buildTarget(a).options, caption: v.text, thumb_offset_ms: undefined } }
        const vt = `${title.trim()} · ${t('essai {n}', { n })}`.slice(0, 200)
        const video = v.file || file
        if (!video && asset) {
          const made = await createPost({ org_id: org, title: vt, caption: v.text, asset_id: asset.id, variant_of: mainId, ...rightsBody, targets: [target] })
          if (v.cover || cover) await putCover(made.post_id, (v.cover || cover) as File)
          continue
        }
        if (!video) continue
        // La principale est déjà validée : refuser de faire de la place pour une version ne fait que la sauter.
        const plan = await createPost({ org_id: org, title: vt, caption: v.text, file_name: video.name, video_size: video.size, variant_of: mainId, ...rightsBody, targets: [target] }, askRotation)
          .catch((e: unknown) => { if (isRotationCancelled(e)) return null; throw e })
        if (!plan) continue
        const parts = plan.part_count || 0, partSize = plan.part_size || video.size
        for (let p = 0; p < parts; p++) await putPart(plan.post_id, p, video.slice(p * partSize, Math.min(video.size, (p + 1) * partSize)))
        if (v.cover || cover) await putCover(plan.post_id, (v.cover || cover) as File)
        await submitPost(plan.post_id)
      }
    }
  }

  // draft : « Enregistrer en brouillon » : rien ne part, la publication attend dans Brouillons (sans versions d'essai).
  const publish = async (draft = false) => {
    const checkedAt = Date.now()
    if (timeProblems(checkedAt, { when, at, sameTime, times, chosen }, t).length) { setReview(false); setClickedAt(checkedAt); return }
    if (problems.length) { setReview(false); return }
    if ((rights === 'protected' || rights === 'unknown') && chosen.length
        && !await confirmDialog({
          title: t('Publier quand même sur {platforms} ?', { platforms: [...new Set(chosen.map(a => PLATFORM_LABEL[a.platform]))].join(', ') }),
          message: t(RIGHTS_WARNING), confirmLabel: t('Publier quand même'), danger: true,
        })) return
    const confirmedAt = Date.now()
    if (timeProblems(confirmedAt, { when, at, sameTime, times, chosen }, t).length) { setReview(false); setClickedAt(confirmedAt); return }
    setReview(false); setErr(''); setProgress(0)
    const rightsBody = { ...(rights ? { rights, rights_note: rightsNote.trim() || undefined } : {}), ...(draft ? { draft: true } : {}) }
    // `captionsLeft` : sous-titres YouTube refusés après l'enregistrement de la publication (le dire plutôt que la phrase habituelle).
    const done = (flash: string, captionsLeft: string | null = null) => {
      track(draft ? 'brouillon_cree' : 'video_programmee', { type: kind, nb: chosen.length, plateformes: [...new Set(chosen.map(a => a.platform))], maintenant: when === 'now' })
      nav(draft ? '/brouillons' : '/planning', { state: { flash: captionsLeft ?? (draft ? t('Brouillon enregistré : rien ne part.') : flash) } })
    }
    // Sous-titres : la cible YouTube doit exister, ils partent donc une fois la publication créée.
    const captions = (postId: number) => sendCaptions(postId, chosen.flatMap(a => (a.platform === 'youtube' ? [{ accountId: a.id, captions: (opts[key(a)] as YouTubeOpts).captions }] : [])))
    // Publication qui porte la référence du clip, tant qu'elle n'est pas validée : annulée si l'envoi échoue,
    // sinon elle garderait la référence pendant toute sa réception et bloquerait un nouvel envoi du clip.
    let unsubmittedRef: number | null = null
    try {
      if (kind === 'text' || isThreadsTextKind(kind)) {
        // Texte seul, sondage, texte long, fil : rien à envoyer, la publication est prête tout de suite.
        await createPost({ org_id: org, kind, title: title.trim(), caption, video_size: 0, ...rightsBody, targets: chosen.map(buildTarget) })
        done(when === 'now' ? t('Publication lancée.') : t('Publication programmée.'))
        return
      }
      if (kind === 'carousel') {
        // Carrousel (Threads) : chaque élément envoyé par morceaux à part, puis validation de l'ensemble.
        const plan = await createPost({ org_id: org, kind, title: title.trim(), caption, items: items.map(f => ({ file_name: f.name, size: f.size })),
          ...rightsBody, targets: chosen.map(buildTarget) }, askRotation)
        const partSize = plan.part_size || 1, totalBytes = items.reduce((n, f) => n + f.size, 0) || 1
        let sent = 0
        for (const it of plan.items || []) {
          const f = items[it.index]
          for (let i = 0; i < it.part_count; i++) {
            const chunk = f.slice(i * partSize, Math.min(f.size, (i + 1) * partSize))
            await putPart(plan.post_id, i, chunk, it.index)
            sent += chunk.size; setProgress(sent / totalBytes)
          }
        }
        await submitPost(plan.post_id)
        done(when === 'now' ? t('Publication lancée.') : t('Publication programmée.'))
        return
      }
      if (asset) {
        const made = await createPost({ org_id: org, title: title.trim(), caption, asset_id: asset.id, ...rightsBody, targets: chosen.map(buildTarget) })
        if (cover) await putCover(made.post_id, cover)
        const captionsLeft = await captions(made.post_id)
        if (!draft) await sendVersions(made.post_id, rightsBody)
        done(when === 'now' ? t('Publication lancée depuis la bibliothèque.') : t('Publication programmée : la vidéo sera récupérée dans le Drive à l’heure prévue.'), captionsLeft)
        return
      }
      if (!file) return
      // Référence sur la publication principale seulement : une version d'essai qui la porterait serait refusée (409).
      const ref = kind === 'video' && handoff?.file === file ? handoff.ref : undefined
      const plan = await createPost({ org_id: org, kind, title: title.trim(), caption, file_name: file.name, video_size: file.size, ...rightsBody,
        ...(ref ? { ref } : {}), targets: chosen.map(buildTarget) }, askRotation)
      if (ref) unsubmittedRef = plan.post_id
      const parts = plan.part_count || 0, partSize = plan.part_size || file.size
      for (let i = 0; i < parts; i++) {
        await putPart(plan.post_id, i, file.slice(i * partSize, Math.min(file.size, (i + 1) * partSize)))
        setProgress((i + 1) / parts)
      }
      if (cover && kind === 'video') await putCover(plan.post_id, cover)
      await submitPost(plan.post_id)
      unsubmittedRef = null
      const captionsLeft = await captions(plan.post_id)
      if (!draft) await sendVersions(plan.post_id, rightsBody)
      done(when === 'now' ? t('Publication lancée.') : t('Publication programmée.'), captionsLeft)
    } catch (e) {
      if (unsubmittedRef !== null) await deletePost(unsubmittedRef).catch(() => undefined)
      const off = platformOffMessage(e)
      setErr(e instanceof ApiError && e.status === 409 && e.data?.code === 'duplicate_ref'
        ? t('Ce clip est déjà programmé dans le planning.') : off ? t(off[0], off[1]) : depositError(e))
      setProgress(null)
    }
  }

  // Conditions à accepter (TikTok : Music Usage Confirmation, et Branded Content Policy pour un contenu de marque).
  const legal = PLATFORM_IDS.flatMap(p => {
    const l = COMPOSER[p].legal, mine = chosen.filter(a => a.platform === p)
    return l && mine.length ? [{ p, Note: l.Note, branded: mine.some(a => l.branded(opts[key(a)])) }] : []
  })
  const total = needSettings || step === 3 ? 3 : 2
  const timeOf = (a: Account) => new Date(sameTime ? at : (times[key(a)] || at))
  const media: Media = { src: preview || asset?.stream || (asset ? `/api/cm/assets/${asset.id}/stream` : null), duration }
  const common: Common = { title, caption }
  const panel = (a: Account) => {
    const k = key(a), o = opts[k]
    if (!o) return null
    const { Panel } = COMPOSER[a.platform]
    return <Panel account={a} o={o} ci={creators[k]} busy={busy} set={p => set(k, p)} media={media} common={common} mainCaption={caption}
                  kind={kind} config={config} duration={duration}
                  image={{ url: coverUrl, fromDrive: !!asset?.has_cover,
                           pick: f => { if (coverUrl) URL.revokeObjectURL(coverUrl); setCover(f); setCoverUrl(f ? URL.createObjectURL(f) : null) } }} />
  }
  const recap = (a: Account): [string, string][] => {
    const o = opts[key(a)]
    if (!o) return []
    const rows = COMPOSER[a.platform].recap(o, { kind, duration, config, title, caption, hasCover: !!cover })
    return a.platform === 'threads' ? [...rows, ...threadsKindRecap(kind, threadsKind, threadsKindLimits(config), t, num)] : rows
  }
  const canPlan = canEdit && !busy && !contentProblems.length && !targetProblems.length
  const planBtn = (
    <button type="button" className="btn btn-primary btn-lg" disabled={!canPlan} onClick={() => setReview(true)}>
      <Icon name={when === 'now' ? 'bolt' : 'clock'} />{when === 'now' ? t('Publier') : t('Planifier')}
    </button>
  )
  const blocking = step === 1 ? contentProblems : step === 2 ? targetProblems : problems
  const stepLabel = step === 1 && kind !== 'video' ? t('Votre publication') : t(STEP_LABELS[step - 1])

  // Rien à publier sans compte : on le dit d'abord, au lieu de laisser remplir un formulaire qui ne peut pas partir.
  if (accounts.data && all.length === 0) return (
    <NoAccount title={t('Connectez un compte pour publier')} icon="plus">
      {t('Une publication part sur un ou plusieurs comptes TikTok, YouTube, Instagram, Threads ou Facebook. Connectez-en un, puis revenez ici.')}
    </NoAccount>
  )

  return (
    <div className="compose-flow col" style={{ gap: 16 }}>
      <div className="steps" aria-label={t('Étape {step} sur {total} : {label}', { step, total, label: stepLabel })}>
        <div className="row between small"><span className="strong">{stepLabel}</span><span className="muted">{t('Étape {step} sur {total}', { step, total })}</span></div>
        <div className="steps-bar" aria-hidden="true">{Array.from({ length: total }, (_, n) => <span key={n} className={n < step ? 'on' : ''} />)}</div>
      </div>
      {!canEdit && <Msg kind="err">{t('Vous êtes en « Lecture seule » sur ces comptes : demandez « Peut publier » à leur propriétaire.')}</Msg>}
      {accounts.loading && !accounts.data && <Loading />}

      {step === 1 && (
        <>
          <section className="card col" style={{ gap: 12 }} aria-label={kind === 'video' ? t('Vidéo') : t('Contenu')}>
            {kinds.length > 1 && (
              <KindGrid kinds={kinds} value={kind} onChange={changeKind} postKinds={config?.post_kinds}
                        maxUploadBytes={config?.max_upload_bytes} accounts={all} ready={!!accounts.data} />
            )}
            {kind === 'story' && (
              <>
                {file && <span className="small"><span className="strong">{file.name}</span> <span className="muted">· {fmtSize(file.size)}{isVideoFile(file) ? ` · ${fmtDuration(duration)}` : ''}</span></span>}
                {preview && file && isImageFile(file) && <img src={preview} alt={t('Photo choisie')} style={{ width: '100%', maxHeight: 420, objectFit: 'contain', borderRadius: 12, background: 'var(--surface-2)' }} />}
                {preview && file && !isImageFile(file) && (
                  <video src={preview} controls muted playsInline preload="metadata" onLoadedMetadata={e => setDuration(e.currentTarget.duration)}
                         style={{ width: '100%', maxHeight: 420, borderRadius: 12, background: '#000' }} />
                )}
                <label className="btn">
                  <Icon name="upload" />{file ? t('Autre fichier') : t('Choisir une photo ou une vidéo')}
                  <input type="file" accept="image/jpeg,image/png,image/webp,video/mp4,video/quicktime,.jpg,.jpeg,.png,.webp,.mp4,.mov" disabled={busy} className="sr-only" onChange={e => onFile(e.target.files?.[0] || null)} />
                </label>
                <span className="tiny muted" style={{ textAlign: 'center' }}>{t('Story (Instagram, Facebook) : une photo ou une vidéo de 3 à 60 s, verticale de préférence. Visible 24 h, sans légende ni sticker.')}</span>
              </>
            )}
            {kind === 'image' && (
              <>
                {file && <span className="small"><span className="strong">{file.name}</span> <span className="muted">· {fmtSize(file.size)}</span></span>}
                {preview && <img src={preview} alt={t('Image choisie')} style={{ width: '100%', maxHeight: 420, objectFit: 'contain', borderRadius: 12, background: 'var(--surface-2)' }} />}
                <label className="btn">
                  <Icon name="upload" />{file ? t('Autre image') : t('Choisir une image')}
                  <input type="file" accept="image/jpeg,image/png,image/webp,.jpg,.jpeg,.png,.webp" disabled={busy} className="sr-only" onChange={e => onFile(e.target.files?.[0] || null)} />
                </label>
                {!file && <span className="tiny muted" style={{ textAlign: 'center' }}>{t('Une image JPEG ou PNG (WebP : Instagram seulement), 8 Mo au plus sur Instagram et Threads, 10 Mo sur Facebook.')}</span>}
              </>
            )}
            {kind === 'carousel' && (
              <>
                {items.length > 0 && (
                  <ol className="col small" style={{ gap: 6, margin: 0, paddingLeft: 20 }} aria-label={t('Éléments du carrousel')}>
                    {items.map((f, i) => (
                      <li key={`${i}-${f.name}`}>
                        <span className="row-nw" style={{ gap: 8, alignItems: 'center' }}>
                          <span className="grow ellipsis"><span className="strong">{f.name}</span> <span className="muted">· {isImageFile(f) ? t('image') : t('vidéo')} · {fmtSize(f.size)}</span></span>
                          <button type="button" className="btn btn-sm btn-ghost" disabled={busy} aria-label={t('Retirer {name}', { name: f.name })}
                                  onClick={() => setItems(l => l.filter((_, j) => j !== i))}><Icon name="close" size={14} /></button>
                        </span>
                      </li>
                    ))}
                  </ol>
                )}
                {items.length < mediaLimits(config).carouselMax && (
                  <label className="btn">
                    <Icon name="plus" />{items.length ? t('Ajouter des éléments') : t('Choisir les images et vidéos')}
                    <input type="file" multiple accept="image/jpeg,image/png,image/webp,video/mp4,video/quicktime,.jpg,.jpeg,.png,.webp,.mp4,.mov" disabled={busy} className="sr-only"
                           onChange={e => { addItems(e.target.files); e.target.value = '' }} />
                  </label>
                )}
                <span className="tiny muted" style={{ textAlign: 'center' }}>{t('De 2 à {max} images (JPEG, PNG) ou vidéos (MP4, MOV), dans l’ordre d’affichage. Instagram : 20 éléments au plus ; Facebook : 10 photos, sans vidéo.', { max: mediaLimits(config).carouselMax })}</span>
              </>
            )}
            {kind === 'audio' && (
              <>
                {file && <span className="small"><span className="strong">{file.name}</span> <span className="muted">· {fmtSize(file.size)}{duration ? ` · ${fmtDuration(duration)}` : ''}</span></span>}
                {preview && <audio src={preview} controls preload="metadata" onLoadedMetadata={e => setDuration(e.currentTarget.duration)} style={{ width: '100%' }} />}
                <label className="btn">
                  <Icon name="upload" />{file ? t('Autre son') : t('Choisir un son')}
                  <input type="file" accept="audio/mpeg,audio/mp4,audio/x-m4a,.mp3,.m4a" disabled={busy} className="sr-only" onChange={e => onFile(e.target.files?.[0] || null)} />
                </label>
                <span className="tiny muted" style={{ textAlign: 'center' }}>{t('Un épisode de podcast : MP3 ou M4A, gardé tel quel dans le flux de l’émission.')}</span>
              </>
            )}
            {kind === 'document' && (
              <>
                {file && <span className="small"><span className="strong">{file.name}</span> <span className="muted">· {fmtSize(file.size)}</span></span>}
                <label className="btn">
                  <Icon name="upload" />{file ? t('Autre document') : t('Choisir un document PDF')}
                  <input type="file" accept={DOCUMENT_ACCEPT} disabled={busy} className="sr-only" onChange={e => onFile(e.target.files?.[0] || null)} />
                </label>
                <span className="tiny muted" style={{ textAlign: 'center' }}>{t('Un PDF de {max} et 300 pages au plus, publié sur LinkedIn. Le titre de la publication devient le titre du document.', { max: fmtSize(config?.linkedin_document_max_bytes || 100 * 1024 * 1024) })}</span>
              </>
            )}
            {kind === 'text' && <p className="small muted" style={{ margin: 0 }}>{t('Publication de texte seul, sans fichier : le texte est la légende ci-dessous (modifiable pour chaque compte, avec un lien si besoin).')}</p>}
            {kind === 'video' && <>
            {asset && (
              <div className="row-nw" style={{ gap: 12, alignItems: 'flex-start' }}>
                {asset.thumbnail ? <img src={asset.thumbnail} alt="" width={72} height={104} style={{ width: 72, height: 104, objectFit: 'cover', borderRadius: 10, flex: 'none', background: 'var(--surface-2)' }} />
                  : <span style={{ width: 72, height: 104, borderRadius: 10, background: 'var(--surface-2)', flex: 'none' }} />}
                <div className="col small grow" style={{ gap: 4, minWidth: 0 }}>
                  <span className="strong ellipsis">{asset.name}</span>
                  <span className="muted">{fmtDuration(asset.duration_sec)}{asset.size ? ` · ${fmtSize(asset.size)}` : ''}</span>
                  <span className="muted row-nw" style={{ gap: 6 }}><Icon name="layers" size={14} /><span className="ellipsis">{asset.source_name}{asset.folder ? ` / ${asset.folder}` : ''}</span></span>
                </div>
              </div>
            )}
            {file && <span className="small"><span className="strong">{file.name}</span> <span className="muted">· {fmtSize(file.size)} · {fmtDuration(duration)}</span></span>}
            {preview && (
              <video src={preview} controls muted playsInline preload="metadata" onLoadedMetadata={e => setDuration(e.currentTarget.duration)}
                     style={{ width: '100%', maxHeight: 420, borderRadius: 12, background: '#000' }} />
            )}
            <div className="row-nw" style={{ gap: 8 }}>
              {library && (
                <button type="button" className="btn" style={{ flex: 1 }} disabled={busy} onClick={() => setPicking(true)}><Icon name="layers" />{t('Bibliothèque')}</button>
              )}
              <label className="btn" style={{ flex: 1 }}>
                <Icon name="upload" />{file ? t('Autre fichier') : t('Fichier')}
                <input type="file" accept="video/mp4,video/quicktime,video/webm,.mp4,.mov,.webm" disabled={busy} className="sr-only"
                       onChange={e => onFile(e.target.files?.[0] || null)} />
              </label>
            </div>
            {!hasVideo && <span className="tiny muted" style={{ textAlign: 'center' }}>{t('MP4 ou MOV, vertical ou horizontal, {max} au plus', { max: config ? fmtSize(config.max_upload_bytes) : t('1 Go') })}</span>}
            </>}
          </section>

          {hasVideo && (
            <section className="card col" style={{ gap: 14, scrollMarginTop: 80 }} ref={textCard} aria-label={t('Titre et légende')}>
              {/* « i » : l'explication s'ouvre sous le libellé (pas de fenêtre du navigateur). */}
              <div className="field">
                <span className="row-nw" style={{ gap: 6 }}><label htmlFor="cm-post-title">{t('Titre')}</label>
                  <button type="button" className="icon-btn btn-ghost" style={{ minHeight: 0, padding: 2 }} aria-label={t('À quoi sert le titre')}
                          aria-expanded={titleHelp} aria-controls="cm-post-title-help" onClick={() => setTitleHelp(o => !o)}>
                    <Icon name="info" size={16} />
                  </button>
                </span>
                {titleHelp && <span id="cm-post-title-help" className="field-hint field-help">{t('Le titre est le nom de la publication dans votre planning. Il est aussi proposé aux réseaux qui acceptent un titre (modifiable pour chacun dans les réglages).')}</span>}
                <input id="cm-post-title" className="input" value={title} maxLength={200} disabled={busy} onChange={e => setTitle(e.target.value)} placeholder={t('Ex. : Tuto coiffure en 30 secondes')}
                       aria-describedby={titleHelp ? 'cm-post-title-help' : undefined} />
              </div>
              {isThreadsTextKind(kind) ? (
                <ThreadsKindFields kind={kind} text={caption} onText={setCaption} value={threadsKind} onChange={setThreadsKind}
                                   limits={threadsKindLimits(config)} busy={busy} hint={kind === 'poll' ? t('Même sondage pour tous les comptes choisis (Threads et LinkedIn).') : t('Même saisie pour tous les comptes Threads choisis.')} />
              ) : <label className="field">
                <span className="row between">{t('Légende')}
                  {caption.length > 120 && <button type="button" className="linkbtn small" onClick={() => setCaptionOpen(o => !o)} aria-expanded={captionOpen}>{captionOpen ? t('Réduire') : t('Tout afficher')}</button>}
                </span>
                <textarea className="textarea" value={caption} disabled={busy} onChange={e => setCaption(e.target.value)} maxLength={2200}
                          rows={captionOpen ? Math.min(30, caption.split('\n').length + Math.ceil(caption.length / 60)) : 4}
                          placeholder={kind === 'text' ? t('Le texte de la publication, avec vos #hashtags') : t('Le texte sous la vidéo, avec vos #hashtags')} />
                <span className="field-hint">{t('{count} / 2 200 · {n} hashtag(s)', { count: caption.length.toLocaleString(dateLocale()), n: (caption.match(/#/g) || []).length })}</span>
              </label>}
            </section>
          )}

          {hasVideo && (
            <section className="card col" style={{ gap: 14 }} aria-label={t('Public, droits et IA')}>
              <div className="col" style={{ gap: 6 }}>
                <span className="small strong">{t('Limite d’âge')}</span>
                <Seg<'' | 'yes' | 'no'> label={t('Vidéo conçue pour les enfants')} value={kids} onChange={v => !busy && changeCommon({ kids: v, ai })}
                     options={[['no', t('Tout public')], ['yes', t('Pour les enfants')]]} />
                <span className="field-hint">{t('« Pour les enfants » : conçue avant tout pour les moins de 13 ans (YouTube le demande à chaque vidéo).')}</span>
              </div>
              <div className="col" role="group" aria-labelledby="t-droits" style={{ gap: 6, borderTop: '1px solid var(--border)', paddingTop: 12 }}>
                <span id="t-droits" className="small strong">{t('Droits d’auteur')}</span>
                <span className="field-hint">{t('La vidéo reprend-elle une œuvre (musique, chorégraphie, extrait) ?')}</span>
                <div className="seg" role="radiogroup" aria-label={t('Droits d’auteur')}>
                  {(['public_domain', 'protected', 'unknown'] as Rights[]).map(r => (
                    <button key={r} type="button" role="radio" aria-checked={rights === r} aria-pressed={rights === r} disabled={busy}
                            onClick={() => setRights(rights === r ? '' : r)}>{t(RIGHTS_LABEL[r])}</button>
                  ))}
                </div>
                {(rights === 'protected' || rights === 'unknown') && <div role="alert" className="msg msg-warn">{t(RIGHTS_WARNING)}</div>}
                {rights && <input className="input" value={rightsNote} maxLength={300} disabled={busy} onChange={e => setRightsNote(e.target.value)}
                                  placeholder={t('Note (ex. reprise — Wicked, Stephen Schwartz)')} aria-label={t('Note sur les droits')} />}
              </div>
              <div style={{ borderTop: '1px solid var(--border)', paddingTop: 12 }}>
                <Check label={t('Contenu généré ou modifié par IA')} checked={ai} disabled={busy} onChange={v => changeCommon({ kids, ai: v })}
                       hint={t('Une personne, un lieu ou un événement réaliste créé ou modifié (IA comprise). Signalé à YouTube et TikTok.')} />
              </div>
            </section>
          )}
        </>
      )}

      {step === 2 && (
        <>
          <Section title={t('Comptes')} aside={chosen.length ? (chosen.length > 1 ? t('{n} comptes', { n: chosen.length }) : t('{n} compte', { n: chosen.length })) : undefined}>
            {chosen.length > 0 && (
              <ul className="chosen" aria-label={t('Comptes choisis')}>
                {chosen.map(a => (
                  <li key={key(a)} className="fchip fchip-acc">
                    <span className="fchip-av"><Avatar src={a.avatar_url} name={a.name} size="sm" /><PlatformLogo platform={a.platform} size={12} /></span>
                    <span className="ellipsis" style={{ maxWidth: 160 }}>{a.name}</span>
                    <button type="button" className="chosen-x" aria-label={t('Retirer {name}', { name: a.name })} disabled={busy} onClick={() => toggle(a)}><Icon name="close" size={14} /></button>
                  </li>
                ))}
              </ul>
            )}
            <AccountPicker mode="multi" accounts={all} groups={groups} picked={picked}
                           onChange={keys => {
                             if (busy) return
                             const added = all.filter(a => keys.includes(key(a)) && !picked.includes(key(a)))
                             setPicked(p => p.filter(k => keys.includes(k)))
                             add(added)
                           }}
                           disabled={why} ownerOf={ownerOf}
                           detail={a => `${PLATFORM_LABEL[a.platform]}${CM_PLATFORMS[a.platform].pickerDetail(a)}`} />
          </Section>
          <Section title={t('Quand')}>
            <Seg<'at' | 'now'> label={t('Quand')} value={when} onChange={v => !busy && setWhen(v)} options={[['at', t('Planifier')], ['now', t('Tout de suite')]]} />
            {when === 'at' ? (
              <div className="col" style={{ gap: 12 }}>
                {sameTime && <DateParts value={new Date(at)} onChange={d => setAt(toLocalInput(d))} disabled={busy} />}
                {chosen.length > 1 && <Check label={t('Même jour et heure pour tous les comptes')} checked={sameTime} onChange={setSameTime} disabled={busy} />}
                {!sameTime && chosen.map(a => (
                  <DateParts key={key(a)} label={`${a.name} (${PLATFORM_LABEL[a.platform]})`} value={new Date(times[key(a)] || at)} disabled={busy}
                             onChange={d => setTimes(t => ({ ...t, [key(a)]: toLocalInput(d) }))} />
                ))}
              </div>
            ) : <span className="small muted">{t('La publication part dès que la vidéo est envoyée.')}</span>}
          </Section>
        </>
      )}

      {step === 3 && (
        <AccountPager accounts={chosen} render={panel} problems={a => accProblems(a).length} disabled={busy}
                      onRemove={a => { toggle(a); if (chosen.length <= 1) go(2) }} />
      )}

      {step > 1 && legal.map(({ p, Note, branded }) => (
        <p key={p} className="tiny muted" style={{ margin: 0 }}>
          <Note branded={branded} />
          {' '}{t('Le traitement peut prendre quelques minutes avant que la vidéo soit visible.')}
        </p>
      ))}
      {err && <Msg kind="err">{err}</Msg>}

      <div className="actionbar">
        <div className="col" style={{ gap: 6, flex: 1, minWidth: 0 }}>
          <span className="small muted ellipsis">{busy ? (kind === 'video' ? t('Envoi de la vidéo… {pct} %', { pct: Math.round((progress || 0) * 100) }) : t('Envoi… {pct} %', { pct: Math.round((progress || 0) * 100) })) : blocking[0] || (step === 2 && !needSettings && chosen.length
            ? <button type="button" className="linkbtn" onClick={() => go(3)}>{t('Régler chaque compte (facultatif)')}</button> : '')}</span>
          {busy && <div className="progress"><span style={{ width: `${Math.round((progress || 0) * 100)}%` }} /></div>}
        </div>
        <div className="row-nw" style={{ gap: 8 }}>
          {step > 1 ? <button type="button" className="btn" disabled={busy} onClick={() => go((step - 1) as 1 | 2)}><Icon name="left" />{t('Retour')}</button>
            : <Link className="btn" to="/planning">{t('Annuler')}</Link>}
          {step === 1 && <button type="button" className="btn btn-primary btn-lg" disabled={contentProblems.length > 0} onClick={() => go(2)}>{t('Suivant')}<Icon name="right" /></button>}
          {step === 2 && (needSettings
            ? <button type="button" className="btn btn-primary btn-lg" disabled={targetProblems.length > 0} onClick={() => go(3)}>{t('Suivant · réglages')}<Icon name="right" /></button>
            : planBtn)}
          {step === 3 && planBtn}
        </div>
      </div>

      {review && (
        <ReviewSheet onClose={() => setReview(false)} accounts={chosen} busy={busy} finalLabel={when === 'now' ? t('Valider et publier') : t('Valider et planifier')}
                     when={a => (when === 'now' ? null : timeOf(a))} recap={recap} problems={accProblems} renderEdit={panel}
                     onRemove={a => toggle(a)} onDone={() => publish()} onDraft={() => publish(true)} />
      )}
      {picking && (
        <Sheet title={t('Choisir dans la bibliothèque')} onClose={() => setPicking(false)}>
          <div className="col" style={{ gap: 12 }}>
            <input className="input" type="search" placeholder={t('Rechercher (nom, légende, dossier)')} aria-label={t('Rechercher une vidéo')}
                   value={pickQ} onChange={e => setPickQ(e.target.value)} />
            <AssetGrid state="all" q={pickQ.trim()} onOpen={applyAsset} />
            <Link className="small" to="/bibliotheque">{t('Gérer les dossiers Drive')}</Link>
          </div>
        </Sheet>
      )}
    </div>
  )
}

