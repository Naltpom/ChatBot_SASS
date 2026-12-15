// Un clip créé devient une publication du planning de cm : MP4 téléchargé dans le cache, publication créée avec sa
// référence (une seconde programmation du même clip est refusée par le serveur), vidéo envoyée par morceaux depuis le
// fichier (publication annulée si l'envoi échoue), puis retenue sur le clip. Le fichier du cache est effacé ensuite,
// quoi qu'il arrive.
import { File } from 'expo-file-system'
import { clipFileName, postRef } from '../../../../core/apps/clip/jobs/clip-jobs.ts'
import { postText, type Clip, type Job } from '../../../../core/apps/clip/jobs/clip.ts'
import { ApiError, createPost, deletePost, PLATFORM_LABEL, submitPost, type Account } from '../../../../lib/api'
import { appComposer, type Opts } from '../../../../lib/platforms'
import { t } from '../../../../lib/i18n'
import { isRotationCancelled } from '../../../../core/socle/storage.ts'
import { askRotation } from '../../../../features/storage/parts'
import { uploadParts } from '../../../../lib/upload'
import { clipScheduled } from '../../api'
import { downloadClipFile } from '../parts/files'
import { accountsLabel, sendOrCancel, targetsFor } from './schedule-logic'

/** Part de la progression d'un clip donnée au téléchargement (le reste : l'envoi). */
const DOWNLOAD_SHARE = 0.3

const isDuplicate = (e: unknown) => e instanceof ApiError && e.status === 409 && e.data?.code === 'duplicate_ref'

function removeQuietly(uri: string) {
  try { const f = new File(uri); if (f.exists) f.delete() } catch { /* déjà effacé */ }
}

export async function scheduleClip({ job, clip, at, chosen, opts, onPart, onJob }: {
  job: Job; clip: Clip; at: Date; chosen: readonly Account[]; opts: Readonly<Record<string, Opts | undefined>>
  /** Avancement de ce clip, de 0 à 1. */
  onPart?(part: number): void
  /** Projet relu après l'enregistrement de la programmation sur le clip. */
  onJob?(j: Job): void
}): Promise<'ok' | 'duplicate'> {
  const uri = await downloadClipFile(job.id, clip, 'clip.mp4', p => onPart?.(p * DOWNLOAD_SHARE))
  try {
    const size = new File(uri).size || clip.size || 0
    let made: Awaited<ReturnType<typeof createPost>>
    try {
      made = await createPost({
        org_id: chosen[0]?.org_id ?? null,
        title: (clip.title || 'Clip').slice(0, 200),
        caption: postText(clip.caption || '', clip.hashtags || []),
        file_name: `${clipFileName(clip.title)}.mp4`,
        video_size: size,
        ref: postRef(job.id, clip.id),
        targets: targetsFor(chosen, opts, at, (p, o) => appComposer(p).toApi(o, { kind: 'video' })),
      }, askRotation)
    } catch (e) {
      if (isDuplicate(e)) return 'duplicate'
      if (isRotationCancelled(e)) throw new Error(t('Non envoyé : la place n’a pas été libérée.'), { cause: e })
      throw e
    }
    await sendOrCancel(async () => {
      await uploadParts(made.post_id, uri, size, made.part_size || size,
        (sent, total) => onPart?.(DOWNLOAD_SHARE + (1 - DOWNLOAD_SHARE) * (total ? sent / total : 1)))
      await submitPost(made.post_id)
    }, () => deletePost(made.post_id))
    const j = await clipScheduled(job.id, clip.id, { post_id: made.post_id, at: at.toISOString(), accounts: accountsLabel(chosen, PLATFORM_LABEL) })
    onJob?.(j)
    return 'ok'
  } finally { removeQuietly(uri) }
}
