import { createContext, useContext, useState, type DragEvent } from 'react'
import { slotOf, type NewsFiles, type NewsSlot, type NewsSlots } from '../../../core/socle/news-draft.ts'
import type { NewsFile } from '../../../core/socle/news.ts'
import { t } from '../../../lib/i18n'
import { Icon } from '../../../ui/ui'
import { errorText } from '../shared'
import { uploadNewsFile } from '../api'

export type Lang = 'fr' | 'en'
/** Prévient l'éditeur d'un envoi qui commence (1) ou se termine (-1) : enregistrer pendant ce temps perdrait le fichier. */
export const UploadCount = createContext<(delta: 1 | -1) => void>(() => {})
interface SlotProps { label: string; hint: string; file: NewsFile | undefined; onFile: (f: NewsFile | null) => void }

function Slot({ label, hint, file, onFile }: SlotProps) {
  const [sent, setSent] = useState<number | null>(null)
  const [err, setErr] = useState('')
  const [over, setOver] = useState(false)
  const count = useContext(UploadCount)
  const send = async (picked: File | undefined) => {
    if (!picked || sent !== null) return
    setErr(''); setSent(0); count(1)
    try { onFile(await uploadNewsFile(picked, setSent)) } catch (e) { setErr(errorText(e)) }
    setSent(null); count(-1)
  }
  const drop = (e: DragEvent) => { e.preventDefault(); setOver(false); send(e.dataTransfer.files[0]) }
  return (
    <div className={`adm-slot${over ? ' is-over' : ''}`} role="group" aria-label={label} onDrop={drop}
         onDragOver={e => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)}>
      <strong>{label}</strong>
      {file ? <>
        <img src={file.poster ?? file.url} width={file.width} height={file.height} alt="" loading="lazy" />
        <span className="muted ellipsis" title={file.filename}>{file.width} × {file.height} · {file.filename}</span>
      </> : <span className="muted">{hint}</span>}
      {sent !== null && <progress value={sent} aria-label={t('Envoi du fichier')} />}
      {sent === 1 && <span className="muted" role="status">{t('Préparation du fichier…')}</span>}
      {err && <span className="field-err" role="alert">{err}</span>}
      <span className="row-nw" style={{ gap: 6, marginTop: 'auto' }}>
        <label className="btn btn-sm">
          <Icon name="upload" size={16} />{file ? t('Remplacer') : t('Choisir')}
          <input type="file" className="sr-only" accept="image/png,image/jpeg,image/webp,image/gif,video/mp4,video/quicktime,video/webm" disabled={sent !== null}
                 onChange={e => { send(e.target.files?.[0]); e.target.value = '' }} />
        </label>
        {file && <button type="button" className="btn btn-sm btn-ghost" onClick={() => onFile(null)}>{t('Retirer')}</button>}
      </span>
    </div>
  )
}

/** Le même média en horizontal (site) et en vertical (app), dans la langue affichée. */
export function MediaSlots({ slots, lang, files, onChange }: {
  slots: NewsSlots; lang: Lang; files: NewsFiles
  onChange: (slot: NewsSlot, file: NewsFile | null) => void
}) {
  const one = (format: 'web' | 'app', label: string) => {
    const slot = slotOf(format, lang)
    const hint = lang === 'en' ? t('Vide : la version française s’affiche.') : t('Vide : l’autre format s’affiche.')
    return <Slot key={slot} label={label} hint={hint} file={files[slots[slot] ?? 0]} onFile={f => onChange(slot, f)} />
  }
  return <div className="adm-slots">{one('web', t('Site (horizontal)'))}{one('app', t('App (vertical)'))}</div>
}
