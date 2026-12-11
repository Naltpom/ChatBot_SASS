// Nouvelle publication, deux grandes étapes : 1. la vidéo, puis (carte qui apparaît) titre et légende, puis public,
// droits et IA ; 2. les comptes et le jour / l'heure. Ensuite « Planifier » directement, ou « Réglages » (un onglet par
// compte, on glisse de l'un à l'autre) quand un réseau en demande (TikTok). Avant l'envoi, une fenêtre fait valider
// chaque compte (modifiable sur place, ou retiré). Mêmes règles que cm/src/pages/Composer.tsx.
// Paramètres : `asset` (vidéo de la bibliothèque) et `proposal` (brouillon automatique « À valider »).
// Nature, selon les comptes et ce que le serveur annonce : vidéo, image, texte, carrousel, story, son (podcast), sondage,
// texte long et fil de posts (Threads, saisie unique pour tous ses comptes), document PDF (LinkedIn) ; les comptes
// d'un réseau qui ne l'accepte pas sont grisés.
import * as Haptics from 'expo-haptics'
import { File } from 'expo-file-system'
import { Stack, useLocalSearchParams, usePreventRemove, useRouter } from 'expo-router'
import { useSharedVideo } from '../lib/share'
import { depositError, StorageBanner } from '../features/storage'
import AsyncStorage from '@react-native-async-storage/async-storage'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Text, View, type ScrollViewInstance } from 'react-native'
import {
  creatorInfo, getCalendar, sendFeedback, type AbandonReason, isRisky, type Rights, getAccounts, getAsset, getProposal, getRobot, PLATFORM_LABEL,
  type Account, type Asset, type PostKind,
} from '../lib/api'
import { fmtDuration, fmtSize, num, TIKTOK_PRIVACY } from '../lib/format'
import { useLoad, useRole, useSession } from '../lib/session'
import { Button, Msg, Screen, Txt } from '../ui/kit'
import { StepProgress } from '../ui/Progress'
import { locale, t } from '../lib/i18n'
import { useTheme } from '../ui/theme'
import {
  accKey, fromApiOptions, accountProblems, captionCount, defaults, fileNameOf, groupAccounts, landingDay, nearbyPosts, earliestSlot,
  needsOptions, recapOf, stepProblems, tooClose, carouselRange, accountKindProblem, mediaFacts, offeredKinds, platformOfKey,
  titleFromFile, withCommon, type ComposeState, type CreatorState, type Opts,
} from '../features/planning/compose'
import { AbandonSheet } from '../features/planning/AbandonSheet'
import { AccountSheet } from '../features/planning/AccountSheet'
import { backChoice, composeHasContent, FEEDBACK_ASKED_KEY, feedbackDue } from '../features/planning/compose-back-logic'
import { draftKeyOf, draftStep, draftUsable, type ComposeDraft } from '../features/planning/compose-draft-logic'
import { pickCoverFile, pickDocumentFile, pickImageFile, pickItemFiles, pickSoundFile, pickStoryFile, pickVideoFile, type Cover, type PickedVideo } from '../features/planning/compose-pickers'
import { confirmProtected, sendingLabel, sendPost, sentFlash, trackSent, type SendResume } from '../features/planning/compose-send'
import { ComposeAudienceCard } from '../features/planning/ComposeAudienceCard'
import { ComposeFooter } from '../features/planning/ComposeFooter'
import { ComposeMediaCard } from '../features/planning/ComposeMediaCard'
import { ComposeTargetsStep } from '../features/planning/ComposeTargetsStep'
import { ComposeTextCard } from '../features/planning/ComposeTextCard'
import { LibrarySheet } from '../features/planning/LibrarySheet'
import { apiUrl, useAuthHeaders } from '../features/planning/media'
import type { Common, Media } from '../features/planning/Panels'
import { APP_PLATFORMS, PLATFORM_IDS } from '../lib/platforms'
import { accountDetail, composerUi, PLATFORM_UI } from '../lib/platforms-ui'
import { useNow } from '../features/planning/ui'
import { useNow as useTicker } from '../lib/hooks'
import {
  emptyThreadsKind, isThreadsTextKind, readThreadsKindDraft, threadsKindHasContent, threadsKindLimits, type ThreadsKindState,
} from '../features/planning/threads-kind'
import { AccountPager } from '../features/planning/AccountPager'
import { ReviewSheet } from '../features/planning/ReviewSheet'
import { fmtTime as fmtMs } from '../features/planning/FramePicker'
import { parseDrawer } from '../core/spaces.ts'
import { driveVisible } from '../core/storage.ts'
import { platformOffMessage } from '../core/networks.ts'
import { isLongVideo } from '../core/youtube.ts'
import { useChanged, useChangedOrMount } from '../lib/hooks'

