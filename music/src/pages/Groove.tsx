// Composition partagée depuis l'app (music.chapote.fr/g/:token) : la grille, l'écoute, et l'ouverture dans l'app.
import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { call } from '../api'
import { Center } from '../components/ui'
import { GrooveGrid, type GridShape } from '../components/Groove'
import { playGrid } from '../drumSynth'
import { useI18n, type Lang } from '../i18n'

interface Shared extends GridShape { title: string; token: string }

const TEXT: Record<Lang, { kicker: string; meta: (bpm: number, sig: string, bars: number) => string; play: string; stop: string
  open: string; get: string; hint: string; gone: string; grid: (t: string) => string }> = {
  en: { kicker: 'Drum groove made in Ghost Hands', meta: (b, s, n) => `${b} BPM · ${s} · ${n} bar${n > 1 ? 's' : ''}`, play: 'Listen',
    stop: 'Stop', open: 'Open in the app', get: 'Get the app', hint: 'Practice it limb by limb in the Ghost Hands app, or remix it with Creator.',
    gone: 'This groove is no longer shared.', grid: t => `Drum grid of ${t}` },
  fr: { kicker: 'Groove de batterie créé dans Ghost Hands', meta: (b, s, n) => `${b} BPM · ${s} · ${n} mesure${n > 1 ? 's' : ''}`, play: 'Écouter',
    stop: 'Arrêter', open: 'Ouvrir dans l’app', get: 'Obtenir l’app', hint: 'Travaillez-le membre par membre dans l’app Ghost Hands, ou remixez-le avec Créateur.',
    gone: 'Ce groove n’est plus partagé.', grid: t => `Grille de batterie de ${t}` },
  es: { kicker: 'Groove de batería creado en Ghost Hands', meta: (b, s, n) => `${b} BPM · ${s} · ${n} compás${n > 1 ? 'es' : ''}`, play: 'Escuchar',
    stop: 'Parar', open: 'Abrir en la app', get: 'Obtener la app', hint: 'Practícalo extremidad por extremidad en la app Ghost Hands, o remíxalo con Creador.',
    gone: 'Este groove ya no se comparte.', grid: t => `Rejilla de batería de ${t}` },
  ru: { kicker: 'Барабанный грув из Ghost Hands', meta: (b, s, n) => `${b} BPM · ${s} · тактов: ${n}`, play: 'Слушать',
    stop: 'Стоп', open: 'Открыть в приложении', get: 'Скачать приложение', hint: 'Разучите его по конечностям в приложении Ghost Hands или сделайте ремикс с подпиской Создатель.',
    gone: 'Этот грув больше не доступен.', grid: t => `Барабанная сетка: ${t}` },
}

export default function GroovePage() {
  const { token = '' } = useParams()
  const { lang, t: base } = useI18n()
  const t = TEXT[lang]
  const [g, setG] = useState<Shared | null>(null)
  const [gone, setGone] = useState(false)
  const [playing, setPlaying] = useState(false)
  const stop = useRef<(() => void) | null>(null)

  useEffect(() => {
    const meta = document.createElement('meta')
    meta.name = 'robots'
    meta.content = 'noindex'
    document.head.appendChild(meta)
    call<Shared>(`/api/music/app/shared/${encodeURIComponent(token)}`).then(d => { setG(d); document.title = `${d.title} · Ghost Hands` }, () => setGone(true))
    return () => { meta.remove(); stop.current?.() }
  }, [token])

  if (gone) return <Center><p>{t.gone}</p><Link to="/shop">{base.backHome}</Link></Center>
  if (!g) return <Center>{base.loading}</Center>

  const toggle = () => {
    if (playing) { stop.current?.(); stop.current = null; setPlaying(false); return }
    setPlaying(true)
    stop.current = playGrid(g, () => { setPlaying(false); stop.current = null })
  }

  return (
    <main className="groove-page">
      <p className="eyebrow">{t.kicker}</p>
      <h1>{g.title}</h1>
      <p className="muted">{t.meta(g.bpm, `${g.beats_per_bar}/4`, g.bars)}</p>
      <GrooveGrid g={g} label={t.grid(g.title)} />
      <button type="button" className="btn" aria-pressed={playing} onClick={toggle}>{playing ? t.stop : t.play}</button>
      <p className="muted">{t.hint}</p>
      <div className="groove-actions">
        <a className="btn ghost" href={`ghosthands://shared/${encodeURIComponent(g.token)}`}>{t.open}</a>
        <Link className="btn ghost" to="/beta">{t.get}</Link>
      </div>
    </main>
  )
}
