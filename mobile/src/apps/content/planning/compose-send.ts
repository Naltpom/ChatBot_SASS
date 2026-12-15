// Envoi de la Nouvelle publication : création du post, envoi du fichier par morceaux (ou des éléments du
// carrousel), couverture, versions d'essai Instagram. Un envoi interrompu reprend le même post là où il s'est arrêté
// tant que le contenu n'a pas changé (signature du corps et des fichiers).
import { createPost as createPostApi, deletePost, PLATFORM_LABEL, RIGHTS_WARNING, submitPost, type Account, type Asset, type PostKind } from '../../../lib/api'
import { track } from '../../../lib/analytics'
import { fmtSize } from '../../../lib/format'
import { t } from '../../../lib/i18n'
import { can } from '../../../lib/platforms'
import { uploadCover, uploadItemParts, uploadParts } from '../../../lib/upload'
import { showDialog } from '../../../ui/dialog'
import { isRotationCancelled } from '../../../core/socle/storage.ts'
import { askRotation } from '../../espace/settings'
import { accKey, buildBody, postOrg, type ComposeState, type InstaOpts } from './compose'
import type { Cover, PickedVideo } from './compose-pickers'
import { isAttachmentKind } from './compose-files'
import { isThreadsTextKind } from './threads-kind'

/** Envois en cours, gardés d'un essai à l'autre (un par fichier, un par carrousel). */
export interface SendResume {
  file: { sig: string; postId: number; partSize: number; done: number } | null
  items: { sig: string; postId: number; partSize: number; next: number } | null
}

export interface SendInput {
  s: ComposeState & { caption: string; rights?: string; rightsNote?: string }
  kind: PostKind
  chosen: Account[]
  org: number | null
  video: PickedVideo | null
  image: PickedVideo | null
  sound: PickedVideo | null
  items: PickedVideo[]
  /** Fichier d'une story ou d'un document. */
  attachment: PickedVideo | null
  asset: Asset | null
  cover: Cover | null
  /** Brouillon : la publication est envoyée mais rien ne part (cibles DRAFT), elle attend dans Brouillons. */
  asDraft: boolean
}

/** Œuvre protégée : l'envoi attend un « Publier quand même ». */
export function confirmProtected(chosen: Account[]): Promise<boolean> {
  const names = [...new Set(chosen.map(a => PLATFORM_LABEL[a.platform]))].join(', ')
  return new Promise<boolean>(res => showDialog(t('Œuvre protégée'), t('{warning}\n\nPublier quand même sur {names} ?', { warning: t(RIGHTS_WARNING), names }), [
    { text: t('Annuler'), style: 'cancel', onPress: () => res(false) }, { text: t('Publier quand même'), style: 'destructive', onPress: () => res(true) },
  ], { cancelable: true, onDismiss: () => res(false) }))
}

// Versions d'essai Instagram : une publication chacune, reliée à la principale (variant_of), en Reel d'essai sur
// le même compte ; vidéo et couverture de la version 1 quand la version n'en a pas.
async function sendVersions(mainId: number, { s, chosen, org, asset, video, cover }: SendInput) {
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
      // La principale est déjà validée : refuser de faire de la place pour une version ne fait que la sauter.
      const made = await createPostApi({ ...body, variant_of: mainId }, askRotation).catch((e: unknown) => { if (isRotationCancelled(e)) return null; throw e })
      if (!made) continue
      if (vid) await uploadParts(made.post_id, vid.uri, vid.size, made.part_size || vid.size, () => {}, 0)
      const cv = v.cover || cover
      if (cv) await uploadCover(made.post_id, cv.uri, cv.mime)
      if (vid) await submitPost(made.post_id)
    }
  }
}

/** Envoie la publication ; `onProgress` reçoit la part envoyée (0 à 1). Lève l'erreur de l'API, ou l'abandon
 *  reconnu par `isRotationCancelled` quand la personne refuse de faire de la place. */
