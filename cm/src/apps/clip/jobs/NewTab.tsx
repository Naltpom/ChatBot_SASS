// Clip Maker → Nouveau : champ « lien ou sujet » en tête, choix de la source (YouTube, Twitch, Fichier) gardé sur
// l'appareil, puis la source choisie ; sur ordinateur, panneau de gauche et résultats à droite. Invité à sa limite :
// les gestes qui lancent un projet sont désactivés et la raison est affichée en tête.
import { useEffect, useRef, useState } from 'react'
import { getTwitchAccounts } from '../../../lib/api.ts'
import { Empty, Icon, Msg, Skeleton } from '../../../ui/ui'
import { t } from '../../../lib/i18n'
import { looksLikeUrl } from '../../../core/apps/clip/jobs/clip.ts'
import { parseCurrent, parseFilters, type Current, type Filters } from '../../../core/apps/clip/jobs/clip-jobs.ts'
import { canLaunch, canUseSource, quotaLines, type ClipRights } from '../../../core/apps/clip/jobs/clip-access.ts'
import { NEW_SOURCE_KEY, NEW_SOURCE_LABEL, newSourceView, newSources, type NewSource, type NewSourceView } from '../../../core/apps/clip/jobs/clip-home.ts'
import type { TwitchAccounts } from '../../../core/socle/twitch.ts'
import type { LaunchSettings } from '../api'
import { SourceLogo, store, stored } from './home-parts'
import { StartSheet, type Pick } from './StartSheet'
import TwitchPanel from './Twitch'
import { twitchErrorText } from './TwitchLaunch'
import YouTubePanel from './YouTube'

const FILTERS_KEY = 'pc.filters'
const CURRENT_KEY = 'pc.current'

/** Chaînes Twitch de la personne ; `enabled: false` (Twitch pas configuré) retire la tuile. */
function useTwitchAccounts() {
  const [data, setData] = useState<TwitchAccounts | null>(null)
  const [err, setErr] = useState('')
  useEffect(() => { getTwitchAccounts().then(d => { setData(d); setErr('') }).catch(e => setErr(twitchErrorText(e))) }, [])
  return { data, err }
}

export default function NewTab({ settings, rights }: { settings: LaunchSettings | null; rights: ClipRights }) {
  const [pick, setPick] = useState<Pick | null>(null)
  const fileInput = useRef<HTMLInputElement>(null)
  const twitch = useTwitchAccounts()
  const search = canUseSource(rights, 'search')
  const sources = newSources({ search, twitch: twitch.data?.enabled !== false })
  const [storedView, setStoredView] = useState(() => stored(NEW_SOURCE_KEY))
  const view = newSourceView(storedView, sources)
  const [current, setCurrent] = useState<Current>(() => parseCurrent(stored(CURRENT_KEY)))
  const [filters, setFilters] = useState<Filters>(() => parseFilters(stored(FILTERS_KEY)))
  useEffect(() => { store(CURRENT_KEY, JSON.stringify(current)) }, [current])
  useEffect(() => { store(FILTERS_KEY, JSON.stringify(filters)) }, [filters])
  const blocked = !!settings && !canLaunch(settings.quota)

  const choose = (s: NewSource) => {
    if (s === 'file') { fileInput.current?.click(); return }
    setStoredView(s); store(NEW_SOURCE_KEY, s)
  }
  const onSearch = (text: string) => {
    if (looksLikeUrl(text)) { setPick({ kind: 'url', url: text }); return }
    setCurrent({ q: text }); choose('youtube')
  }
  const setFilter = <K extends keyof Filters>(k: K, v: Filters[K]) => setFilters(prev => ({ ...prev, [k]: v }))

  if (!settings) return <div className="pc-new"><div className="pc-new-side"><Skeleton h={160} /></div></div>
  const side = (
    <>
      <QuotaCard settings={settings} />
      {search && <LinkForm key={'q' in current ? current.q : ''} blocked={blocked} initial={'q' in current ? current.q : ''} onSubmit={onSearch} />}
      <SourceTiles sources={sources} view={view} blocked={blocked} onChoose={choose} />
      <input ref={fileInput} type="file" accept="video/*" hidden onChange={e => { const file = e.target.files?.[0]; if (file) setPick({ kind: 'file', file }); e.target.value = '' }} />
    </>
  )
  return (
    <div className="pc-new" data-view={view ?? 'file'}>
      {view === 'youtube' && (
        <YouTubePanel side={side} current={current} onCurrent={setCurrent} filters={filters} setFilter={setFilter} blocked={blocked} onPick={setPick} />
      )}
      {view === 'twitch' && (
        <>
          <aside className="pc-new-side">{side}</aside>
          <div className="pc-new-main"><TwitchPanel data={twitch.data} loadErr={twitch.err} settings={settings} blocked={blocked} /></div>
        </>
      )}
      {view === null && (
        <>
          <aside className="pc-new-side">{side}</aside>
          <div className="pc-new-main">
            <Empty title={t('Importer une vidéo')} icon="upload">
              <p>{t('Une vidéo de votre téléphone ou de votre ordinateur : Clip Maker en tire les meilleurs moments, en clips verticaux sous-titrés.')}</p>
              <button type="button" className="btn btn-primary" disabled={blocked} onClick={() => fileInput.current?.click()}><Icon name="upload" />{t('Choisir un fichier')}</button>
            </Empty>
          </div>
        </>
      )}
      {pick && <StartSheet pick={pick} onClose={() => setPick(null)} />}
    </div>
  )
}

