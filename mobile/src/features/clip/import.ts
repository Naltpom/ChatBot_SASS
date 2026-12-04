// Import d'une vidéo du téléphone vers Clip Maker, par morceaux lus un à un dans le fichier (jamais la vidéo entière en
// mémoire). Les décisions (morceau suivant, attente, reprise, abandon) sont dans import-logic.ts.
import { File } from 'expo-file-system'
import { ApiError, call } from '../../lib/http'
import { t } from '../../lib/i18n'
import { putBytes } from '../../lib/upload'
import { adminCall } from '../admin/stepup'
import { CLIP_BASE, type UploadStart, type UploadState } from '../../core/clip.ts'
import { nextStep, startImport, type ImportEvent } from './import-logic.ts'

export interface UploadVideo {
  uri: string; size: number; name: string
  onProgress(sent: number, total: number): void
  /** Vrai pendant que l'import attend le serveur (coupure), faux dès qu'un morceau repasse. */
  onWait(waiting: boolean): void
  isCancelled(): boolean
}

const sleep = (ms: number) => new Promise<void>(r => setTimeout(r, ms))

/** Envoie le fichier et rend l'identifiant de l'import (pour POST /jobs { upload_id }). */
export async function uploadVideo(o: UploadVideo): Promise<string> {
  const start = await adminCall(() => call<UploadStart>(`${CLIP_BASE}/uploads`, {
    method: 'POST', body: JSON.stringify({ name: o.name, size: o.size }),
  }))
  const uid = start.upload_id
  const base = `${CLIP_BASE}/uploads/${encodeURIComponent(uid)}`
  const readState = () => call<UploadState>(base)
  let { state, action } = startImport(o.size, start.chunk)
  let waiting = false
  let lastError: unknown = null
  const handle = new File(o.uri).open()
  try {
    for (;;) {
      if (o.isCancelled()) throw new ApiError(0, t('Import annulé.'))
      let event: ImportEvent
      if (action.kind === 'done') return uid
      if (action.kind === 'abort') {
        if (action.reason === 'short') throw new ApiError(0, t('Le fichier est plus court que prévu : relancez l’import.'))
        if (action.reason === 'fails' || !lastError) throw new ApiError(0, t('Import interrompu : le serveur ne répond plus. Relancez l’import.'))
        throw lastError
      }
      try {
        if (action.kind === 'send') {
          handle.offset = action.offset
          const bytes = await handle.readBytes(action.length)
          if (bytes.length === 0) { action = { kind: 'abort', reason: 'short' }; continue }
          const at = action.offset
          // Une re-vérification au milieu : l'appel relancé par adminCall relit l'octet reçu au lieu de renvoyer le morceau.
          let attempt = 0
          event = await adminCall(async (): Promise<ImportEvent> => {
            if (attempt++ > 0) return { kind: 'state', received: (await readState()).received }
            const res = await putBytes<{ received?: number }>(`${base}?offset=${at}`, bytes, 'application/octet-stream', { retries: 0 })
            return { kind: 'sent', received: typeof res?.received === 'number' ? res.received : at + bytes.length }
          })
        } else {
          if (action.kind === 'wait') {
            if (!waiting) { waiting = true; o.onWait(true) }
            await sleep(action.ms)
            if (o.isCancelled()) throw new ApiError(0, t('Import annulé.'))
          }
          event = { kind: 'state', received: (await adminCall(readState)).received }
        }
      } catch (e) {
        if (o.isCancelled()) throw new ApiError(0, t('Import annulé.'))
        // Vérification annulée, fichier illisible : rien à attendre du serveur.
        if (!(e instanceof ApiError)) throw e
        lastError = e
        event = { kind: 'failed', status: e.status }
      }
      if (event.kind === 'sent' && waiting) { waiting = false; o.onWait(false) }
      ;({ state, action } = nextStep(state, event))
      if (event.kind !== 'failed') o.onProgress(state.offset, o.size)
    }
  } finally {
    handle.close()
    if (waiting) o.onWait(false)
  }
}
