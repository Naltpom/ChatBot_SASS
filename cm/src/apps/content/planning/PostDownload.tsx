// Unique bouton Télécharger de la fiche Publication : lance tous les fichiers du média (plan de core/socle/post-preview.ts)
// et dit dans la page où il en est, sans boîte ni notification.
import { useEffect, useState } from 'react'
import { ApiError, fetchFile, type Post } from '../../../lib/api'
import { postDownloadLink, postItemPath, postMediaPath, postThumbnailPath } from '../api'
import { downloadLabel, downloadPlan, downloadStatus, type DownloadFile } from '../../../core/socle/post-preview.ts'
import { Icon } from '../../../ui/ui'
import { t } from '../../../lib/i18n'
import { dispositionName, downloadMethod, fallbackFile, runDownloads, savedName, signedLinkOf } from './post-download.ts'

/** Durée du retour « n fichiers enregistrés » avant qu'il s'efface. */
const SAVED_NOTICE_MS = 4000
/** Lien d'un fichier enregistré, gardé le temps que le navigateur l'écrive. */
const BLOB_URL_MS = 60_000

type Fetched = { blob: Blob; disposition: string | null } | { href: string; newTab: boolean }
interface Run { total: number; done: number; failed: number; retry: DownloadFile[] }

function pathOf(post: Post, f: DownloadFile): string {
  if (f.source === 'preview' && post.preview) return post.preview.url
  if (f.what === 'item') return postItemPath(post.id, f.index ?? 0)
  return f.what === 'thumbnail' ? postThumbnailPath(post.id) : postMediaPath(post.id)
}

function clickLink(href: string, name: string, newTab: boolean) {
  const a = document.createElement('a')
  a.href = href
  a.download = name
  if (newTab) { a.target = '_blank'; a.rel = 'noreferrer' }
  document.body.append(a)
  a.click()
  a.remove()
}

function save(f: DownloadFile, data: Fetched) {
  if ('href' in data) { clickLink(data.href, f.name, data.newTab); return }
  const url = URL.createObjectURL(data.blob)
  clickLink(url, savedName(f, dispositionName(data.disposition)), false)
  window.setTimeout(() => URL.revokeObjectURL(url), BLOB_URL_MS)
}

/** `thumbnail` : la miniature ordinaire a pu être lue (false : son chargement a échoué). */
export function PostDownload({ post, thumbnail }: { post: Post; thumbnail?: boolean }) {
  const plan = downloadPlan(post, { thumbnail })
  const [run, setRun] = useState<Run | null>(null)
  const status = run ? downloadStatus(run.done, run.total, run.failed) : null
  const state = status?.state
  useEffect(() => {
    if (state !== 'done') return
    const h = window.setTimeout(() => setRun(null), SAVED_NOTICE_MS)
    return () => window.clearTimeout(h)
  }, [state])
  if (!plan.files.length && !plan.reason) return null
  const label = downloadLabel(plan)
  const start = async (files: readonly DownloadFile[]) => {
    setRun({ total: files.length, done: 0, failed: 0, retry: [] })
    const result = await runDownloads<Fetched>(files, {
      fetch: async f => {
        if (downloadMethod(f) === 'link') return { href: (await postDownloadLink(post.id, signedLinkOf(f))).url, newTab: false }
        try {
          return await fetchFile(pathOf(post, f))
        } catch (e) {
          // Miniature de la plateforme : redirection vers un autre site, illisible ici ; le navigateur l'ouvre.
          if (f.what === 'thumbnail' && f.source !== 'preview' && e instanceof ApiError && e.status === 0) return { href: pathOf(post, f), newTab: true }
          throw e
        }
      },
      save,
      onProgress: (done, failed) => setRun(r => (r ? { ...r, done, failed } : r)),
      fallback: (f, e) => fallbackFile(f, e, post.preview),
    })
    setRun({ total: files.length, done: result.done, failed: result.failed.length, retry: result.failed })
  }
  const busy = state === 'progress'
  return (
    <div className="pv-dl">
      <button type="button" className="btn btn-sm pv-dl-btn" disabled={busy || !plan.files.length}
              aria-label={t(label.key, label.params)} title={t(label.key, label.params)} onClick={() => start(plan.files)}>
        <Icon name="download" size={16} />{t('Télécharger')}
      </button>
      <p className={`pv-dl-status${state === 'failed' ? ' err' : ''}`} role="status">
        {!plan.files.length && plan.reason ? t(plan.reason)
          : status ? <>
              <span>{t(status.key, status.params)}</span>
              {state === 'done' && plan.notice && <span className="muted">{t(plan.notice)}</span>}
            </>
          : null}
      </p>
      {state === 'failed' && run && (
        <button type="button" className="linkbtn pv-dl-retry" onClick={() => start(run.retry)}>{t('Réessayer')}</button>
      )}
    </div>
  )
}
