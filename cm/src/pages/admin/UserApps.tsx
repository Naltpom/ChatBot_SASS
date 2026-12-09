// Administration → profil d'une personne, onglet « Apps et fonctionnalités » : un tableau, une ligne de groupe par app
// (accès Activer / Refuser), puis ses fonctionnalités en Activée / Par défaut / Désactivée avec leur état effectif, leur
// source et la note d'une exception. Les natures et les réseaux se règlent dans l'onglet Réseaux.
// API : PUT /api/cm/admin/users/{id}/features/{key} (api/src/routers/cm_admin.py).
import { useState } from 'react'
import { setUserFeature, type ProfileApp, type ProfileFeature } from '../../api/admin'
import { Msg } from '../../components/ui'
import { getLang, t } from '../../i18n'
import { isNetworkFeatureKey } from '../../core/network-admin.ts'
import { errorText, useAdmin } from './shared'
import { APP_LABEL, choiceOf, enabledOf, featureLabel, sourceText, type Choice } from './users-logic'

const COLS = 5
const CHOICES: [Choice, string][] = [['on', 'Activée'], ['default', 'Par défaut'], ['off', 'Désactivée']]
const src = (f: ProfileFeature) => { const [text, vars] = sourceText(f); return t(text, vars) }

export function UserApps({ userId, apps, onDone }: { userId: number; apps: ProfileApp[]; onDone: () => Promise<void> }) {
  return (
    <div className="adm-pf-scroll card card-flush">
      <table className="adm-pf-table adm-pf-apps-table">
        <caption className="sr-only">{t('Apps et fonctionnalités')}</caption>
        <thead>
          <tr>
            <th scope="col">{t('Fonctionnalité')}</th><th scope="col">{t('Réglage')}</th><th scope="col">{t('Effectif')}</th>
            <th scope="col">{t('Source')}</th><th scope="col">{t('Note')}</th>
          </tr>
        </thead>
        {apps.map(a => <AppRows key={a.app} userId={userId} app={a} onDone={onDone} />)}
      </table>
    </div>
  )
}

/** Lignes d'une app : son accès, puis ses fonctionnalités si elle est ouverte. */
function AppRows({ userId, app, onDone }: { userId: number; app: ProfileApp; onDone: () => Promise<void> }) {
  const run = useAdmin()
  const [busy, setBusy] = useState<string | null>(null)
  const [err, setErr] = useState('')
  const name = t(APP_LABEL[app.app])
  const access = app.access
  const on = access ? access.on : true
  const features = app.features.filter(f => !isNetworkFeatureKey(f.key))
  const hidden = features.filter(f => f.override != null).length

  const put = async (key: string, enabled: boolean | null, note?: string | null) => {
    setBusy(key); setErr('')
    try { await run(() => setUserFeature(userId, key, enabled, note)); await onDone() }
    catch (e) { setErr(errorText(e)) } finally { setBusy(null) }
  }

  return (
    <tbody>
      <tr className="adm-pf-group" aria-busy={(access && busy === access.key) || undefined}>
        <th scope="rowgroup">{name}</th>
        <td>
          {access ? (
            <div className="adm-seg" role="group" aria-label={t('Accès à {app}', { app: name })}>
              <button type="button" aria-pressed={on} disabled={!!busy} onClick={() => { if (!on) put(access.key, true) }}>{t('Activer')}</button>
              <button type="button" className="deny" aria-pressed={!on} disabled={!!busy} onClick={() => { if (on) put(access.key, false) }}>{t('Refuser')}</button>
            </div>
          ) : <span className="muted">—</span>}
        </td>
        <td><State on={on} label={on ? 'Activée' : 'Refusée'} /></td>
        <td className="adm-pf-src">
          {access ? src(access) : '—'}
          {access?.override != null && (
            <button type="button" className="adm-link small" disabled={!!busy} onClick={() => put(access.key, null)}>{t('Revenir au réglage par défaut')}</button>
          )}
        </td>
        <td />
      </tr>
      {err && <tr><td colSpan={COLS}><Msg kind="err">{err}</Msg></td></tr>}
      {on ? (
        <>
          {app.app === 'content' && (
            <tr>
              <th scope="row">{t('Vidéo')}</th><td className="muted">{t('Toujours permise')}</td><td><State on label="Activée" /></td>
              <td className="adm-pf-src muted">—</td><td />
            </tr>
          )}
          {features.map(f => (
            <FeatureRow key={f.key} f={f} busy={busy === f.key} disabled={!!busy}
                        onPick={c => { if (c !== choiceOf(f)) put(f.key, enabledOf(c)) }}
                        onNote={note => { if (f.override != null && (f.note || '') !== note.trim()) put(f.key, f.override, note.trim() || null) }} />
          ))}
        </>
      ) : (
        <tr>
          <td colSpan={COLS} className="small muted adm-pf-off">
            {t('App refusée : ses fonctionnalités sont masquées et refusées par l’API.')}
            {hidden > 0 && ` ${hidden > 1 ? t('{n} exceptions masquées', { n: hidden }) : t('1 exception masquée')}`}
          </td>
        </tr>
      )}
    </tbody>
  )
}

function State({ on, label }: { on: boolean; label: string }) {
  return <span className={`adm-pf-state${on ? ' on' : ''}`}>{t(label)}</span>
}

function FeatureRow({ f, busy, disabled, onPick, onNote }: {
  f: ProfileFeature; busy: boolean; disabled: boolean; onPick: (c: Choice) => void; onNote: (note: string) => void
}) {
  const c = choiceOf(f)
  const name = featureLabel(f, getLang())
  return (
    <tr aria-busy={busy || undefined}>
      <th scope="row">{name}</th>
      <td>
        <div className="adm-seg" role="group" aria-label={name}>
          {CHOICES.map(([v, l]) => (
            <button key={v} type="button" className={v === 'off' ? 'deny' : undefined} aria-pressed={c === v} disabled={disabled}
                    onClick={() => onPick(v)}>{t(l)}</button>
          ))}
        </div>
      </td>
      <td><State on={f.on} label={f.on ? 'Activée' : 'Désactivée'} /></td>
      <td className="adm-pf-src">{src(f)}</td>
      <td>
        {c !== 'default' && (
          <input key={`${f.key}-${f.note ?? ''}`} type="text" className="input adm-pf-note" maxLength={300} defaultValue={f.note || ''}
                 placeholder={t('Note (facultative)')} aria-label={t('Note pour « {name} »', { name })}
                 onBlur={e => onNote(e.target.value)} />
        )}
      </td>
    </tr>
  )
}