export async function sendPost(input: SendInput, resume: SendResume, onProgress: (p: number) => void): Promise<void> {
  const { s, kind, chosen, org, video, image, sound, items, attachment, asset, cover, asDraft } = input
  const isVideo = kind === 'video'
  const file = isVideo ? video : kind === 'image' ? image : kind === 'audio' ? sound : isAttachmentKind(kind) ? attachment : null
  const createPost = (body: object) => createPostApi(asDraft ? { ...body, draft: true } : body, askRotation)
  if (kind === 'text' || isThreadsTextKind(kind)) {
    // Texte seul, sondage, texte long, fil : rien à envoyer, la publication est prête tout de suite.
    await createPost(buildBody(postOrg(chosen, org).org, s, { kind: 'none' }))
  } else if (kind === 'carousel') {
    const list = items.map(i => ({ name: i.name, size: i.size }))
    const body = buildBody(postOrg(chosen, org).org, s, { kind: 'items', items: list })
    const sig = JSON.stringify({ ...body, uris: items.map(i => i.uri) })
    let job = resume.items
    if (job && job.sig !== sig) { deletePost(job.postId).catch(() => {}); job = null }
    if (!job) {
      const plan = await createPost(body)
      job = { sig, postId: plan.post_id, partSize: plan.part_size || Math.max(1, ...list.map(i => i.size)), next: 0 }
      resume.items = job
    }
    const j = job
    const total = list.reduce((n, i) => n + i.size, 0) || 1
    for (let index = j.next; index < items.length; index++) {
      const before = list.slice(0, index).reduce((n, i) => n + i.size, 0)
      await uploadItemParts(j.postId, index, items[index].uri, items[index].size, j.partSize, done => onProgress((before + done) / total))
      j.next = index + 1
    }
    await submitPost(j.postId)
    resume.items = null
  } else if (asset && isVideo) {
    const made = await createPost(buildBody(postOrg(chosen, org).org, s, { kind: 'asset', id: asset.id }))
    if (cover) await uploadCover(made.post_id, cover.uri, cover.mime)
    if (!asDraft) await sendVersions(made.post_id, input)
  } else if (file) {
    const body = buildBody(postOrg(chosen, org).org, s, { kind: 'file', name: file.name, size: file.size })
    const sig = JSON.stringify({ ...body, uri: file.uri })
    let job = resume.file
    if (job && job.sig !== sig) { deletePost(job.postId).catch(() => {}); job = null }
    if (!job) {
      const plan = await createPost(body)
      job = { sig, postId: plan.post_id, partSize: plan.part_size || file.size, done: 0 }
      resume.file = job
    }
    const j = job
    await uploadParts(j.postId, file.uri, file.size, j.partSize, (done, total) => {
      onProgress(total ? done / total : 0)
      j.done = Math.ceil(done / j.partSize)
    }, j.done)
    if (cover && isVideo) await uploadCover(j.postId, cover.uri, cover.mime)
    await submitPost(j.postId)
    resume.file = null
    if (isVideo && !asDraft) await sendVersions(j.postId, input)
  }
}

/** Texte du suivi de l'envoi ; `progress` de 0 à 1. */
export function sendingLabel({ kind, progress, video, asset, image, sound, attachment }: Pick<SendInput, 'kind' | 'video' | 'asset' | 'image' | 'sound' | 'attachment'> & { progress: number }): string {
  const pct = Math.round(progress * 100)
  return isAttachmentKind(kind) && attachment ? pct >= 100 ? t('Fichier envoyé · préparation de la publication…') : t('Envoi du fichier… {pct} %', { pct })
    : kind === 'audio' && sound ? pct >= 100 ? t('Son envoyé · préparation de la publication…') : t('Envoi du son… {pct} %', { pct })
    : kind === 'image' && image ? pct >= 100 ? t('Image envoyée · préparation de la publication…') : t('Envoi de l’image… {pct} %', { pct })
    : kind === 'carousel' ? pct >= 100 ? t('Fichiers envoyés · préparation de la publication…') : t('Envoi des fichiers… {pct} %', { pct })
    : kind === 'video' && video && !asset ? pct >= 100 ? t('Vidéo envoyée · préparation de la publication…') : `${t('Envoi de la vidéo… {pct} %', { pct })}${video.size ? ` (${fmtSize(video.size * progress)} / ${fmtSize(video.size)})` : ''}` : t('Envoi…')
}

/** Mesure d'audience (mêmes noms que le site) : plateformes et nombre de comptes, jamais le texte. */
export function trackSent(chosen: Account[], kind: PostKind, asDraft: boolean, now: boolean) {
  const plateformes = [...new Set(chosen.map(a => a.platform))]
  if (asDraft) track('brouillon_cree', { plateformes, nb: chosen.length, nature: kind })
  else track('video_programmee', { plateformes, nb: chosen.length, nature: kind, maintenant: now })
}

/** Message affiché par le planning après l'envoi. */
export const sentFlash = (fromLibrary: boolean, now: boolean) => (fromLibrary
  ? (now ? t('Publication lancée depuis la bibliothèque.') : t('Publication programmée : la vidéo sera récupérée dans le Drive à l’heure prévue.'))
  : (now ? t('Publication lancée.') : t('Publication programmée.')))