const DRIVE_TIP = 'déposez vos vidéos dans votre dossier Drive : elles arrivent dans la Bibliothèque, prêtes à planifier.'
const TIPS = [
  'vous pouvez fermer l’app : l’envoi reprend où il s’est arrêté.',
  DRIVE_TIP,
  'une légende écrite une fois part sur chaque compte ; vous pouvez l’adapter par réseau.',
  'les heures de 18 h à 21 h marchent souvent bien pour les vidéos courtes.',
]

const landingStamp = () => String(Date.now())

export default function NewPost() {
  const { c } = useTheme()
  const router = useRouter()
  const params = useLocalSearchParams<{ asset?: string; proposal?: string; shared?: string; org?: string; first?: string }>()
  const sharedVideo = useSharedVideo()
  const { me, org, config, groups, group: currentGroup, account: currentAccount, refresh: refreshSession, spaces: spacesAll } = useSession()
  // Rôle relu à l'ouverture (un administrateur a pu le changer depuis).
  useEffect(() => { refreshSession() }, []) // eslint-disable-line react-hooks/exhaustive-deps -- une seule fois à l'ouverture ; refreshSession est lue à ce moment
  const { canEdit } = useRole()
  const accounts = useLoad(() => getAccounts({ org: null, group: null, sel: ['all'] }), [], 'compose-all')
  const robot = useLoad(() => getRobot().catch(() => null), [], 'robot')
  const headers = useAuthHeaders()
  // Tiroir où part la publication : bandeau de son stockage ; Bibliothèque et astuce Drive seulement s'il a un Drive.
  const drawer = spacesAll.find(x => x.org_id === org)
  const drive = driveVisible(drawer?.storage)
  const tips = drive ? TIPS : TIPS.filter(x => x !== DRIVE_TIP)

  const [video, setVideo] = useState<PickedVideo | null>(null)
  const [asset, setAsset] = useState<Asset | null>(null)
  // Nature de la publication ; image, éléments d'un carrousel, son (podcast), fichier d'une story ou d'un document.
  const [kind, setKind] = useState<PostKind>('video')
  const [image, setImage] = useState<PickedVideo | null>(null)
  const [sound, setSound] = useState<PickedVideo | null>(null)
  const [items, setItems] = useState<PickedVideo[]>([])
  const [attachment, setAttachment] = useState<PickedVideo | null>(null)
  const [threads, setThreads] = useState<ThreadsKindState>(() => emptyThreadsKind(threadsKindLimits(config)))
  const [title, setTitle] = useState('')
  const [caption, setCaption] = useState('')
  const [known, setKnown] = useState<Record<string, Account>>({})
  const [picked, setPicked] = useState<string[]>([])
  const [opts, setOpts] = useState<Record<string, Opts>>({})
  const [creators, setCreators] = useState<Record<string, CreatorState>>({})
  const [when, setWhen] = useState<'now' | 'at'>('at')
  const [at, setAt] = useState(() => earliestSlot())
  const [sameTime, setSameTime] = useState(true)
  const [times, setTimes] = useState<Record<string, Date>>({})
  const [cover, setCover] = useState<Cover | null>(null)          // couverture Instagram, miniature YouTube d'une vidéo longue
  const [progress, setProgress] = useState<number | null>(null)
  const [err, setErr] = useState('')
  const [picking, setPicking] = useState(false)
  const [library, setLibrary] = useState(false)
  const [step, setStep] = useState<1 | 2 | 3>(1)
  const busy = progress != null
  const tipNow = useTicker(6000, busy)
  const [errCode, setErrCode] = useState<string | null>(null)
  const published = useRef(false)
  // Quitter sans publier : une seule question facultative (une fois par semaine au plus).
  const [ask, setAsk] = useState<null | (() => void)>(null)
  const [otherText, setOtherText] = useState('')
  const [leaving, setLeaving] = useState(false)
  const back = { step, sending: busy, hasContent: composeHasContent({ video, asset, image, sound, items, attachment, title, caption }) || (isThreadsTextKind(kind) && threadsKindHasContent(threads)), asking: !!ask }
  // `published` et l'action bloquée sont lus dans le rappel : la navigation qui suit la publication part avant le rendu
  // suivant, et la condition du hook ne connaît pas l'action (une redirection imposée n'est pas un retour).
  usePreventRemove(!leaving && backChoice({ ...back, done: false, forced: false }) !== 'leave', ({ data, repeat }) => {
    const leave = () => { setLeaving(true); repeat() }
    const forced = data.action.type === 'REPLACE' || data.action.type === 'RESET'
    const choice = backChoice({ ...back, done: published.current, forced })
    if (choice === 'previous') { setStep(x => (x - 1) as 1 | 2); return }
    if (choice === 'leave') { leave(); return }
    AsyncStorage.getItem(FEEDBACK_ASKED_KEY).then(v => {
      if (!feedbackDue(v, Date.now())) { leave(); return }
      AsyncStorage.setItem(FEEDBACK_ASKED_KEY, String(Date.now())).catch(() => {})
      setAsk(() => leave)
    }).catch(leave)
  })
  const answer = (reason: AbandonReason | null) => {
    if (reason) sendFeedback(reason, reason === 'other' ? otherText.trim() : undefined).catch(() => {})
    const go = ask; setAsk(null); go?.()
  }
  // Envoi interrompu : on reprend le même post (même contenu) là où il s'est arrêté ; carrousel : à l'élément suivant.
  const resume = useRef<SendResume>({ file: null, items: null })

  const all = accounts.data || []
  const accountsChanged = useChangedOrMount(accounts.data)
  if (accountsChanged && accounts.data) { const data = accounts.data; setKnown(k => ({ ...k, ...Object.fromEntries(data.map(a => [accKey(a), a])) })) }
  const chosen = picked.map(k => known[k]).filter(Boolean) as Account[]
  const [rights, setRights] = useState<Rights | ''>('')   // droits d'auteur (vide = non précisés)
  const [rightsNote, setRightsNote] = useState('')
  // Communs à tous les comptes (étape 1), recopiés dans les réglages de chaque réseau qui les connaît.
  const [kids, setKids] = useState<'' | 'yes' | 'no'>('')   // YouTube : conçue pour les enfants (à dire explicitement)
  const [ai, setAi] = useState(false)                        // YouTube « synthétique », TikTok « généré par IA »
  const commonChanged = useChanged(kids, ai)
  if (commonChanged) setOpts(o => Object.fromEntries(Object.entries(o).map(([k, v]) => [k, withCommon(platformOfKey(k) ?? '', v, { kids, ai })])))
  const [review, setReview] = useState(false)
  const [captionOpen, setCaptionOpen] = useState(false)
  const scroll = useRef<ScrollViewInstance>(null)
  const textY = useRef(0)

  // Saisie gardée sur le téléphone (appel, notification, app fermée) : reprise à la réouverture.
  const draftKey = draftKeyOf(me?.id)
  const fresh = !params.asset && !params.proposal && !params.shared
  const restored = useRef(false)
  const [resumed, setResumed] = useState(false)
  const add = (list: Account[]) => {
    const fresh = list.filter(a => a.can_publish && a.role !== 'viewer')
    if (!fresh.length) return
    setKnown(k => ({ ...k, ...Object.fromEntries(fresh.map(a => [accKey(a), a])) }))
    setPicked(p => [...p, ...fresh.map(accKey).filter(k => !p.includes(k))])
    setOpts(o => {
      const n = { ...o }
      for (const a of fresh) {
        if (n[accKey(a)]) continue
        n[accKey(a)] = withCommon(a.platform, defaults(a), { kids, ai })
      }
      return n
    })
    for (const a of fresh) {
      if (!APP_PLATFORMS[a.platform]?.composer.needsCreatorInfo) continue
      const k = accKey(a)
      setCreators(x => ({ ...x, [k]: 'loading' }))
      creatorInfo(a.id).then(ci => setCreators(x => ({ ...x, [k]: ci })))
        .catch(e => setCreators(x => ({ ...x, [k]: { error: (e as Error).message } })))
    }
  }
  useEffect(() => {
    if (!fresh || restored.current || !accounts.data) return
    restored.current = true
    AsyncStorage.getItem(draftKey).then(raw => {
      if (!raw) return
      const d = JSON.parse(raw) as ComposeDraft
      if (!draftUsable(d, Date.now())) return
      setTitle(d.title); setCaption(d.caption); setWhen(d.when); setSameTime(d.sameTime); setRights(d.rights); setRightsNote(d.rightsNote)
      setKids(d.kids || ''); setAi(!!d.ai)
      if (new Date(d.at).getTime() > Date.now()) setAt(new Date(d.at))
      if (d.video) setVideo(d.video)
      if (d.kind) setKind(d.kind)
      if (d.image) setImage(d.image)
      if (d.sound) setSound(d.sound)
      if (d.items?.length) setItems(d.items)
      if (d.attachment) setAttachment(d.attachment)
      setThreads(readThreadsKindDraft(d.threads, threadsKindLimits(config)))
      const resumeStep = draftStep(d)
      if (resumeStep) setStep(resumeStep)
      add((accounts.data || []).filter(a => d.picked.includes(accKey(a))))
      setResumed(true)
    }).catch(() => {})
  }, [accounts.data]) // eslint-disable-line react-hooks/exhaustive-deps -- add, draftKey et fresh lus à la première lecture des comptes : restored borne la reprise du brouillon à une fois
  useEffect(() => {
    if (!fresh || !restored.current || asset) return
    const t = setTimeout(() => {
      const d: ComposeDraft = { title, caption, picked, when, at: at.toISOString(), sameTime, video, rights, rightsNote, savedAt: Date.now(), step, kids, ai, kind, image, items, sound, attachment, threads }
      AsyncStorage.setItem(draftKey, JSON.stringify(d)).catch(() => {})
    }, 600)
    return () => clearTimeout(t)
  }, [title, caption, picked, when, at, sameTime, video, rights, rightsNote, step, kids, ai, kind, image, items, sound, attachment, threads]) // eslint-disable-line react-hooks/exhaustive-deps -- seule une modification de la saisie relance l'écriture du brouillon ; asset, draftKey et fresh sont lus à ce moment
  const clearDraft = () => AsyncStorage.removeItem(draftKey).catch(() => {})
  const restart = () => {
    clearDraft(); setResumed(false); setTitle(''); setCaption(''); setVideo(null); setPicked([]); setRights(''); setRightsNote(''); setWhen('at'); setAt(earliestSlot()); setStep(1); setKids(''); setAi(false)
    setKind('video'); setImage(null); setItems([]); setSound(null); setAttachment(null); setThreads(emptyThreadsKind(threadsKindLimits(config)))
  }

  const remove = (k: string) => setPicked(p => p.filter(x => x !== k))
  const groupList = (gid: number) => { const g = groups.find(x => x.id === gid); return g ? groupAccounts(g, all) : [] }

  const takeAsset = (a: Asset) => {
    setAsset(a); setLibrary(false); setErr(''); setVideo(null); setKind('video')
    setTitle(a.title.slice(0, 200)); setCaption(a.caption || '')
    if (a.group_id) add(groupList(a.group_id))
  }

  // Vidéo de la bibliothèque passée en paramètre (Bibliothèque → « Programmer »).
  const assetDone = useRef(false)
  useEffect(() => {
    const id = Number(params.asset)
    if (!id || assetDone.current || !accounts.data) return
    assetDone.current = true
    getAsset(org, id).then(takeAsset).catch(e => setErr((e as Error).message))
  }, [params.asset, accounts.data]) // eslint-disable-line react-hooks/exhaustive-deps -- org et takeAsset lus à ce moment : assetDone borne la reprise de la vidéo à une fois
  // Brouillon automatique (« À valider ») : vidéo, comptes, heure, titre et légende pré-remplis.
  const draftDone = useRef(false)
  useEffect(() => {
    const id = Number(params.proposal)
    if (!id || draftDone.current || !accounts.data) return
    draftDone.current = true
    // ?org= (brouillon) : « perso » ou le tiroir de la personne (-N, négatif accepté) ; sinon celui affiché.
    const asked = parseDrawer(params.org)
    const where = asked !== undefined ? asked : org
    getProposal(where, id).catch(() => getProposal(null, id)).then(d => {
      if (d.asset) { setAsset(d.asset); setVideo(null); setKind('video') }
      setTitle((d.title || d.asset?.title || '').slice(0, 200))
      setCaption(d.caption ?? d.asset?.caption ?? '')
      add(all.filter(x => d.accounts.some(k => k.key === accKey(x))))
      if (d.scheduled_at) { setWhen('at'); setAt(new Date(d.scheduled_at)) }
      // Réglages préparés par l'assistant (qui peut voir la vidéo, enfants, IA…) : posés une fois les comptes ajoutés.
      const o = d.options || {}
      const yt = Object.entries(o).find(([k]) => { const p = platformOfKey(k); return !!p && !!APP_PLATFORMS[p].composer.asksKids })?.[1]
      if (typeof yt?.made_for_kids === 'boolean') setKids(yt.made_for_kids ? 'yes' : 'no')
      const anyAi = Object.values(o).find(v => typeof v.is_aigc === 'boolean' || typeof v.synthetic_media === 'boolean')
      if (anyAi) setAi(Boolean(anyAi.is_aigc ?? anyAi.synthetic_media))
      if (Object.keys(o).length) setTimeout(() => setOpts(cur => Object.fromEntries(Object.entries(cur).map(([k, v]) =>
        [k, o[k] ? fromApiOptions(k, o[k], v) : v]))), 0)
    }).catch(e => setErr((e as Error).message))
  }, [params.proposal, accounts.data]) // eslint-disable-line react-hooks/exhaustive-deps -- add, all, org et params.org lus à ce moment : draftDone borne la reprise du brouillon à une fois
  // Compte ou groupe affiché dans l'app : proposé d'office (une fois), sauf pour un brouillon.
  const preset = useRef(false)
  useEffect(() => {
    if (preset.current || !accounts.data || params.proposal || (!currentGroup && !currentAccount)) return
    preset.current = true
    add(currentAccount ? accounts.data.filter(a => accKey(a) === currentAccount) : currentGroup ? groupList(currentGroup.id) : [])
  }, [accounts.data, currentGroup, currentAccount]) // eslint-disable-line react-hooks/exhaustive-deps -- add, groupList et params.proposal lus à ce moment : preset borne le préremplissage à une fois

  const set = <T extends Opts>(k: string, patch: Partial<T>) => setOpts(o => ({ ...o, [k]: { ...(o[k] as T), ...patch } }))

  // Vidéo reçue par « Partager → Chapote CM ».
  const sharedChanged = useChangedOrMount(sharedVideo.file)
  if (sharedChanged && sharedVideo.file) {
    const f = sharedVideo.file
    const name = fileNameOf(f.path, f.fileName || null, f.mimeType || null)
    let size = f.size || 0
    if (!size) { try { size = new File(f.path).size || 0 } catch { /* taille inconnue */ } }
    setVideo({ uri: f.path, name, size, duration: f.duration != null ? f.duration / 1000 : null, mime: f.mimeType || null })
    setAsset(null); setErr(''); setKind('video')
    setTitle(t => t.trim() ? t : titleFromFile(name))
  }
  useEffect(() => {
    if (sharedVideo.file) sharedVideo.reset()
  }, [sharedVideo.file]) // eslint-disable-line react-hooks/exhaustive-deps -- sharedVideo, objet neuf à chaque rendu du fournisseur, suivi par son fichier ; reset est lu à ce moment

  const titleFrom = (name: string) => { if (!title.trim()) setTitle(titleFromFile(name)) }
  const pickVideo = () => pickVideoFile().then(v => { if (!v) return; setVideo(v); setAsset(null); setErr(''); titleFrom(v.name) })
  const pickCover = () => pickCoverFile().then(v => { if (v) setCover(v) })

  // Image (Threads, Facebook) et éléments d'un carrousel (Threads : images et vidéos, de 2 à 20).
  const [minItems, maxItems] = carouselRange(config)
  const pickImage = () => pickImageFile().then(v => { if (!v) return; setImage(v); setErr(''); titleFrom(v.name) })
  const chooseSoundFile = () => pickSoundFile().then(v => { if (!v) return; setSound(v); setErr(''); titleFrom(v.name) })
  const pickAttachment = () => (kind === 'story' ? pickStoryFile() : pickDocumentFile()).then(v => { if (!v) return; setAttachment(v); setErr(''); titleFrom(v.name) })
  const pickItems = () => pickItemFiles(maxItems - items.length).then(list => {
    if (!list.length) return
    setItems(cur => [...cur, ...list].slice(0, maxItems)); setErr('')
    titleFrom(list[0].name)
  })

  // Autre vidéo : les miniatures choisies (instants de l'ancienne vidéo) sont oubliées.
  const mediaChanged = useChanged(video?.uri, asset?.id)
  if (mediaChanged) setOpts(o => Object.fromEntries(Object.entries(o).map(([k, v]) => [k, 'coverMs' in v ? { ...v, coverMs: null } : v])))
  const isVideo = kind === 'video'
  const state: ComposeState = {
    kind, items: items.length, caption, ...mediaFacts(kind, { video, asset, image, sound, items, attachment }),
    title, chosen, opts, creators, when, at, sameTime, times, coverImage: isVideo && !!cover, threads,
  }
  const kinds = offeredKinds(config, all)
  // Nature plus proposée (brouillon repris, comptes Threads ou Facebook partis) : retour à la vidéo.
  if (accounts.data && !kinds.includes(kind) && kind !== 'video') setKind('video')
  const now = useNow()
  const sp = stepProblems(state, config, now.getTime(), fmtSize, fmtDuration, num)
  const problems = [...sp.content, ...sp.targets, ...sp.options]
  const count = captionCount(caption)
  const n = chosen.length
  // Un réseau demande si la vidéo est conçue pour les enfants (YouTube).
  const asksKids = chosen.some(a => APP_PLATFORMS[a.platform]?.composer.asksKids)
  // Réglages compte par compte si un réseau en demande (TikTok direct : visibilité à choisir), ou pour la miniature d'une vidéo YouTube longue.
  const longYouTube = isVideo && chosen.some(a => a.platform === 'youtube') && isLongVideo(state.duration, config)
  const needSettings = needsOptions(chosen, opts) || longYouTube
  const total = needSettings || step === 3 ? 3 : 2
  const timeOf = (k: string) => (when === 'now' ? new Date() : sameTime ? at : times[k] || at)
  const kidsMissing = isVideo && asksKids && !kids ? ['Indiquez si la vidéo est conçue pour les enfants (YouTube le demande).'] : []

  // Ce qui est déjà prévu sur les comptes choisis, le jour de cette publication.
  const dayKeys = [...new Set(chosen.map(a => timeOf(accKey(a)).toDateString()))].sort().join('|')
  const near = useLoad(() => {
    if (step !== 2 || !n) return Promise.resolve(null)
    const ds = chosen.map(a => timeOf(accKey(a)).getTime())
    const a = new Date(Math.min(...ds)); a.setHours(0, 0, 0, 0)
    const b = new Date(Math.max(...ds)); b.setHours(23, 59, 59, 999)
    return getCalendar({ org: null, group: null, sel: ['all'] }, a, b).catch(() => null)
  }, [step, dayKeys, picked.join()], 'compose-near')
  const chosenKeys = chosen.map(accKey).join()
  const atTime = at.getTime()
  const nearby = useMemo(() => nearbyPosts((near.data?.items || []).map(i => ({ ...i, status: (i as { status?: string }).status })), chosen, timeOf),
    [near.data, chosenKeys, when, atTime, sameTime, times]) // eslint-disable-line react-hooks/exhaustive-deps -- chosen, tableau neuf à chaque rendu, comparé par ses clés, et at par getTime() ; timeOf, recréée à chaque rendu, ne lit que when, sameTime, at et times, au tableau
  const close = tooClose(nearby).map(k => known[k]?.name || k)

  const publish = async (asDraft = false) => {
    if (problems.length || busy) return
    if (isVideo && isRisky(rights || null) && n && !(await confirmProtected(chosen))) return
    setReview(false); setErr(''); setErrCode(null); setProgress(0)
    const s = { ...state, caption, rights: isVideo ? rights || undefined : undefined, rightsNote }
    try {
      await sendPost({ s, kind, chosen, org, video, image, sound, items, attachment, asset, cover, asDraft }, resume.current, setProgress)
      Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success).catch(() => {})
      clearDraft()
      published.current = true
      trackSent(chosen, kind, asDraft, when === 'now')
      if (asDraft) {
        router.dismissTo('/drafts')
        return
      }
      if (params.first) {
        // Première vidéo de l'inscription : écran de réussite (et demande de notifications).
        const names = [...new Set(chosen.map(a => PLATFORM_LABEL[a.platform]))].join(', ')
        const w = when === 'now' ? t('dans quelques minutes') : at.toLocaleString(locale(), { weekday: 'long', day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' })
        router.replace({ pathname: '/setup/done', params: { when: w, accounts: names } })
        return
      }
      router.dismissTo({ pathname: '/', params: { day: landingDay(s), flash: sentFlash(!!asset && isVideo, when === 'now'), t: landingStamp() } })
    } catch (e) {
      // Place refusée : l'envoi s'arrête là, le brouillon reste tel quel.
      const deposit = depositError(e)
      if (deposit === '') { setProgress(null); return }
      Haptics.notificationAsync(Haptics.NotificationFeedbackType.Error).catch(() => {})
      setErrCode((e as { data?: { code?: string } }).data?.code || null)
      const off = platformOffMessage(e)
      // Stockage plein : phrase de l'app, tailles dans la langue de l'app ; renvoyer tel quel ne servirait à rien.
      if (deposit) setErr(deposit)
      else if (off) setErr(t(off[0], off[1]))
      else setErr(`${(e as Error).message}${resume.current.file || resume.current.items ? ` ${t('Touchez de nouveau le bouton : l’envoi reprendra où il s’est arrêté.')}` : ''}`)
      setProgress(null)
    }
  }

  const go = (to: 1 | 2 | 3) => { Haptics.selectionAsync().catch(() => {}); setStep(to) }
  const pct = Math.round((progress || 0) * 100)
  const finalLabel = when === 'now' ? t('Valider et publier') : t('Valider et planifier')
  const accProblems = (a: Account) => accountProblems(a, state, config, fmtDuration, fmtSize)
  const openReview = () => { Haptics.selectionAsync().catch(() => {}); setReview(true) }
  const blocking = step === 1 ? sp.content : step === 2 ? [...sp.targets, ...kidsMissing] : sp.options
  const footer = (
    <ComposeFooter step={step} busy={busy} when={when} canEdit={canEdit} needSettings={needSettings} hasAccounts={n > 0} contentBlocked={sp.content.length > 0}
      targetsBlocked={sp.targets.length > 0 || kidsMissing.length > 0} blocking={blocking} onGo={go} onReview={openReview}>
      {busy ? (
        <>
          <Txt small muted numberOfLines={2} accessibilityRole="text">
            {sendingLabel({ kind, progress: progress || 0, video, asset, image, sound, attachment })}
          </Txt>
          <View accessibilityRole="progressbar" accessibilityValue={{ min: 0, max: 100, now: pct }}
            style={{ height: 6, borderRadius: 3, backgroundColor: c.surface2, overflow: 'hidden' }}>
            <View style={{ width: `${pct}%`, height: 6, backgroundColor: c.primary }} />
          </View>
          <Txt size={12} faint>{t('Astuce · {tip}', { tip: t(tips[Math.floor(tipNow / 6000) % tips.length]) })}</Txt>
          <Txt size={12} faint>{t('Gardez l’app ouverte pendant l’envoi.')}</Txt>
        </>
      ) : null}
    </ComposeFooter>
  )

  const textOnly = kind === 'text' || isThreadsTextKind(kind)
  const labels = [kind === 'image' ? t('Votre image') : kind === 'audio' ? t('Votre son') : textOnly ? t('Votre texte') : kind === 'carousel' ? t('Votre carrousel')
    : kind === 'story' ? t('Votre story') : kind === 'document' ? t('Votre document') : t('Votre vidéo'), t('Comptes et date'), t('Réglages')]
  const media: Media = { duration: state.duration,
    source: video ? video.uri : asset && headers ? { uri: apiUrl(asset.stream || `/api/cm/assets/${asset.id}/stream`, org), headers } : null }
  const common: Common = { title, caption }
  const hasVideo = state.hasVideo
  // Vidéo choisie : la carte du titre et de la légende apparaît, l'écran descend jusqu'à elle.
  const wasVideo = useRef(hasVideo)
  useEffect(() => {
    if (hasVideo && !wasVideo.current) setTimeout(() => scroll.current?.scrollTo({ y: Math.max(0, textY.current - 12), animated: true }), 250)
    wasVideo.current = hasVideo
  }, [hasVideo])
  const panel = (a: Account) => {
    const k = accKey(a), o = opts[k]
    if (!o) return null
    // Panneau d'options du réseau (registre : lib/platforms-ui.tsx, panel).
    return composerUi(a.platform).panel({ account: a, o, ci: creators[k], busy, set: p => set(k, p), media, common, kind, config,
      cover: { uri: cover?.uri || null, pick: pickCover, remove: () => setCover(null), fromDrive: !!asset?.has_cover } })
  }
  const recap = (a: Account) => {
    const o = opts[accKey(a)]
    return o ? recapOf(a, o, common, { privacyLabel: v => (TIKTOK_PRIVACY[v] ? t(TIKTOK_PRIVACY[v]) : v), coverImage: isVideo && !!cover, fmtMs: ms => fmtMs(ms / 1000), kind, threads, config, fmtNumber: num, duration: state.duration }) : []
  }

  return (
    <>
      <Stack.Screen options={{ title: labels[step - 1], gestureEnabled: !busy }} />
      <Screen key={step} footer={footer} scrollRef={scroll}>
        <StepProgress step={step} total={total} label={labels[step - 1]} />
        {step === 1 ? <StorageBanner space={drawer} /> : null}
        {resumed && step === 1 ? (
          <Msg kind="info">{t('Saisie reprise là où vous l’aviez laissée.')}{' '}
            <Text onPress={restart} style={{ color: c.primary, fontWeight: '600' }} accessibilityRole="button">{t('Repartir de zéro')}</Text>
          </Msg>
        ) : null}
        {!canEdit ? <Msg kind="err">{t('Votre niveau sur ces comptes (Lecture seule) ne permet pas de publier. Demandez à leur propriétaire.')}</Msg> : null}
        {accounts.error ? <Msg kind="err">{accounts.error}</Msg> : null}

        {step === 1 ? (
          <>
            <ComposeMediaCard kinds={kinds} onKind={setKind} kind={kind} accounts={all} video={video} asset={asset} image={image} sound={sound} items={items} attachment={attachment} minItems={minItems} maxItems={maxItems}
              hasMedia={hasVideo} busy={busy} libraryEnabled={!!robot.data?.enabled && drive} config={config} org={org} headers={headers}
              onPickVideo={pickVideo} onPickImage={pickImage} onPickSound={chooseSoundFile} onPickItems={pickItems} onPickAttachment={pickAttachment} onLibrary={() => setLibrary(true)}
              onRemoveItem={i => setItems(list => list.filter((_, j) => j !== i))} />
            {hasVideo ? (
              <ComposeTextCard kind={kind} title={title} onTitle={setTitle} caption={caption} onCaption={setCaption} count={count} captionOpen={captionOpen}
                onToggleCaption={() => setCaptionOpen(o => !o)} threads={threads} onThreads={setThreads} config={config} busy={busy}
                onLayoutY={y => { textY.current = y }} />
            ) : null}
            {hasVideo && isVideo ? (
              <ComposeAudienceCard kids={kids} onKids={setKids} rights={rights} onRights={setRights} rightsNote={rightsNote} onRightsNote={setRightsNote}
                ai={ai} onAi={setAi} busy={busy} />
            ) : null}
          </>
        ) : null}

        {step === 2 ? (
          <ComposeTargetsStep loading={accounts.loading && !accounts.data} noAccount={!!accounts.data && all.length === 0} chosen={chosen} opts={opts} kind={kind}
            title={title} busy={busy} when={when} onWhen={setWhen} at={at} onAt={setAt} sameTime={sameTime} onSameTime={setSameTime}
            times={times} onTime={(k, d) => setTimes(x => ({ ...x, [k]: d }))} timeOf={timeOf} showNearby={!!n && !!near.data} nearby={nearby} close={close}
            onPick={() => setPicking(true)} onRemove={remove} onConnect={() => router.push('/accounts')} />
        ) : null}

        {step === 3 ? (
          <AccountPager accounts={chosen} render={panel} problems={a => accProblems(a).length} disabled={busy}
            onRemove={a => { remove(accKey(a)); if (n <= 1) go(2) }} />
        ) : null}

        {/* Mentions des réseaux choisis (TikTok : ses règles), dans l'ordre du registre. */}
        {step > 1 ? PLATFORM_IDS.map(p => {
          const Notice = PLATFORM_UI[p].LegalNotice, mine = chosen.filter(a => a.platform === p)
          return Notice && mine.length ? <Notice key={p} accounts={mine} opts={opts} /> : null
        }) : null}
        {err ? <Msg kind="err">{err}</Msg> : null}
        {errCode === 'storage_full' ? <Button icon="folder" title={t('Voir le stockage')} onPress={() => router.push('/storage')} /> : null}
        <AbandonSheet visible={!!ask} otherText={otherText} onOtherText={setOtherText} onAnswer={answer} />
      </Screen>

      <ReviewSheet visible={review} onClose={() => setReview(false)} accounts={chosen} busy={busy} finalLabel={finalLabel}
        when={a => (when === 'now' ? null : timeOf(accKey(a)))} recap={recap} problems={accProblems} renderEdit={panel}
        onRemove={a => remove(accKey(a))} onDone={() => publish()} onDraft={() => publish(true)} />
      <AccountSheet visible={picking} onClose={() => setPicking(false)} picked={picked} detail={a => accountDetail(a, { duration: state.duration, config })}
        why={a => accountKindProblem(config, kind, a)}
        onChange={(keys, added) => {
          if (busy) return
          setPicked(p => p.filter(k => keys.includes(k)))
          add(added)
        }} />
      <LibrarySheet visible={library} onClose={() => setLibrary(false)} onPick={takeAsset} />
    </>
  )
}
