// Brouillons du studio : clips modifiés sur le téléphone, fusionnés avec chaque réponse du serveur (rendu, notes) et
// enregistrés seuls une seconde après la dernière modification.
import { useCallback, useEffect, useLayoutEffect, useReducer, useRef, useState } from 'react'
import { AppState } from 'react-native'
import type { Clip, Job } from '../../../../core/apps/clip/jobs/clip.ts'
import { applyPatch, mergeServerClips, payload } from '../../../../core/apps/clip/editor/clip-editor.ts'
import { clipError, saveDraft } from '../../api'
import { AUTOSAVE_START, SAVE_DELAY_MS, autosave, canSend, hasUnsaved, saveStatus, type SaveStatus } from './autosave-logic'

export interface Drafts {
  clips: Clip[]
  /** Clips à jour au moment de l'appel (y compris une modification pas encore affichée). */
  current(): Clip[]
  edit(fn: (cs: Clip[]) => Clip[]): void
  update(id: string, patch: Partial<Clip>): void
  add(c: Clip): void
  remove(id: string): void
  /** Enregistre tout de suite, après l'envoi en cours s'il y en a un ; l'erreur remonte à l'appelant. */
  flush(): Promise<void>
  /** null pour un projet terminé (lecture seule). */
  status: SaveStatus | null
  error: string
}

export function useDrafts(job: Job, onJob: (j: Job) => void): Drafts {
  const readOnly = job.status !== 'review'
  const [clips, setClips] = useState<Clip[]>(() => job.clips.map(c => ({ ...c })))
  const ref = useRef(clips)
  // Clips retirés ici : une réponse du serveur partie avant l'enregistrement ne les ramène pas.
  const deleted = useRef(new Set<string>())
  const [save, dispatch] = useReducer(autosave, AUTOSAVE_START)
  const saveRef = useRef(save)
  useLayoutEffect(() => { saveRef.current = save })
  const revRef = useRef(0)
  const savedRef = useRef(0)
  const inflight = useRef<Promise<void> | null>(null)
  const [error, setError] = useState('')
  const live = useRef({ job, onJob, readOnly })
  useLayoutEffect(() => { live.current = { job, onJob, readOnly } })

  const set = (next: Clip[]) => { ref.current = next; setClips(next) }

  useEffect(() => { set(mergeServerClips(ref.current, job.clips, deleted.current)) }, [job])

  const send = async () => {
    const { job: j } = live.current
    const rev = revRef.current
    dispatch({ type: 'send', rev })
    try {
      const res = await saveDraft(j.id, ref.current.map(payload))
      savedRef.current = Math.max(savedRef.current, rev)
      dispatch({ type: 'ok', rev })
      setError('')
      live.current.onJob(res)
    } catch (e) {
      dispatch({ type: 'fail', rev })
      setError(clipError(e))
      throw e
    }
  }

  const flush = useCallback(async () => {
    while (inflight.current) await inflight.current.catch(() => {})
    if (!hasUnsaved(live.current.readOnly, revRef.current, savedRef.current)) return
    const p = send()
    inflight.current = p
    try { await p } finally { if (inflight.current === p) inflight.current = null }
  }, [])

  // Relancé aussi à la fin d'un envoi, pour les modifications faites pendant ; un échec sans modification depuis attend la suivante.
  useEffect(() => {
    if (readOnly || !canSend(save) || save.failed === save.rev) return
    const id = setTimeout(() => { if (canSend(saveRef.current)) flush().catch(() => {}) }, SAVE_DELAY_MS)
    return () => clearTimeout(id)
  }, [save.rev, save.sending]) // eslint-disable-line react-hooks/exhaustive-deps -- save suivi par rev et sending : le minuteur ne repart qu'à une modification ou à la fin d'un envoi ; readOnly omis : flush relit live.current.readOnly et n'envoie rien en lecture seule ; flush est stable

  // Le retour ou le passage en arrière-plan coupe le minuteur : ce qui reste part tout de suite.
  useEffect(() => {
    const leave = () => {
      if (hasUnsaved(live.current.readOnly, revRef.current, savedRef.current)) flush().catch(() => {})
    }
    const sub = AppState.addEventListener('change', s => { if (s !== 'active') leave() })
    return () => { sub.remove(); leave() }
  }, [flush])

  const edit = useCallback((fn: (cs: Clip[]) => Clip[]) => {
    if (live.current.readOnly) return
    set(fn(ref.current))
    revRef.current += 1
    dispatch({ type: 'edit' })
  }, [])
  const update = useCallback((id: string, patch: Partial<Clip>) =>
    edit(cs => cs.map(c => c.id === id ? applyPatch(c, patch) : c)), [edit])
  const add = useCallback((c: Clip) => edit(cs => [...cs, c].sort((a, b) => a.start - b.start)), [edit])
  const remove = useCallback((id: string) => {
    deleted.current.add(id)
    edit(cs => cs.filter(c => c.id !== id))
  }, [edit])

  return {
    clips, current: () => ref.current, edit, update, add, remove, flush,
    status: readOnly ? null : saveStatus(save), error,
  }
}
