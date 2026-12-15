import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { ApiError } from '../api'
import { adminBlock } from '../stepup-logic'
import { euros } from '../i18n'
import type { Page } from './api'
import type { AdminText } from './text'

export interface AdminCtx {
  t: AdminText
  /** Appel d'administration : une session à re-vérifier ouvre la fenêtre du second facteur, puis l'appel est refait. */
  run: <T>(fn: () => Promise<T>) => Promise<T>
  day: (iso: string | null | undefined) => string
}

export const Ctx = createContext<AdminCtx>(null as unknown as AdminCtx)
export const useAdmin = () => useContext(Ctx)

export const eur = euros

/** « 12,5 » ou « 12.50 € » en centimes ; NaN si illisible. */
export const toCents = (s: string) => {
  const v = s.replace(',', '.').replace('€', '').trim()
  return /^\d+(\.\d{0,2})?$/.test(v) ? Math.round(parseFloat(v) * 100) : NaN
}
export const fromCents = (c: number | null | undefined) => (c == null ? '' : (c / 100).toFixed(2).replace('.', ','))

export function errText(e: unknown, t: AdminText): string {
  const ae = e as ApiError
  if (adminBlock(ae)) return t.verifyText
  return ae?.status === 0 ? t.errNetwork : (ae?.message || t.errGeneric)
}

/** Liste paginée par l'API : première page à chaque changement de `key`, « Charger plus », mise à jour d'une ligne. */
export function usePaged<T>(load: (offset: number) => Promise<Page<T>>, key: string) {
  const { run, t } = useAdmin()
  const [items, setItems] = useState<T[] | null>(null)
  const [total, setTotal] = useState(0)
  const [next, setNext] = useState<number | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const gen = useRef(0)
  const loadRef = useRef(load)
  loadRef.current = load
  const fetchAt = useCallback(async (offset: number) => {
    const g = offset === 0 ? ++gen.current : gen.current
    setBusy(true); setErr('')
    try {
      const d = await run(() => loadRef.current(offset))
      if (g !== gen.current) return
      setItems(prev => (offset === 0 ? d.items : [...(prev || []), ...d.items]))
      setTotal(d.total); setNext(d.next_offset)
    } catch (e) {
      if (g === gen.current) setErr(errText(e, t))
    } finally {
      if (g === gen.current) setBusy(false)
    }
  }, [key, run, t]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { fetchAt(0) }, [fetchAt])
  const update = (match: (x: T) => boolean, patch: Partial<T>) =>
    setItems(prev => prev && prev.map(x => (match(x) ? { ...x, ...patch } : x)))
  return { items, total, next, busy, err, reload: () => fetchAt(0), more: () => { if (next != null) fetchAt(next) }, update }
}

export function Debounced({ value, onChange, placeholder }: { value: string; onChange: (v: string) => void; placeholder: string }) {
  const [q, setQ] = useState(value)
  useEffect(() => {
    const id = setTimeout(() => onChange(q.trim()), 300)
    return () => clearTimeout(id)
  }, [q]) // eslint-disable-line react-hooks/exhaustive-deps
  return <input className="search" type="search" value={q} onChange={e => setQ(e.target.value)} placeholder={placeholder} aria-label={placeholder} />
}

export function Chips<V extends string>({ value, options, onChange }: { value: V; options: [V, string][]; onChange: (v: V) => void }) {
  return (
    <div className="chips" role="group">
      {options.map(([v, label]) => (
        <button key={v} type="button" className="chip" aria-pressed={value === v} onClick={() => onChange(v)}>{label}</button>
      ))}
    </div>
  )
}

/** État d'une liste : chargement, erreur avec « Réessayer », vide, puis le contenu et « Charger plus ». */
export function ListState<T>({ list, empty, children }: { list: ReturnType<typeof usePaged<T>>; empty: string; children: (items: T[]) => React.ReactNode }) {
  const { t } = useAdmin()
  if (list.err && !list.items?.length) return <Retry text={list.err} onRetry={list.reload} />
  if (!list.items) return <p className="empty">{t.loading}</p>
  if (!list.items.length) return <p className="empty">{empty}</p>
  return (
    <>
      {list.err && <Retry text={list.err} onRetry={list.more} />}
      {children(list.items)}
      <div className="adm-more">
        <span>{t.shown(list.items.length, list.total)}</span>
        {list.next != null && <button type="button" className="btn ghost small" disabled={list.busy} onClick={list.more}>{list.busy ? t.loading : t.more}</button>}
      </div>
    </>
  )
}

export function Retry({ text, onRetry }: { text: string; onRetry: () => void }) {
  const { t } = useAdmin()
  return <div className="msg err" role="alert">{text} <button type="button" className="linkish" onClick={onRetry}>{t.retry}</button></div>
}

export function Stat({ label, value, sub }: { label: string; value: React.ReactNode; sub?: string }) {
  return <div className="adm-stat"><span>{label}</span><b>{value}</b>{sub && <small>{sub}</small>}</div>
}
