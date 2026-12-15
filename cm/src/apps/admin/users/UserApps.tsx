// Administration → profil d'une personne, onglet « Apps et fonctionnalités » : un tableau, une ligne de groupe par app
// (accès Activer / Refuser), puis ses fonctionnalités en Activée / Par défaut / Désactivée avec leur état effectif, leur
// source et la note d'une exception. « MCP disponible » allumé : une colonne MCP de plus, réglée à part (McpCell).
// Les natures et les réseaux se règlent dans l'onglet Réseaux.
// API : PUT /api/cm/admin/users/{id}/features/{key}[?channel=mcp] (api/src/cm/apps/admin/admin/router.py).
import { useState } from 'react'
import { type ProfileApp, type ProfileFeature } from '../../../lib/admin-public-api'
import { setUserFeature, setUserMcpFeature } from '../api'
import { Msg } from '../../../ui/ui'
import { getLang, t } from '../../../lib/i18n'
import { isNetworkFeatureKey } from '../../../core/socle/network-admin.ts'
import { errorText, useAdmin } from '../shared'
import { McpCell } from './McpCell'
import { APP_LABEL, choiceOf, enabledOf, featureLabel, sourceText, type Choice } from './users-logic'

const CHOICES: [Choice, string][] = [['on', 'Activée'], ['default', 'Par défaut'], ['off', 'Désactivée']]
const src = (f: ProfileFeature) => { const [text, vars] = sourceText(f); return t(text, vars) }

/** `mcp` : « MCP disponible » allumé pour la personne. */
export function UserApps({ userId, apps, mcp, onDone }: { userId: number; apps: ProfileApp[]; mcp: boolean; onDone: () => Promise<void> }) {
  return (
    <div className="adm-pf-scroll card card-flush">
      <table className="adm-pf-table">
        <caption className="sr-only">{t('Apps et fonctionnalités')}</caption>
        <thead>
          <tr>
            <th scope="col">{t('Fonctionnalité')}</th><th scope="col">{mcp ? t('App (web + mobile)') : t('Réglage')}</th>
            <th scope="col">{t('Effectif')}</th><th scope="col">{t('Source')}</th><th scope="col">{t('Note')}</th>
            {mcp && <th scope="col">{t('MCP')}</th>}
          </tr>
        </thead>
        {apps.map(a => <AppRows key={a.app} userId={userId} app={a} mcp={mcp} onDone={onDone} />)}
      </table>
    </div>
  )
}

/** Lignes d'une app : son accès, puis ses fonctionnalités si elle est ouverte. */
function AppRows({ userId, app, mcp, onDone }: { userId: number; app: ProfileApp; mcp: boolean; onDone: () => Promise<void> }) {
  const run = useAdmin()
  const [busy, setBusy] = useState<string | null>(null)
  const [err, setErr] = useState('')
  const name = t(APP_LABEL[app.app])
  const access = app.access
  const on = access ? access.on : true
  const features = app.features.filter(f => !isNetworkFeatureKey(f.key))
  const hidden = features.filter(f => f.override != null).length
  const cols = mcp ? 6 : 5

  const save = async (key: string, write: () => Promise<unknown>) => {
    setBusy(key); setErr('')
    try { await run(write); await onDone() }
    catch (e) { setErr(errorText(e)) } finally { setBusy(null) }
  }
  const put = (key: string, enabled: boolean | null, note?: string | null) => save(key, () => setUserFeature(userId, key, enabled, note))
  const putMcp = (key: string, enabled: boolean | null, note?: string | null) => save(key, () => setUserMcpFeature(userId, key, enabled, note))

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
        {mcp && (access ? <McpCell s={access.mcp} name={name} disabled={!!busy} onPut={(v, note) => putMcp(access.key, v, note)} /> : <td />)}
      </tr>
      {err && <tr><td colSpan={cols}><Msg kind="err">{err}</Msg></td></tr>}
      {on ? (
        features.map(f => (
          <FeatureRow key={f.key} f={f} busy={busy === f.key} disabled={!!busy} mcp={mcp}
                      onPick={c => { if (c !== choiceOf(f)) put(f.key, enabledOf(c)) }}
                      onNote={note => { if (f.override != null && (f.note || '') !== note.trim()) put(f.key, f.override, note.trim() || null) }}
                      onMcp={(v, note) => putMcp(f.key, v, note)} />
        ))
      ) : (
        <tr>
          <td colSpan={cols} className="small muted adm-pf-off">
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

function FeatureRow({ f, busy, disabled, mcp, onPick, onNote, onMcp }: {
  f: ProfileFeature; busy: boolean; disabled: boolean; mcp: boolean; onPick: (c: Choice) => void; onNote: (note: string) => void
  onMcp: (enabled: boolean | null, note?: string | null) => void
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
      {mcp && <McpCell s={f.mcp} name={name} disabled={disabled} onPut={onMcp} />}
    </tr>
  )
}
