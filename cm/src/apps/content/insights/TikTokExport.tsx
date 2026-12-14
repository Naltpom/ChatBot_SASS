// Exports TikTok Studio : import des fichiers (tant que l'API TikTok ne donne pas les statistiques) et entonnoir
// vues → visites du profil → nouveaux abonnés, que l'API ne donne pas du tout.
import { useMemo, useState } from 'react'
import { importTikTokExport, type ExportImport, type Funnel } from '../api'
import { num, pct, short } from '../../../lib/format'
import { locale, t } from '../../../lib/i18n'
import { useSession } from '../../../lib/session'
import { Icon, Msg, Sheet } from '../../../ui/ui'

const day = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString(locale(), { day: 'numeric', month: 'short', year: 'numeric' })
const ratio = (a: number | null, b: number | null) => (a != null && b ? a / b : null)
const perThousand = (a: number | null, b: number | null) => {
  const r = ratio(a, b)
  return r == null ? '—' : (r * 1000).toLocaleString(locale(), { maximumFractionDigits: 1 })
}

/** Comptes TikTok où je peux importer (rôle « modifier » ou plus). Les exports de TikTok Studio sont propres à
 *  TikTok (son API ne donne pas ces chiffres ; route /accounts/tiktok/{id}/export) : pas une liste de plateformes. */
export function useImportableTikTok() {
  const { accounts, roleOf } = useSession()
  return useMemo(() => accounts.filter(a => a.platform === 'tiktok' && roleOf('tiktok', a.id) !== 'viewer'), [accounts, roleOf])
}

