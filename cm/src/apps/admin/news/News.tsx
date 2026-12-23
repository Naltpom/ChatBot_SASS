// Administration → Nouveautés (/admin/nouveautes) : ce que les utilisateurs lisent dans « Quoi de neuf » (site,
// app ou les deux). Une nouveauté est un brouillon tant qu'elle n'est pas publiée ; publiée avec une date future,
// elle apparaît à cette date. Rédaction en pleine page (/admin/nouveautes/nouvelle, /admin/nouveautes/:id) avec
// l'aperçu tel que le lira l'utilisateur. Pastilles d'état à partir de 2 nouveautés, recherche à partir de 8.
import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { type AdminNews } from '../../../lib/admin-public-api'
import { getAdminNews } from '../api'
import { SearchBox } from '../../../ui/list'
import { Empty, Icon, Msg, Skeleton } from '../../../ui/ui'
import { locale, t } from '../../../lib/i18n'
import { newsDay } from '../../espace/news'
import { useSaved } from '../../espace/settings'
import { AdminHead, Pill, errorText, useAdmin } from '../shared'
import { NewsEditor } from './NewsEditor'
import { LIST, PLATFORM_LABEL, STATE_LABEL, STATE_TONE, STATES, type State } from './labels'

const FILTER_LABEL: Record<State, string> = { draft: 'Brouillons', scheduled: 'Programmées', published: 'Publiées' }
const FILTER_FROM = 2
const SEARCH_FROM = 8
/** Texte d'aperçu d'une ligne : le Markdown sans ses signes. */
const plain = (md: string) => md.replaceAll(/[#*_`>]+/g, '').replaceAll(/\[([^\]]*)\]\([^)]*\)/g, '$1').replaceAll(/^\s*-\s+/gm, '').replaceAll(/\s+/g, ' ').trim()

export default function AdminNewsPage() {
  const run = useAdmin()
  const nav = useNavigate()
  const { id } = useParams()
  const [items, setItems] = useState<AdminNews[] | null>(null)
  const [err, setErr] = useState('')
  const [state, setState] = useState<State | ''>('')
  const [q, setQ] = useState('')
  const [ok, saved] = useSaved()
  useEffect(() => { run(getAdminNews).then(setItems).catch(e => setErr(errorText(e))) }, [run])
  const counts = useMemo(() => {
    const c: Record<State, number> = { draft: 0, scheduled: 0, published: 0 }
    for (const x of items || []) c[x.state]++
    return c
  }, [items])
  const onSaved = useCallback((n: AdminNews | null, removed?: number) => {
    setItems(list => {
      const rest = (list || []).filter(x => x.id !== (n?.id ?? removed))
      return n ? [...rest, n].sort((a, b) => b.date.localeCompare(a.date) || b.id - a.id) : rest
    })
    ok()
    nav(LIST)
  }, [nav, ok])

  if (id) {
    const item = id === 'nouvelle' ? null : items?.find(x => String(x.id) === id)
    if (id !== 'nouvelle' && !items) return err ? <Msg kind="err">{err}</Msg> : <div className="adm-page"><Skeleton h={48} style={{ maxWidth: 320 }} /><Skeleton h={420} /></div>
    if (item === undefined) return <Empty title={t('Nouveauté introuvable')} icon="star"><Link to={LIST}>{t('Retour aux nouveautés')}</Link></Empty>
    return <NewsEditor key={id} item={item} onSaved={onSaved} />
  }

  const needle = q.trim().toLowerCase()
  const shown = (items || []).filter(x => (!state || x.state === state) && (!needle || `${x.title} ${x.body}`.toLowerCase().includes(needle)))
  const total = items?.length ?? 0
  return (
    <>
      <AdminHead title={t('Nouveautés')} action={items && total > 0 && (
        <Link to={`${LIST}/nouvelle`} className="btn btn-primary"><Icon name="plus" />{t('Ajouter une nouveauté')}</Link>
      )}>{t('Ce que les utilisateurs lisent dans « Quoi de neuf », sur le site et dans l’app.')}</AdminHead>
      {err && <Msg kind="err">{err}</Msg>}
      {!items && !err && <Skeleton h={88} n={3} />}
      {items && total === 0 && (
        <Empty title={t('Aucune nouveauté')} icon="star">
          <p style={{ margin: '0 0 12px' }}>{t('Annoncez ce qui change pour les utilisateurs : ils le verront dans « Quoi de neuf », avec une pastille tant qu’ils ne l’ont pas lu.')}</p>
          <Link to={`${LIST}/nouvelle`} className="btn btn-primary"><Icon name="plus" />{t('Ajouter une nouveauté')}</Link>
        </Empty>
      )}
      {(total >= FILTER_FROM || total >= SEARCH_FROM) && (
        <div className="adm-toolbar">
          {total >= FILTER_FROM && (
            <div className="chips" role="group" aria-label={t('Filtrer par état')}>
              <button type="button" className="chip" aria-pressed={!state} onClick={() => setState('')}>{t('Toutes')} <span className="fchip-n">{total}</span></button>
              {STATES.filter(s => counts[s]).map(s => (
                <button key={s} type="button" className="chip" aria-pressed={state === s} onClick={() => setState(state === s ? '' : s)}>
                  {t(FILTER_LABEL[s])} <span className="fchip-n">{counts[s]}</span>
                </button>
              ))}
            </div>
          )}
          {total >= SEARCH_FROM && <div className="adm-toolbar-search"><SearchBox value={q} onChange={setQ} label={t('Chercher une nouveauté')} placeholder={t('Chercher une nouveauté')} /></div>}
        </div>
      )}
      {items && total > 0 && (
        <div className="adm-news-list">
          {shown.map(x => (
            <Link key={x.id} to={`${LIST}/${x.id}`} className={`card adm-news-item state-${x.state}`}>
              <span className="adm-news-date" aria-hidden="true">
                <b>{new Date(x.date).toLocaleDateString(locale(), { day: 'numeric' })}</b>
                <span>{new Date(x.date).toLocaleDateString(locale(), { month: 'short' })}</span>
              </span>
              <span className="adm-news-main">
                <span className="row-nw" style={{ gap: 8, flexWrap: 'wrap' }}>
                  <Pill tone={STATE_TONE[x.state]} dot>{t(STATE_LABEL[x.state])}</Pill>
                  <span className="tiny muted">{newsDay(x.date)} · {t(PLATFORM_LABEL[x.platform])}{x.title_en ? ' · FR + EN' : ''}</span>
                </span>
                <span className="adm-news-title">{x.title}</span>
                <span className="small muted clamp2">{x.lead || plain(x.body)}</span>
              </span>
              <Icon name="right" size={16} />
            </Link>
          ))}
          {!shown.length && <p className="small muted">{t('Aucune nouveauté ne correspond.')}</p>}
        </div>
      )}
      {saved}
    </>
  )
}
