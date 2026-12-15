import { useCallback, useEffect, useState } from 'react'
import { useI18n } from '../../i18n'
import { errText, Retry, useAdmin } from '../shared'
import { getDaily, getPickNotes, pickToday, putDailySettings, putVideos, unpick, type Daily as DailyData, type Pick, type Video } from './api'
import { socialText } from './text'

const PLATFORMS: [RegExp, string][] = [[/youtu/, 'youtube'], [/instagram/, 'instagram'], [/tiktok/, 'tiktok'], [/facebook|fb\.watch/, 'facebook']]
const platformOf = (url: string) => PLATFORMS.find(([re]) => re.test(url))?.[1] ?? 'other'

export default function Daily() {
  const { t, run, day } = useAdmin()
  const s = socialText(useI18n().lang)
  const [data, setData] = useState<DailyData | null>(null)
  const [failed, setFailed] = useState(false)
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)

  const load = useCallback(() => run(getDaily).then(d => { setData(d); setFailed(false) }, () => setFailed(true)), [run])
  useEffect(() => { void load() }, [load])

  const act = async (fn: () => Promise<unknown>, ok?: string) => {
    setMsg(null)
    try { await run(fn); await load(); if (ok) setMsg({ ok: true, text: ok }) }
    catch (e) { setMsg({ ok: false, text: errText(e, t) }) }
  }
  const download = (p: Pick) => act(async () => {
    const notes = await getPickNotes(p.day)
    const a = document.createElement('a')
    a.href = URL.createObjectURL(new Blob([JSON.stringify(notes, null, 1)], { type: 'application/json' }))
    a.download = `ghosthands-daily-${p.day}.json`
    a.click()
    setTimeout(() => URL.revokeObjectURL(a.href), 1000)
  })

  if (failed) return <Retry text={t.errGeneric} onRetry={load} />
  if (!data) return <p className="muted">{t.loading}</p>
  const today = data.picks.find(p => p.day === data.today)
  const conf = data.settings
  const rowProps = { s, day, act, download, today: data.today }
  return (
    <>
      <p className="muted">{s.dayHint}</p>
      <div className="adm-tools">
        <label><input type="checkbox" checked={conf.daily_auto}
          onChange={e => act(() => putDailySettings({ ...conf, daily_auto: e.target.checked }))} /> {s.dayAuto}</label>
        <label>{s.dayHour} <select value={conf.daily_hour} onChange={e => act(() => putDailySettings({ ...conf, daily_hour: Number(e.target.value) }))}>
          {Array.from({ length: 24 }, (_, h) => <option key={h} value={h}>{`${h} h`}</option>)}
        </select></label>
        {!conf.daily_auto && <span className="muted">{s.dayManual}</span>}
      </div>
      {msg && <div className={`msg ${msg.ok ? 'ok' : 'err'}`} role="status">{msg.text}</div>}
      <h2>{s.dayToday}</h2>
      {today ? <PickRow {...rowProps} p={today} /> : <p className="muted">{s.dayNone}</p>}
      {!today && (
        <>
          <h2>{s.dayCandidates}</h2>
          {data.candidates.length === 0 ? <p className="muted">{s.noCandidates}</p> : (
            <ul className="adm-list">
              {data.candidates.map(c => (
                <li key={c.id} className="adm-row adm-order">
                  <div><b>{c.title}</b><small className="adm-sub muted">{c.author ? `@${c.author.handle}` : c.credit_name}{c.piece ? ` · ${c.piece.title}` : ''}</small></div>
                  <div className="adm-facts"><span>{s.dayRecent(c.recent_votes)}</span></div>
                  <div className="adm-actions"><button type="button" className="btn small" onClick={() => act(() => pickToday(c.id))}>{s.dayPick}</button></div>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
      <h2>{s.dayHistory}</h2>
      <ul className="adm-list">{data.picks.filter(p => p !== today).map(p => <li key={p.day}><PickRow {...rowProps} p={p} /></li>)}</ul>
    </>
  )

}

interface RowProps {
  p: Pick
  s: ReturnType<typeof socialText>
  day: (iso: string) => string
  act: (fn: () => Promise<unknown>, ok?: string) => Promise<void>
  download: (p: Pick) => Promise<void>
  today: string
}

function PickRow({ p, s, day, act, download, today }: RowProps) {
  const [links, setLinks] = useState(p.videos.map(v => v.url).join('\n'))
  const videos = (): Video[] => links.split('\n').map(l => l.trim()).filter(Boolean).map(url => ({ platform: platformOf(url), url }))
  return (
    <div className="adm-row adm-order">
      <div><b>{day(p.day)}</b><small className="adm-sub muted">#{p.submission_id}{p.piece_slug ? ` · ${p.piece_slug}` : ''}{p.auto ? ` · ${s.dayAutoTag}` : ''}</small></div>
      <div className="adm-facts">
        <label>{s.dayVideos}<textarea rows={3} value={links} onChange={e => setLinks(e.target.value)} /></label>
      </div>
      <div className="adm-actions">
        <button type="button" className="btn small" onClick={() => act(() => putVideos(p.day, videos()), s.daySaved)}>{s.daySave}</button>
        <button type="button" className="btn ghost small" onClick={() => download(p)}>{s.dayNotes}</button>
        {p.day === today && <button type="button" className="btn ghost small" onClick={() => act(() => unpick(p.day))}>{s.dayUnpick}</button>}
      </div>
    </div>
  )
}