export function ExportSheet({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const tiktok = useImportableTikTok()
  const { orgOf } = useSession()
  const [accountId, setAccountId] = useState<number | null>(tiktok[0]?.id ?? null)
  const [files, setFiles] = useState<File[]>([])
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [done, setDone] = useState<ExportImport | null>(null)

  const send = async () => {
    if (accountId == null || !files.length) return
    setBusy(true); setErr('')
    try {
      setDone(await importTikTokExport(orgOf('tiktok', accountId), accountId, files))
      setFiles([])
      onDone()
    } catch (e) {
      setErr((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Sheet title={t('Importer un export TikTok Studio')} onClose={onClose} labelledBy="export-title">
      <div className="col" style={{ gap: 14, width: '100%' }}>
        <p className="small" style={{ margin: 0 }}>
          {t('Tant que TikTok ne donne pas les statistiques du compte à Chapote, déposez ici les exports de TikTok Studio : les chiffres s’affichent dans Stats, puis ceux de l’API les remplacent dès qu’elle les donne.')}
        </p>
        <ol className="small" style={{ margin: 0, paddingLeft: 18 }}>
          <li>{t('Sur un ordinateur, ouvrez TikTok Studio, puis Statistiques.')}</li>
          <li>{t('Dans chaque onglet (Vue d’ensemble, Contenu, Spectateurs, Abonnés), choisissez la période la plus longue, puis « Télécharger les données ».')}</li>
          <li>{t('Déposez les fichiers .zip tels quels (ou les .xlsx / .csv qu’ils contiennent), tous à la fois.')}</li>
        </ol>
        {tiktok.length === 0 && <Msg kind="err">{t('Aucun compte TikTok où vous pouvez importer des chiffres.')}</Msg>}
        {tiktok.length > 1 && (
          <label className="field">{t('Compte TikTok')}
            <select className="select" value={accountId ?? ''} onChange={e => setAccountId(Number(e.target.value))} disabled={busy}>
              {tiktok.map(a => <option key={a.id} value={a.id}>{a.name || t('Compte TikTok')}</option>)}
            </select>
          </label>
        )}
        {tiktok.length === 1 && <p className="small strong" style={{ margin: 0 }}>{tiktok[0].name}</p>}
        <label className="field">{t('Fichiers de TikTok Studio')}
          <input type="file" multiple accept=".zip,.xlsx,.csv,application/zip,text/csv" disabled={busy || !tiktok.length}
                 onChange={e => { setFiles(Array.from(e.target.files || [])); setDone(null); setErr('') }} />
          <span className="field-hint">{files.length ? files.map(f => f.name).join(', ') : t('Overview, Content, Viewers, Followers : .zip, .xlsx ou .csv.')}</span>
        </label>
        {err && <Msg kind="err">{err}</Msg>}
        {done && (
          <Msg kind="ok">
            {t('{n} jours importés', { n: done.days })}{done.first_day && done.last_day ? ` (${day(done.first_day)} → ${day(done.last_day)})` : ''}
            {done.videos ? ` · ${t('{n} vidéo(s)', { n: done.videos })}` : ''}
            {done.videos_kept ? ` · ${t('{n} vidéo(s) gardée(s) avec les chiffres de l’API', { n: done.videos_kept })}` : ''}.
            {' '}{t('Lu : {list}.', { list: done.sheets.map(s => t(s.label)).join(', ') })}
            {done.ignored.length ? ` ${t('Ignoré : {list}.', { list: done.ignored.join(', ') })}` : ''}
          </Msg>
        )}
        <div className="row" style={{ gap: 8, justifyContent: 'flex-end' }}>
          <button type="button" className="btn btn-ghost" onClick={onClose}>{done ? t('Fermer') : t('Annuler')}</button>
          <button type="button" className="btn btn-primary" disabled={busy || accountId == null || !files.length} onClick={send}>
            <Icon name="upload" size={16} />{busy ? t('Import…') : t('Importer')}
          </button>
        </div>
      </div>
    </Sheet>
  )
}

/** Vues → visites du profil → nouveaux abonnés, sur les jours importés de la période. */
export function FunnelCard({ data, onImport }: { data: Funnel; onImport: (() => void) | null }) {
  const f = data.totals
  if (!f) {
    if (!onImport) return null
    return (
      <section className="card col" aria-labelledby="t-funnel">
        <div className="card-head">
          <h2 id="t-funnel">{t('Vues → profil → abonnés')}</h2>
          <button type="button" className="btn btn-sm" onClick={onImport}><Icon name="upload" size={16} />{t('Importer un export TikTok')}</button>
        </div>
        <p className="muted small" style={{ margin: 0 }}>{t('L’API TikTok ne donne ni les visites du profil ni les spectateurs. Importez les exports de TikTok Studio pour voir où se perdent les abonnements.')}</p>
      </section>
    )
  }
  const profile = ratio(f.profile_views, f.views)
  const follow = ratio(f.followers_gained, f.profile_views)
  const back = ratio(f.returning_viewers, f.viewers)
  const first = data.accounts.map(a => a.first_day).sort()[0]
  const last = data.accounts.map(a => a.last_day).sort().at(-1)
  const steps: [string, number | null, string][] = [
    [t('Vues'), f.views, data.series.length > 1 ? t('sur {n} jours d’activité', { n: data.series.length }) : t('sur {n} jour d’activité', { n: data.series.length })],
    [t('Visites du profil'), f.profile_views, t('{n} pour 1 000 vues', { n: perThousand(f.profile_views, f.views) })],
    [t('Nouveaux abonnés'), f.followers_gained, t('{p} des visites · {n} pour 1 000 vues', { p: pct(follow), n: perThousand(f.followers_gained, f.views) })],
  ]
  return (
    <section className="card col" aria-labelledby="t-funnel">
      <div className="card-head">
        <h2 id="t-funnel">{t('Vues → profil → abonnés')}</h2>
        {onImport && <button type="button" className="btn btn-sm" onClick={onImport}><Icon name="upload" size={16} />{t('Importer un export TikTok')}</button>}
      </div>
      <div className="kpis" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))' }}>
        {steps.map(([label, value, sub], i) => (
          <div key={label} className="kpi">
            <div className="kpi-label">{i > 0 && <span aria-hidden="true">→ </span>}{label}</div>
            <div className="kpi-value">{short(value)}</div>
            <div className="kpi-sub">{sub}</div>
          </div>
        ))}
        <div className="kpi">
          <div className="kpi-label">{t('Spectateurs qui reviennent')}</div>
          <div className="kpi-value">{pct(back)}</div>
          <div className="kpi-sub">{t('{n} sur la période', { n: short(f.returning_viewers) })}</div>
        </div>
      </div>
      {profile != null && (
        <p className="small" style={{ margin: 0 }}>
          {profile < 0.01
            ? t('Moins de 1 % des vues mènent au profil : c’est là que se perdent la plupart des abonnements. Donnez une raison d’aller voir le compte pendant la vidéo (série, « partie 2 sur le profil », signature reconnaissable).')
            : t('{p} des vues mènent au profil.', { p: pct(profile) })}
          {follow != null && follow < 0.1 ? ` ${t('Peu de visiteurs s’abonnent : soignez la bio et épinglez des vidéos du même genre que celles qui marchent.')}` : ''}
        </p>
      )}
      <p className="tiny muted" style={{ margin: 0 }}>
        {t('D’après les exports TikTok Studio importés')}{first && last ? ` (${day(first)} → ${day(last)})` : ''}
        {data.accounts.length > 1 ? ` · ${t('{n} comptes', { n: data.accounts.length })}` : data.accounts[0]?.name ? ` · ${data.accounts[0].name}` : ''}
        {' · '}{t('{n} j’aime, {c} commentaires, {s} partages', { n: num(f.likes), c: num(f.comments), s: num(f.shares) })}.
      </p>
    </section>
  )
}
