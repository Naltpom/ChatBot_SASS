import { useState, type FormEvent } from 'react'
import { patchSheet, type AdminSheet, type SheetVideo } from './api'
import { errText, useAdmin } from './shared'

const NETWORKS = [['instagram', 'Instagram'], ['youtube', 'YouTube'], ['tiktok', 'TikTok']] as const

/** Posts de la vidéo du morceau, ouverts par les icônes de la fiche dans l'app Ghost Hands. */
export function SheetVideos({ sheet, onSaved }: { sheet: AdminSheet; onSaved: (videos: SheetVideo[]) => void }) {
  const { t, run } = useAdmin()
  const start = Object.fromEntries(NETWORKS.map(([p]) => [p, sheet.videos.find(v => v.platform === p)?.url ?? '']))
  const [urls, setUrls] = useState<Record<string, string>>(start)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  const save = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true); setMsg(null)
    try {
      const r = await run(() => patchSheet(sheet.id, { videos: NETWORKS.map(([p]) => urls[p].trim()).filter(Boolean) }))
      onSaved(r.videos)
      setMsg({ ok: true, text: t.videosSaved })
    } catch (err) { setMsg({ ok: false, text: errText(err, t) }) } finally { setBusy(false) }
  }
  return (
    <form className="adm-owners" onSubmit={save}>
      <p className="muted">{t.videosHint}</p>
      {NETWORKS.map(([p, label]) => (
        <label key={p} className="adm-inline">
          <span>{label}</span>
          <input type="url" inputMode="url" value={urls[p]} placeholder="https://…" aria-label={label}
                 onChange={e => setUrls({ ...urls, [p]: e.target.value })} />
        </label>
      ))}
      <button type="submit" className="btn small" disabled={busy}>{t.save}</button>
      {msg && <div className={`msg ${msg.ok ? 'ok' : 'err'}`} role="status">{msg.text}</div>}
    </form>
  )
}
