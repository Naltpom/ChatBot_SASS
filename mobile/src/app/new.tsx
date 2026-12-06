// Nouvelle publication, deux grandes étapes : 1. la vidéo, puis (carte qui apparaît) titre et légende, puis public,
// droits et IA ; 2. les comptes et le jour / l'heure. Ensuite « Planifier » directement, ou « Réglages » (un onglet par
// compte, on glisse de l'un à l'autre) quand un réseau en demande (TikTok). Avant l'envoi, une fenêtre fait valider
// chaque compte (modifiable sur place, ou retiré). Mêmes règles que cm/src/pages/Composer.tsx.
// Paramètres : `asset` (vidéo de la bibliothèque) et `proposal` (brouillon automatique « À valider »).
// Nature (dès qu'un compte Threads ou une Page Facebook est connecté) : vidéo, image, texte, carrousel, ou sondage,
// texte long et fil de posts (Threads, saisie unique pour tous ses comptes) ; son MP3 ou M4A dès qu'une émission de
// podcast est visible et que le serveur l'annonce ; les comptes d'un réseau qui ne l'accepte pas sont grisés.
import * as Haptics from 'expo-haptics'
import { Image } from 'expo-image'
import * as ImagePicker from 'expo-image-picker'
import { File } from 'expo-file-system'
import { Stack, useLocalSearchParams, usePreventRemove, useRouter } from 'expo-router'
import { useSharedVideo } from '../lib/share'
import { StorageBanner } from '../features/storage'
import { useVideoPlayer, VideoView } from 'expo-video'
import AsyncStorage from '@react-native-async-storage/async-storage'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Pressable, StyleSheet, Text, View, type ScrollViewInstance } from 'react-native'
import { useSafeAreaInsets } from 'react-native-safe-area-context'
import {
  creatorInfo, createPost as createPostApi, getCalendar, sendFeedback, type AbandonReason, isRisky, RIGHTS_LABEL, RIGHTS_WARNING, type Rights, deletePost, getAccounts, getAsset, getProposal, getRobot, submitPost, PLATFORM_LABEL,
  type Account, type Asset, type PostKind,
} from '../lib/api'
import { fmtDuration, fmtSize, num, TIKTOK_PRIVACY } from '../lib/format'
import { useLoad, useRole, useSession } from '../lib/session'
import { uploadCover, uploadItemParts, uploadParts } from '../lib/upload'
import { Avatar, Button, Chip, Empty, Field, Icon, Loading, Msg, Row, Screen, Seg, Sheet, Txt } from '../ui/kit'
import { Missing, StepProgress } from '../ui/Progress'
import { locale, t } from '../lib/i18n'
import { radius, space, useTheme } from '../ui/theme'
import {
  accKey, fromApiOptions, accountProblems, buildBody, postOrg, captionCount, CAPTION_MAX, defaults, fileNameOf, groupAccounts, landingDay, nearbyPosts, earliestSlot,
  needsOptions, recapOf, stepProblems, tooClose, carouselRange, imageNameOf, KIND_LABEL, kindProblem, offeredKinds, platformOfKey, threadsLength,
  titleFromFile, withCommon, type ComposeState, type CreatorState, type InstaOpts, type Opts,
} from '../features/planning/compose'
import { AccountSheet } from '../features/planning/AccountSheet'
import { backChoice, composeHasContent, FEEDBACK_ASKED_KEY, feedbackDue } from '../features/planning/compose-back-logic'
import { LibrarySheet } from '../features/planning/LibrarySheet'
import { apiUrl, pickSound, useAuthHeaders } from '../features/planning/media'
import type { Common, Media } from '../features/planning/Panels'
import { APP_PLATFORMS, PLATFORM_IDS, can } from '../lib/platforms'
import { accountDetail, composerUi, PLATFORM_UI } from '../lib/platforms-ui'
import { Check, Choice, Section, useNow } from '../features/planning/ui'
import { ThreadsKindFields } from '../features/planning/ThreadsKindFields'
import {
  emptyThreadsKind, isThreadsTextKind, readThreadsKindDraft, THREADS_CAPTION, threadsKindHasContent, threadsKindLimits, type ThreadsKindState,
} from '../features/planning/threads-kind'
import { DateParts } from '../features/planning/DateParts'
import { AccountPager } from '../features/planning/AccountPager'
import { ReviewSheet } from '../features/planning/ReviewSheet'
import { fmtTime as fmtMs } from '../features/planning/FramePicker'
import { showDialog } from '../ui/dialog'
import { parseDrawer } from '../core/spaces.ts'
import { track } from '../lib/analytics'
import { useChanged, useChangedOrMount } from '../lib/hooks'

const SEG_MAX_KINDS = 5

const TIPS = [
  'vous pouvez fermer l’app : l’envoi reprend où il s’est arrêté.',
  'déposez vos vidéos dans votre dossier Drive : elles arrivent dans la Bibliothèque, prêtes à planifier.',
  'une légende écrite une fois part sur chaque compte ; vous pouvez l’adapter par réseau.',
  'les heures de 18 h à 21 h marchent souvent bien pour les vidéos courtes.',
]

interface PickedVideo { uri: string; name: string; size: number; duration: number | null; mime: string | null }
interface Cover { uri: string; mime: string }

function LocalPreview({ uri }: { uri: string }) {
  const player = useVideoPlayer(uri, p => { p.muted = true })
  return <VideoView player={player} nativeControls contentFit="contain" accessibilityLabel={t('Aperçu de la vidéo')}
    style={{ width: '100%', height: 320, borderRadius: radius.md, backgroundColor: '#000' }} />
}

/** Ce qui est choisi pour un compte, en quelques mots (registre : lib/platforms-ui.tsx, summary). */
const summaryOf = (a: Account, o: Opts | undefined, kind: PostKind): string => (o ? composerUi(a.platform).summary(o, kind) : PLATFORM_LABEL[a.platform])