/** Limites du jour d'un invité : ce qui reste, ou ce qui bloque, dès l'ouverture. */
function QuotaCard({ settings }: { settings: LaunchSettings }) {
  const lines = quotaLines(settings.quota)
  if (!lines.length) return null
  const quiet = lines.filter(l => l.tone === 'muted')
  return (
    <div className="col" style={{ gap: 8 }}>
      {lines.filter(l => l.tone !== 'muted').map(l => (
        <Msg key={l.text} kind={l.tone === 'danger' ? 'err' : 'info'}>
          {t(l.text, l.vars)}{l.tone === 'danger' && <><br /><span className="small">{t('Vous pouvez encore parcourir les vidéos ; le lancement reprend demain.')}</span></>}
        </Msg>
      ))}
      {quiet.length > 0 && <p className="pc-quota small"><Icon name="info" size={16} />{quiet.map(l => t(l.text, l.vars)).join(' · ')}</p>}
    </div>
  )
}

function LinkForm({ blocked, initial, onSubmit }: { blocked: boolean; initial: string; onSubmit: (text: string) => void }) {
  const [q, setQ] = useState(initial)
  const text = q.trim()
  const isUrl = looksLikeUrl(text)
  return (
    <form className="pc-link-form" role="search" onSubmit={e => { e.preventDefault(); if (text && !(isUrl && blocked)) onSubmit(text) }}>
      <label htmlFor="pc-link" className="pc-link-label">{t('Lien d’une vidéo ou sujet à chercher')}</label>
      <div className="pc-link-row">
        <input id="pc-link" className="input" type="search" enterKeyHint={isUrl ? 'go' : 'search'} autoComplete="off"
               placeholder={t('https://… ou « podcast business »')} value={q} onChange={e => setQ(e.target.value)} />
        <button className="btn btn-primary" type="submit" disabled={!text || (isUrl && blocked)}>{isUrl ? t('Ouvrir') : t('Chercher')}</button>
      </div>
      <span className="tiny muted">{t('Un lien s’ouvre tout de suite ; un mot lance une recherche YouTube.')}</span>
    </form>
  )
}

function SourceTiles({ sources, view, blocked, onChoose }: { sources: NewSource[]; view: NewSourceView | null; blocked: boolean; onChoose: (s: NewSource) => void }) {
  return (
    <div className="pc-tiles" role="group" aria-label={t('Source de la vidéo')}>
      {sources.map(s => (
        <button key={s} type="button" className={`pc-tile pc-tile-${s}`} aria-pressed={s === 'file' ? undefined : view === s}
                disabled={s === 'file' && blocked} onClick={() => onChoose(s)}>
          <SourceLogo source={s} size={22} />{t(NEW_SOURCE_LABEL[s])}
        </button>
      ))}
    </div>
  )
}