export default function NewPost() {
  const { c } = useTheme()
  const router = useRouter()
  const insets = useSafeAreaInsets()
  const params = useLocalSearchParams<{ asset?: string; proposal?: string; shared?: string; org?: string; first?: string }>()
  const sharedVideo = useSharedVideo()
  const { org, config, groups, group: currentGroup, account: currentAccount, refresh: refreshSession, spaces: spacesAll } = useSession()
  // Rôle relu à l'ouverture (un administrateur a pu le changer depuis).
  useEffect(() => { refreshSession() }, []) // eslint-disable-line react-hooks/exhaustive-deps -- une seule fois à l'ouverture ; refreshSession est lue à ce moment
  const { canEdit } = useRole()
  const accounts = useLoad(() => getAccounts({ org: null, group: null, sel: ['all'] }), [], 'compose-all')
  const robot = useLoad(() => getRobot().catch(() => null), [], 'robot')
  const headers = useAuthHeaders()

  const [video, setVideo] = useState<PickedVideo | null>(null)
  const [asset, setAsset] = useState<Asset | null>(null)
  // Nature de la publication ; image (Threads, Facebook), éléments d'un carrousel (Threads) et son (podcast).
  const [kind, setKind] = useState<PostKind>('video')
  const [image, setImage] = useState<PickedVideo | null>(null)
  const [sound, setSound] = useState<PickedVideo | null>(null)
  const [items, setItems] = useState<PickedVideo[]>([])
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
  const [cover, setCover] = useState<Cover | null>(null)          // image Instagram à part (facultative)
  const [progress, setProgress] = useState<number | null>(null)
  const [err, setErr] = useState('')
  const [picking, setPicking] = useState(false)
  const [library, setLibrary] = useState(false)
  const [step, setStep] = useState<1 | 2 | 3>(1)
  const busy = progress != null
  const [errCode, setErrCode] = useState<string | null>(null)
  const published = useRef(false)
  // Quitter sans publier : une seule question facultative (une fois par semaine au plus).
  const [ask, setAsk] = useState<null | (() => void)>(null)
  const [otherText, setOtherText] = useState('')
  const [leaving, setLeaving] = useState(false)
  const back = { step, sending: busy, hasContent: composeHasContent({ video, asset, image, sound, items, title, caption }) || (isThreadsTextKind(kind) && threadsKindHasContent(threads)), asking: !!ask }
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
  // Envoi interrompu : on reprend le même post (même contenu) là où il s'est arrêté.
  const sent = useRef<{ sig: string; postId: number; partSize: number; done: number } | null>(null)
  // Carrousel interrompu : même post, reprise à l'élément suivant.
  const sentItems = useRef<{ sig: string; postId: number; partSize: number; next: number } | null>(null)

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
  const { me } = useSession()
  const draftKey = `cm.draft.new.${me?.id ?? 0}`
  const fresh = !params.asset && !params.proposal && !params.shared
  const restored = useRef(false)
  const [resumed, setResumed] = useState(false)
  type Draft = { title: string; caption: string; picked: string[]; when: 'now' | 'at'; at: string; sameTime: boolean; video: PickedVideo | null; rights: Rights | ''; rightsNote: string; savedAt: number; step?: 1 | 2 | 3; kids?: '' | 'yes' | 'no'; ai?: boolean
    kind?: PostKind; image?: PickedVideo | null; items?: PickedVideo[]; sound?: PickedVideo | null; threads?: ThreadsKindState }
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
      const d = JSON.parse(raw) as Draft
      if (Date.now() - d.savedAt > 7 * 864e5 || (!d.title && !d.caption && !d.video && !d.image && !d.sound && !d.items?.length && !(d.kind && isThreadsTextKind(d.kind) && threadsKindHasContent(d.threads)))) return
      setTitle(d.title); setCaption(d.caption); setWhen(d.when); setSameTime(d.sameTime); setRights(d.rights); setRightsNote(d.rightsNote)
      setKids(d.kids || ''); setAi(!!d.ai)
      if (new Date(d.at).getTime() > Date.now()) setAt(new Date(d.at))
      if (d.video) setVideo(d.video)
      if (d.kind) setKind(d.kind)
      if (d.image) setImage(d.image)
      if (d.sound) setSound(d.sound)
      if (d.items?.length) setItems(d.items)
      setThreads(readThreadsKindDraft(d.threads, threadsKindLimits(config)))
      if (d.step && (d.video || d.image || d.sound || d.items?.length || d.kind === 'text' || (d.kind && isThreadsTextKind(d.kind)))) setStep(d.step === 3 ? 2 : d.step)
      add((accounts.data || []).filter(a => d.picked.includes(accKey(a))))
      setResumed(true)
    }).catch(() => {})
  }, [accounts.data]) // eslint-disable-line react-hooks/exhaustive-deps -- add, draftKey et fresh lus à la première lecture des comptes : restored borne la reprise du brouillon à une fois
  useEffect(() => {
    if (!fresh || !restored.current || asset) return
    const t = setTimeout(() => {
      const d: Draft = { title, caption, picked, when, at: at.toISOString(), sameTime, video, rights, rightsNote, savedAt: Date.now(), step, kids, ai, kind, image, items, sound, threads }
      AsyncStorage.setItem(draftKey, JSON.stringify(d)).catch(() => {})
    }, 600)
    return () => clearTimeout(t)
  }, [title, caption, picked, when, at, sameTime, video, rights, rightsNote, step, kids, ai, kind, image, items, sound, threads]) // eslint-disable-line react-hooks/exhaustive-deps -- seule une modification de la saisie relance l'écriture du brouillon ; asset, draftKey et fresh sont lus à ce moment
  const clearDraft = () => AsyncStorage.removeItem(draftKey).catch(() => {})
  const restart = () => {
    clearDraft(); setResumed(false); setTitle(''); setCaption(''); setVideo(null); setPicked([]); setRights(''); setRightsNote(''); setWhen('at'); setAt(earliestSlot()); setStep(1); setKids(''); setAi(false)
    setKind('video'); setImage(null); setItems([]); setSound(null); setThreads(emptyThreadsKind(threadsKindLimits(config)))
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

  const pickVideo = async () => {
    try {
      await ImagePicker.requestMediaLibraryPermissionsAsync().catch(() => null)
      const r = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ['videos'], allowsEditing: false, quality: 1 })
      if (r.canceled || !r.assets?.length) return
      const a = r.assets[0]
      let size = a.fileSize || 0
      if (!size) { try { size = new File(a.uri).size || 0 } catch { /* taille inconnue */ } }
      const name = fileNameOf(a.uri, a.fileName, a.mimeType)
      setVideo({ uri: a.uri, name, size, duration: a.duration != null ? a.duration / 1000 : null, mime: a.mimeType || null })
      setAsset(null); setErr('')
      if (!title.trim()) setTitle(titleFromFile(name))
    } catch (e) { showDialog(t('Galerie indisponible'), (e as Error).message) }
  }
  const pickCover = async () => {
    try {
      const r = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ['images'], allowsEditing: false, quality: 0.9 })
      if (r.canceled || !r.assets?.length) return
      const a = r.assets[0]
      if (a.fileSize && a.fileSize > 8 * 1024 * 1024) { showDialog(t('Image trop lourde'), t('JPEG ou PNG, 8 Mo au plus.')); return }
      setCover({ uri: a.uri, mime: a.mimeType === 'image/png' ? 'image/png' : 'image/jpeg' })
    } catch (e) { showDialog(t('Galerie indisponible'), (e as Error).message) }
  }

  // Image (Threads, Facebook) et éléments d'un carrousel (Threads : images et vidéos, de 2 à 20).
  const [minItems, maxItems] = carouselRange(config)
  const pickImage = async () => {
    try {
      await ImagePicker.requestMediaLibraryPermissionsAsync().catch(() => null)
      const r = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ['images'], allowsEditing: false, quality: 1 })
      if (r.canceled || !r.assets?.length) return
      const a = r.assets[0]
      let size = a.fileSize || 0
      if (!size) { try { size = new File(a.uri).size || 0 } catch { /* taille inconnue */ } }
      const name = imageNameOf(a.uri, a.fileName, a.mimeType)
      setImage({ uri: a.uri, name, size, duration: null, mime: a.mimeType || null }); setErr('')
      if (!title.trim()) setTitle(titleFromFile(name))
    } catch (e) { showDialog(t('Galerie indisponible'), (e as Error).message) }
  }
  const chooseSoundFile = async () => {
    try {
      const r = await pickSound()
      if (!r) return
      if (r.error !== undefined) { showDialog(t(r.error)); return }
      setSound({ uri: r.file.uri, name: r.file.name, size: r.file.size, duration: null, mime: r.file.type || null }); setErr('')
      if (!title.trim()) setTitle(titleFromFile(r.file.name))
    } catch { showDialog(t('Lecture du fichier impossible.')) }
  }
  const pickItems = async () => {
    try {
      await ImagePicker.requestMediaLibraryPermissionsAsync().catch(() => null)
      const r = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ['images', 'videos'], allowsMultipleSelection: true,
        selectionLimit: Math.max(1, maxItems - items.length), allowsEditing: false, quality: 1 })
      if (r.canceled || !r.assets?.length) return
      const add = r.assets.map(a => {
        let size = a.fileSize || 0
        if (!size) { try { size = new File(a.uri).size || 0 } catch { /* taille inconnue */ } }
        const isVideo = a.type === 'video' || (a.mimeType || '').startsWith('video/')
        return { uri: a.uri, name: isVideo ? fileNameOf(a.uri, a.fileName, a.mimeType) : imageNameOf(a.uri, a.fileName, a.mimeType), size,
          duration: a.duration != null ? a.duration / 1000 : null, mime: a.mimeType || (isVideo ? 'video/mp4' : 'image/jpeg') }
      })
      setItems(list => [...list, ...add].slice(0, maxItems)); setErr('')
      if (!title.trim() && add[0]) setTitle(titleFromFile(add[0].name))
    } catch (e) { showDialog(t('Galerie indisponible'), (e as Error).message) }
  }

  // Autre vidéo : les miniatures choisies (instants de l'ancienne vidéo) sont oubliées.
  const mediaChanged = useChanged(video?.uri, asset?.id)
  if (mediaChanged) setOpts(o => Object.fromEntries(Object.entries(o).map(([k, v]) => [k, 'coverMs' in v ? { ...v, coverMs: null } : v])))
  const isVideo = kind === 'video'
  const state: ComposeState = {
    kind, items: items.length, caption,
    hasVideo: isVideo ? !!video || !!asset : kind === 'image' ? !!image : kind === 'audio' ? !!sound : kind === 'carousel' ? items.length > 0 : true,
    size: isVideo ? (video ? video.size : null) : kind === 'image' && image ? image.size : kind === 'audio' && sound ? sound.size : null,
    duration: isVideo ? (video ? video.duration : asset ? asset.duration_sec : null) : null,
    title, chosen, opts, creators, when, at, sameTime, times, coverImage: isVideo && !!cover, threads,
  }
  const kinds = offeredKinds(config, all)
  // Nature plus proposée (brouillon repris, comptes Threads ou Facebook partis) : retour à la vidéo.
  if (accounts.data && !kinds.includes(kind) && kind !== 'video') setKind('video')
  const now = useNow()
  const sp = useMemo(() => stepProblems(state, config, now.getTime(), fmtSize, fmtDuration, num),
    [video, asset, kind, image, items, caption, title, chosen.map(accKey).join(), opts, creators, when, at, sameTime, times, config, now, threads]) // eslint-disable-line react-hooks/exhaustive-deps
  const problems = [...sp.content, ...sp.targets, ...sp.options]
  const count = captionCount(caption)
  const n = chosen.length
  // Un réseau demande si la vidéo est conçue pour les enfants (YouTube).
  const asksKids = chosen.some(a => APP_PLATFORMS[a.platform]?.composer.asksKids)
  // Réglages compte par compte seulement si un réseau en demande (TikTok direct : visibilité à choisir à la main).
  const needSettings = needsOptions(chosen, opts)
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

  // Versions d'essai Instagram : une publication chacune, reliée à la principale (variant_of), en Reel d'essai sur
  // le même compte ; vidéo et couverture de la version 1 quand la version n'en a pas.
  const sendVersions = async (mainId: number, s: typeof state & { caption: string; rights?: string; rightsNote?: string }) => {
    let n = 1
    for (const a of chosen) {
      const i = s.opts[accKey(a)] as InstaOpts | undefined
      if (!can(a.platform, 'trials') || !i?.trial) continue
      for (const v of i.versions || []) {
        n += 1
        const one = { ...s, title: `${s.title.trim()} · ${t('essai {n}', { n })}`.slice(0, 200), caption: v.text, chosen: [a],
          opts: { ...s.opts, [accKey(a)]: { ...i, text: v.text, coverMs: v.video ? null : i.coverMs } } }
        const vid = v.video || (asset ? null : video)
        const body = vid ? buildBody(postOrg(chosen, org).org, one, { kind: 'file', name: vid.name, size: vid.size })
          : asset ? buildBody(postOrg(chosen, org).org, one, { kind: 'asset', id: asset.id }) : null
        if (!body) continue
        const made = await createPostApi({ ...body, variant_of: mainId })
        if (vid) await uploadParts(made.post_id, vid.uri, vid.size, made.part_size || vid.size, () => {}, 0)
        const cv = v.cover || cover
        if (cv) await uploadCover(made.post_id, cv.uri, cv.mime)
        if (vid) await submitPost(made.post_id)
      }
    }
  }

  const publish = async (asDraft = false) => {
    if (problems.length || busy) return
    if (isVideo && isRisky(rights || null) && n) {
      const names = [...new Set(chosen.map(a => PLATFORM_LABEL[a.platform]))].join(', ')
      const ok = await new Promise<boolean>(res => showDialog(t('Œuvre protégée'), t('{warning}\n\nPublier quand même sur {names} ?', { warning: t(RIGHTS_WARNING), names }), [
        { text: t('Annuler'), style: 'cancel', onPress: () => res(false) }, { text: t('Publier quand même'), style: 'destructive', onPress: () => res(true) },
      ], { cancelable: true, onDismiss: () => res(false) }))
      if (!ok) return
    }
    setReview(false); setErr(''); setErrCode(null); setProgress(0)
    const s = { ...state, caption, rights: isVideo ? rights || undefined : undefined, rightsNote }
    const file = isVideo ? video : kind === 'image' ? image : kind === 'audio' ? sound : null
    // Brouillon : la publication est envoyée mais rien ne part (cibles DRAFT), elle attend dans Brouillons.
    const createPost = (body: unknown) => createPostApi(asDraft ? { ...(body as object), draft: true } : body)
    try {
      if (kind === 'text' || isThreadsTextKind(kind)) {
        // Texte seul, sondage, texte long, fil : rien à envoyer, la publication est prête tout de suite.
        await createPost(buildBody(postOrg(chosen, org).org, s, { kind: 'none' }))
      } else if (kind === 'carousel') {
        const list = items.map(i => ({ name: i.name, size: i.size }))
        const body = buildBody(postOrg(chosen, org).org, s, { kind: 'items', items: list })
        const sig = JSON.stringify({ ...body, uris: items.map(i => i.uri) })
        let job = sentItems.current
        if (job && job.sig !== sig) { deletePost(job.postId).catch(() => {}); job = null }
        if (!job) {
          const plan = await createPost(body)
          job = { sig, postId: plan.post_id, partSize: plan.part_size || Math.max(1, ...list.map(i => i.size)), next: 0 }
          sentItems.current = job
        }
        const j = job
        const total = list.reduce((n, i) => n + i.size, 0) || 1
        for (let index = j.next; index < items.length; index++) {
          const before = list.slice(0, index).reduce((n, i) => n + i.size, 0)
          await uploadItemParts(j.postId, index, items[index].uri, items[index].size, j.partSize, done => setProgress((before + done) / total))
          j.next = index + 1
        }
        await submitPost(j.postId)
        sentItems.current = null
      } else if (asset && isVideo) {
        const made = await createPost(buildBody(postOrg(chosen, org).org, s, { kind: 'asset', id: asset.id }))
        if (cover) await uploadCover(made.post_id, cover.uri, cover.mime)
        if (!asDraft) await sendVersions(made.post_id, s)
      } else if (file) {
        const body = buildBody(postOrg(chosen, org).org, s, { kind: 'file', name: file.name, size: file.size })
        const sig = JSON.stringify({ ...body, uri: file.uri })
        let job = sent.current
        if (job && job.sig !== sig) { deletePost(job.postId).catch(() => {}); job = null }
        if (!job) {
          const plan = await createPost(body)
          job = { sig, postId: plan.post_id, partSize: plan.part_size || file.size, done: 0 }
          sent.current = job
        }
        const j = job
        await uploadParts(j.postId, file.uri, file.size, j.partSize, (done, total) => {
          setProgress(total ? done / total : 0)
          j.done = Math.ceil(done / j.partSize)
        }, j.done)
        if (cover && isVideo) await uploadCover(j.postId, cover.uri, cover.mime)
        await submitPost(j.postId)
        sent.current = null
        if (isVideo && !asDraft) await sendVersions(j.postId, s)
      }
      Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success).catch(() => {})
      clearDraft()
      published.current = true
      // Mesure d'audience (mêmes noms que le site) : plateformes et nombre de comptes, jamais le texte.
      const plateformes = [...new Set(chosen.map(a => a.platform))]
      if (asDraft) track('brouillon_cree', { plateformes, nb: chosen.length, nature: kind })
      else track('video_programmee', { plateformes, nb: chosen.length, nature: kind, maintenant: when === 'now' })
      if (asDraft) {
        router.dismissTo('/drafts')
        return
      }
      const flash = asset && isVideo
        ? (when === 'now' ? t('Publication lancée depuis la bibliothèque.') : t('Publication programmée : la vidéo sera récupérée dans le Drive à l’heure prévue.'))
        : (when === 'now' ? t('Publication lancée.') : t('Publication programmée.'))
      if (params.first) {
        // Première vidéo de l'inscription : écran de réussite (et demande de notifications).
        const names = [...new Set(chosen.map(a => PLATFORM_LABEL[a.platform]))].join(', ')
        const w = when === 'now' ? t('dans quelques minutes') : at.toLocaleString(locale(), { weekday: 'long', day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' })
        router.replace({ pathname: '/setup/done', params: { when: w, accounts: names } })
        return
      }
      router.dismissTo({ pathname: '/', params: { day: landingDay(s), flash, t: String(Date.now()) } })
    } catch (e) {
      Haptics.notificationAsync(Haptics.NotificationFeedbackType.Error).catch(() => {})
      setErrCode(((e as { data?: { code?: string } }).data?.code) || null)
      setErr(`${(e as Error).message}${sent.current || sentItems.current ? ` ${t('Touchez de nouveau le bouton : l’envoi reprendra où il s’est arrêté.')}` : ''}`)
      setProgress(null)
    }
  }

  const go = (to: 1 | 2 | 3) => { Haptics.selectionAsync().catch(() => {}); setStep(to) }
  const pct = Math.round((progress || 0) * 100)
  const finalLabel = when === 'now' ? t('Valider et publier') : t('Valider et planifier')
  const accProblems = (a: Account) => accountProblems(a, state, config, fmtDuration, fmtSize)
  const openReview = () => { Haptics.selectionAsync().catch(() => {}); setReview(true) }
  const blocking = step === 1 ? sp.content : step === 2 ? [...sp.targets, ...kidsMissing] : sp.options
  const toSettings = <Button kind="primary" icon="right" title={t('Suivant · réglages')} disabled={sp.targets.length > 0 || kidsMissing.length > 0} onPress={() => go(3)} style={{ flex: 1 }} />
  const plan = <Button kind="primary" icon={when === 'now' ? 'bolt' : 'clock'} title={busy ? t('Envoi en cours…') : when === 'now' ? t('Publier') : t('Planifier')} loading={busy}
    disabled={!canEdit || sp.targets.length > 0 || kidsMissing.length > 0 || sp.content.length > 0} onPress={openReview} style={{ flex: 1 }} />
  const primary = step === 1
    ? <Button kind="primary" icon="right" title={t('Suivant')} disabled={sp.content.length > 0} onPress={() => go(2)} style={{ flex: 1 }} />
    : step === 2 ? (needSettings ? toSettings : plan) : plan
  const footer = (
    <View style={{ paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: insets.bottom + space.md, gap: space.sm,
      backgroundColor: c.surface, borderTopWidth: StyleSheet.hairlineWidth, borderColor: c.border }}>
      {busy ? (
        <>
          <Txt small muted numberOfLines={2} accessibilityRole="text">
            {kind === 'audio' && sound ? pct >= 100 ? t('Son envoyé · préparation de la publication…') : t('Envoi du son… {pct} %', { pct })
              : kind === 'image' && image ? pct >= 100 ? t('Image envoyée · préparation de la publication…') : t('Envoi de l’image… {pct} %', { pct })
              : kind === 'carousel' ? pct >= 100 ? t('Fichiers envoyés · préparation de la publication…') : t('Envoi des fichiers… {pct} %', { pct })
              : isVideo && video && !asset ? pct >= 100 ? t('Vidéo envoyée · préparation de la publication…') : `${t('Envoi de la vidéo… {pct} %', { pct })}${video.size ? ` (${fmtSize(video.size * (progress || 0))} / ${fmtSize(video.size)})` : ''}` : t('Envoi…')}
          </Txt>
          <View accessibilityRole="progressbar" accessibilityValue={{ min: 0, max: 100, now: pct }}
            style={{ height: 6, borderRadius: 3, backgroundColor: c.surface2, overflow: 'hidden' }}>
            <View style={{ width: `${pct}%`, height: 6, backgroundColor: c.primary }} />
          </View>
          <Txt size={12} faint>{t('Astuce · {tip}', { tip: t(TIPS[Math.floor(Date.now() / 6000) % TIPS.length]) })}</Txt>
          <Txt size={12} faint>{t('Gardez l’app ouverte pendant l’envoi.')}</Txt>
        </>
      ) : null}
      <Row gap={space.sm}>
        {step > 1 ? <Button kind="ghost" icon="left" title={t('Retour')} disabled={busy} onPress={() => go((step - 1) as 1 | 2)} /> : null}
        {primary}
      </Row>
      {step === 2 && !needSettings && n > 0 && !busy ? (
        <Button small kind="ghost" icon="settings" title={t('Régler chaque compte (facultatif)')} onPress={() => go(3)} />
      ) : null}
      {!busy ? <Missing items={blocking.slice(0, 2).map(p => t(p).replace(/\.$/, '').replace(/^./, x => x.toLowerCase()))} /> : null}
    </View>
  )

  const textOnly = kind === 'text' || isThreadsTextKind(kind)
  const tk = isThreadsTextKind(kind) ? THREADS_CAPTION[kind] : null
  const labels = [kind === 'image' ? t('Votre image') : kind === 'audio' ? t('Votre son') : textOnly ? t('Votre texte') : kind === 'carousel' ? t('Votre carrousel') : t('Votre vidéo'), t('Comptes et date'), t('Réglages')]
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
    return o ? recapOf(a, o, common, { privacyLabel: v => (TIKTOK_PRIVACY[v] ? t(TIKTOK_PRIVACY[v]) : v), coverImage: isVideo && !!cover, fmtMs: ms => fmtMs(ms / 1000), kind, threads, config, fmtNumber: num }) : []
  }
  const pickers = kind === 'audio' ? (
    <Button icon="mic" title={sound ? t('Autre son') : t('Choisir un son')} disabled={busy} onPress={chooseSoundFile} />
  ) : kind === 'image' ? (
    <Button icon="upload" title={image ? t('Autre image') : t('Choisir une image')} disabled={busy} onPress={pickImage} />
  ) : kind === 'carousel' ? (
    items.length < maxItems ? <Button icon="plus" title={items.length ? t('Ajouter des fichiers') : t('Choisir les images ou vidéos')} disabled={busy} onPress={pickItems} /> : null
  ) : textOnly ? null : (
    <Row gap={space.sm}>
      {robot.data?.enabled ? <Button icon="layers" title={t('Bibliothèque')} disabled={busy} onPress={() => setLibrary(true)} style={{ flex: 1 }} /> : null}
      <Button icon="upload" title={video ? t('Autre fichier') : t('Fichier')} disabled={busy} onPress={pickVideo} style={{ flex: 1 }} />
    </Row>
  )
  const mediaHint = kind === 'audio' ? t('MP3 ou M4A, gardé tel quel : un épisode de podcast, {max} au plus.', { max: config ? fmtSize(config.max_upload_bytes) : t('1 Go') })
    : kind === 'image' ? t('JPEG ou PNG, 8 Mo au plus (10 Mo pour une Page Facebook). Threads et Pages Facebook.')
    : kind === 'carousel' ? t('De {min} à {max} images ou vidéos, dans l’ordre choisi. Threads seulement.', { min: minItems, max: maxItems })
    : kind === 'text' ? t('Publication texte, sans image ni vidéo : Threads et Pages Facebook. Écrivez-la ci-dessous.')
    : tk ? t('Sans image ni vidéo, Threads seulement : saisie ci-dessous.')
    : t('MP4 ou MOV, vertical, {max} au plus', { max: config ? fmtSize(config.max_upload_bytes) : t('1 Go') })

  return (
    <>
      <Stack.Screen options={{ title: labels[step - 1], gestureEnabled: !busy }} />
      <Screen key={step} footer={footer} scrollRef={scroll}>
        <StepProgress step={step} total={total} label={labels[step - 1]} />
        {step === 1 ? <StorageBanner space={spacesAll.find(x => x.org_id === org)} /> : null}
        {resumed && step === 1 ? (
          <Msg kind="info">{t('Saisie reprise là où vous l’aviez laissée.')}{' '}
            <Text onPress={restart} style={{ color: c.primary, fontWeight: '600' }} accessibilityRole="button">{t('Repartir de zéro')}</Text>
          </Msg>
        ) : null}
        {!canEdit ? <Msg kind="err">{t('Votre niveau sur ces comptes (Lecture seule) ne permet pas de publier. Demandez à leur propriétaire.')}</Msg> : null}
        {accounts.error ? <Msg kind="err">{accounts.error}</Msg> : null}

        {step === 1 ? (
          <>
            {kinds.length > SEG_MAX_KINDS ? (
              <Choice<PostKind> label={t('Type de publication')} value={kind} disabled={busy} onChange={setKind}
                options={kinds.map(k => [k, t(KIND_LABEL[k])] as [PostKind, string])} />
            ) : kinds.length > 1 ? (
              <Seg<PostKind> label={t('Type de publication')} value={kind} onChange={v => !busy && setKind(v)}
                options={kinds.map(k => [k, t(KIND_LABEL[k])] as [PostKind, string])} />
            ) : null}
            <View style={{ backgroundColor: c.surface, borderRadius: radius.lg, padding: space.lg, gap: space.md, borderWidth: StyleSheet.hairlineWidth, borderColor: c.border }}>
              {kind === 'audio' ? (sound ? (
                <Row gap={space.md}>
                  <View style={{ width: 56, height: 56, borderRadius: radius.sm, backgroundColor: c.surface2, alignItems: 'center', justifyContent: 'center' }}>
                    <Icon name="mic" size={24} color={c.muted} />
                  </View>
                  <View style={{ flex: 1, minWidth: 0, gap: 4 }}>
                    <Txt bold numberOfLines={2}>{sound.name}</Txt>
                    <Txt size={12} muted>{sound.size ? fmtSize(sound.size) : t('taille inconnue')}</Txt>
                  </View>
                </Row>
              ) : null) : kind === 'image' ? (image ? (
                <Row gap={space.md} style={{ alignItems: 'flex-start' }}>
                  <Image source={{ uri: image.uri }} style={{ width: 96, height: 128, borderRadius: radius.sm, backgroundColor: c.surface2 }} contentFit="cover" accessibilityLabel={t('Image choisie')} />
                  <View style={{ flex: 1, minWidth: 0, gap: 4 }}>
                    <Txt bold numberOfLines={2}>{image.name}</Txt>
                    <Txt size={12} muted>{image.size ? fmtSize(image.size) : t('taille inconnue')}</Txt>
                  </View>
                </Row>
              ) : null) : kind === 'carousel' ? (items.length ? (
                <View style={{ gap: space.sm }}>
                  <Txt small bold>{t('{n} / {max} éléments', { n: items.length, max: maxItems })}</Txt>
                  {items.map((it, i) => (
                    <Row key={`${it.uri}-${i}`} gap={space.sm}>
                      {(it.mime || '').startsWith('video/')
                        ? <View style={{ width: 40, height: 52, borderRadius: 6, backgroundColor: c.surface2, alignItems: 'center', justifyContent: 'center' }}><Icon name="video" size={18} color={c.faint} /></View>
                        : <Image source={{ uri: it.uri }} style={{ width: 40, height: 52, borderRadius: 6, backgroundColor: c.surface2 }} contentFit="cover" accessible={false} />}
                      <View style={{ flex: 1, minWidth: 0 }}>
                        <Txt small bold numberOfLines={1}>{i + 1}. {it.name}</Txt>
                        <Txt size={12} muted>{it.size ? fmtSize(it.size) : t('taille inconnue')}{it.duration ? ` · ${fmtDuration(it.duration)}` : ''}</Txt>
                      </View>
                      <Pressable onPress={() => setItems(list => list.filter((_, j) => j !== i))} disabled={busy} accessibilityRole="button"
                        accessibilityLabel={t('Retirer {name}', { name: it.name })} style={{ width: 44, height: 44, alignItems: 'center', justifyContent: 'center' }}>
                        <Icon name="close" size={18} color={c.muted} />
                      </Pressable>
                    </Row>
                  ))}
                </View>
              ) : null) : textOnly ? null : asset ? (
                <Row gap={space.md} style={{ alignItems: 'flex-start' }}>
                  <View style={{ width: 72, height: 104, borderRadius: radius.sm, backgroundColor: c.surface2, overflow: 'hidden' }}>
                    {asset.thumbnail && headers ? <Image source={{ uri: apiUrl(asset.thumbnail, org), headers }} style={{ width: 72, height: 104 }} contentFit="cover" /> : null}
                  </View>
                  <View style={{ flex: 1, minWidth: 0, gap: 4 }}>
                    <Txt bold numberOfLines={2}>{asset.name}</Txt>
                    <Txt small muted>{fmtDuration(asset.duration_sec)}{asset.size ? ` · ${fmtSize(asset.size)}` : ''}</Txt>
                    <Txt small muted numberOfLines={1}>{asset.source_name}{asset.folder ? ` / ${asset.folder}` : ''}</Txt>
                  </View>
                </Row>
              ) : video ? (
                <>
                  <Txt bold numberOfLines={1}>{video.name}</Txt>
                  <Txt size={12} muted>{video.size ? fmtSize(video.size) : t('taille inconnue')} · {fmtDuration(video.duration)}</Txt>
                  <LocalPreview key={video.uri} uri={video.uri} />
                </>
              ) : null}
              {pickers}
              {!hasVideo || textOnly || kind === 'carousel' ? <Txt size={12} muted center>{mediaHint}</Txt> : null}
            </View>

            {hasVideo ? (
              <View onLayout={e => { textY.current = e.nativeEvent.layout.y }}
                style={{ backgroundColor: c.surface, borderRadius: radius.lg, padding: space.lg, gap: space.md, borderWidth: StyleSheet.hairlineWidth, borderColor: c.border }}>
                <View style={{ gap: 6 }}>
                  <Row gap={6}>
                    <Txt small bold>{t('Titre')}</Txt>
                    <Pressable hitSlop={10} accessibilityRole="button" accessibilityLabel={t('À quoi sert le titre')}
                      onPress={() => showDialog(t('Titre'), t('Le titre est le nom de la publication dans votre planning. Il est aussi proposé aux réseaux qui acceptent un titre (modifiable pour chacun dans les réglages).'))}>
                      <Icon name="info" size={16} color={c.muted} />
                    </Pressable>
                  </Row>
                  <Field value={title} maxLength={200} editable={!busy} onChangeText={setTitle} accessibilityLabel={t('Titre')} placeholder={t('Ex. : Tuto coiffure en 30 secondes')} />
                </View>
                <View style={{ gap: 6 }}>
                  <Row style={{ justifyContent: 'space-between' }}>
                    <Txt small bold>{t(tk ? tk.label : 'Légende')}</Txt>
                    {caption.length > 120 ? (
                      <Pressable hitSlop={10} onPress={() => setCaptionOpen(o => !o)} accessibilityRole="button" accessibilityState={{ expanded: captionOpen }}>
                        <Txt small bold color={c.accent}>{captionOpen ? t('Réduire') : t('Tout afficher')}</Txt>
                      </Pressable>
                    ) : null}
                  </Row>
                  <Field value={caption} maxLength={CAPTION_MAX} editable={!busy} onChangeText={setCaption} multiline accessibilityLabel={t(tk ? tk.label : 'Légende')}
                    placeholder={tk ? t(tk.placeholder) : kind === 'video' ? t('Le texte sous la vidéo, avec vos #hashtags') : t('Le texte de la publication, avec vos #hashtags')} style={captionOpen ? undefined : { maxHeight: 150 }}
                    hint={tk ? t('{n} / {max} caractères.', { n: threadsLength(caption).toLocaleString(locale()), max: threadsKindLimits(config).text.toLocaleString(locale()) })
                      : t(count.tags > 1 ? '{chars} / {max} · {tags} hashtags' : '{chars} / {max} · {tags} hashtag', { chars: count.chars.toLocaleString(locale()), max: CAPTION_MAX.toLocaleString(locale()), tags: count.tags })} />
                </View>
                {isThreadsTextKind(kind) ? <ThreadsKindFields kind={kind} value={threads} onChange={setThreads} limits={threadsKindLimits(config)} busy={busy} /> : null}
              </View>
            ) : null}

            {hasVideo && isVideo ? (
              <View style={{ backgroundColor: c.surface, borderRadius: radius.lg, padding: space.lg, gap: space.md, borderWidth: StyleSheet.hairlineWidth, borderColor: c.border }}>
                <View style={{ gap: 6 }}>
                  <Txt small bold>{t('Limite d’âge')}</Txt>
                  <Seg<'' | 'yes' | 'no'> label={t('Vidéo conçue pour les enfants')} value={kids} onChange={v => !busy && setKids(v)}
                    options={[['no', t('Tout public')], ['yes', t('Pour les enfants')]]} />
                  <Txt size={12} muted>{t('« Pour les enfants » : conçue avant tout pour les moins de 13 ans (YouTube le demande à chaque vidéo).')}</Txt>
                </View>
                <View style={{ gap: 6, borderTopWidth: StyleSheet.hairlineWidth, borderColor: c.border, paddingTop: space.md }}>
                  <Txt small bold>{t('Droits d’auteur')}</Txt>
                  <Txt size={12} muted>{t('La vidéo reprend-elle une œuvre (musique, chorégraphie, extrait) ?')}</Txt>
                  <Row wrap>
                    {(['public_domain', 'protected', 'unknown'] as Rights[]).map(r => (
                      <Chip key={r} label={t(RIGHTS_LABEL[r])} selected={rights === r} onPress={busy ? undefined : () => setRights(rights === r ? '' : r)} />
                    ))}
                  </Row>
                  {isRisky(rights || null) ? <Msg kind="warn">{t(RIGHTS_WARNING)}</Msg> : null}
                  {rights ? <Field value={rightsNote} onChangeText={setRightsNote} maxLength={300} editable={!busy}
                    placeholder={t('Note (ex. reprise — Wicked, Stephen Schwartz)')} accessibilityLabel={t('Note sur les droits')} /> : null}
                </View>
                <View style={{ borderTopWidth: StyleSheet.hairlineWidth, borderColor: c.border, paddingTop: space.md }}>
                  <Check label={t('Contenu généré ou modifié par IA')} checked={ai} disabled={busy} onChange={setAi}
                    hint={t('Une personne, un lieu ou un événement réaliste créé ou modifié (IA comprise). Signalé à YouTube et TikTok.')} />
                </View>
              </View>
            ) : null}
          </>
        ) : null}

        {step === 2 ? (
          <>
            {accounts.loading && !accounts.data ? <Loading /> : null}
            {accounts.data && all.length === 0 ? (
              <Empty title={t('Connectez un compte pour publier')} icon="plus"
                action={<Button kind="primary" icon="plus" title={t('Connecter un compte')} onPress={() => router.push('/accounts')} />}>
                {t('Une publication part sur un ou plusieurs comptes TikTok, YouTube, Instagram, Threads ou Pages Facebook. Connectez-en un, puis revenez ici.')}
              </Empty>
            ) : null}
            <Section title={n ? t('Comptes · {n}', { n }) : t('Comptes')} aside={n ? <Button small kind="ghost" title={t('Modifier')} disabled={busy} onPress={() => setPicking(true)} /> : undefined}>
              {!n ? <Button kind="secondary" icon="plus" title={t('Choisir les comptes')} onPress={() => setPicking(true)} /> : null}
              {chosen.map(a => {
                const k = accKey(a)
                return (
                  <Row key={k} gap={space.md} style={{ borderTopWidth: StyleSheet.hairlineWidth, borderColor: c.border, paddingTop: space.sm }}>
                    <Avatar src={a.avatar_url} name={a.name} platform={a.platform} size={36} />
                    <View style={{ flex: 1, minWidth: 0 }}>
                      <Txt bold numberOfLines={1}>{a.name || PLATFORM_LABEL[a.platform]}</Txt>
                      <Txt small muted numberOfLines={1}>{summaryOf(a, opts[k], kind)}</Txt>
                    </View>
                    <Pressable onPress={() => remove(k)} disabled={busy} accessibilityRole="button" accessibilityLabel={t('Retirer {name}', { name: a.name || PLATFORM_LABEL[a.platform] })}
                      style={{ width: 44, height: 44, alignItems: 'center', justifyContent: 'center' }}>
                      <Icon name="close" size={18} color={c.muted} />
                    </Pressable>
                  </Row>
                )
              })}
            </Section>

            <Section title={t('Quand')}>
              <Seg label={t('Quand')} value={when} onChange={v => !busy && setWhen(v)} options={[['at', t('Planifier')], ['now', t('Tout de suite')]]} />
              {when === 'at' ? (
                <>
                  {sameTime ? <DateParts value={at} onChange={setAt} disabled={busy} /> : null}
                  {n > 1 ? <Check label={t('Même jour et heure pour tous les comptes')} checked={sameTime} onChange={setSameTime} disabled={busy} /> : null}
                  {!sameTime ? chosen.map(a => (
                    <DateParts key={accKey(a)} label={`${a.name || ''} (${PLATFORM_LABEL[a.platform]})`} value={times[accKey(a)] || at} disabled={busy}
                      onChange={d => setTimes(t => ({ ...t, [accKey(a)]: d }))} />
                  )) : null}
                </>
              ) : <Txt small muted>{t('La publication part dès que la vidéo est envoyée.')}</Txt>}
            </Section>

            {n && near.data ? (
              <Section title={t('Déjà prévu ce jour-là')}>
                {close.length ? (
                  <Txt small color={c.warn}>{t('À moins d’1 h d’une autre vidéo sur {accounts} : les réseaux montrent moins deux vidéos trop proches.', { accounts: close.join(', ') })}</Txt>
                ) : null}
                {chosen.map(a => {
                  const k = accKey(a), list = nearby[k] || [], mine = timeOf(k)
                  return (
                    <View key={k} style={{ gap: 4, borderTopWidth: StyleSheet.hairlineWidth, borderColor: c.border, paddingTop: space.sm }}>
                      <Row gap={6}><Avatar src={a.avatar_url} name={a.name} platform={a.platform} size={20} /><Txt small bold numberOfLines={1} style={{ flex: 1 }}>{a.name || PLATFORM_LABEL[a.platform]}</Txt></Row>
                      {[...list.map(x => ({ at: x.at, title: x.title, warn: x.minutes < 60, me: false })), { at: mine, title: title.trim() || t('Cette vidéo'), warn: false, me: true }]
                        .sort((x, y) => x.at.getTime() - y.at.getTime())
                        .map((x, i) => (
                          <Row key={i} gap={space.sm}>
                            <Txt small bold color={x.me ? c.primary : x.warn ? c.warn : c.muted} style={{ width: 48 }}>
                              {x.at.toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' })}
                            </Txt>
                            <Txt small numberOfLines={1} style={{ flex: 1 }} color={x.me ? c.primary : c.text}>{x.me ? t('{title} (celle-ci)', { title: x.title }) : x.title === 'Sans titre' ? t('Sans titre') : x.title}</Txt>
                          </Row>
                        ))}
                      {!list.length ? <Txt size={12} muted>{t('Rien d’autre ce jour-là.')}</Txt> : null}
                    </View>
                  )
                })}
              </Section>
            ) : null}
          </>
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
        {errCode === 'storage_required' || errCode === 'storage_full' ? (
          <Button icon="folder" title={errCode === 'storage_full' ? t('Voir le stockage') : t('Relier Google Drive')} onPress={() => router.push('/storage')} />
        ) : null}
        <Sheet visible={!!ask} title={t('Une question rapide')} onClose={() => answer(null)}>
          <Txt muted>{t('Qu’est-ce qui vous a arrêté ? Facultatif, ça nous aide à simplifier l’app.')}</Txt>
          {([['no_video', 'Ma vidéo n’était pas prête'], ['when', 'Je ne savais pas quand publier'], ['accounts', 'Un souci avec mes comptes'], ['too_complex', 'C’était trop compliqué']] as [AbandonReason, string][]).map(([k, l]) => (
            <Button key={k} title={t(l)} onPress={() => answer(k)} />
          ))}
          <Field label={t('Autre raison')} value={otherText} onChangeText={setOtherText} maxLength={500} placeholder={t('En quelques mots')} />
          {otherText.trim() ? <Button kind="primary" title={t('Envoyer')} onPress={() => answer('other')} /> : null}
          <Button kind="ghost" title={t('Passer')} onPress={() => answer(null)} />
        </Sheet>
      </Screen>

      <ReviewSheet visible={review} onClose={() => setReview(false)} accounts={chosen} busy={busy} finalLabel={finalLabel}
        when={a => (when === 'now' ? null : timeOf(accKey(a)))} recap={recap} problems={accProblems} renderEdit={panel}
        onRemove={a => remove(accKey(a))} onDone={() => publish()} onDraft={() => publish(true)} />
      <AccountSheet visible={picking} onClose={() => setPicking(false)} picked={picked} detail={accountDetail} why={a => kindProblem(config, kind, a.platform)}
        onChange={(keys, added) => {
          if (busy) return
          setPicked(p => p.filter(k => keys.includes(k)))
          add(added)
        }} />
      <LibrarySheet visible={library} onClose={() => setLibrary(false)} onPick={takeAsset} />
    </>
  )
}
