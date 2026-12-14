// Clip Maker : « Programmer automatiquement » au lancement d'un découpage : comptes d'un même espace, rythme, options
// TikTok choisies à la main ; préférences gardées sur l'appareil (`pc.auto`).
import { useEffect, useRef, useState } from 'react'
import { ALL, PLATFORM_LABEL, creatorInfo, getAccounts, type Account, type CreatorInfo } from '../../../api.ts'

import { Avatar, Icon } from '../../../ui/ui'
import { TIKTOK_PRIVACY } from '../../../lib/format'
import { errorText, useAdmin } from '../../../pages/admin/shared'
import { t } from '../../../lib/i18n'
import { isFreeLicense, licenseLabel, type TikTokPrivacy } from '../../../core/apps/clip/jobs/clip.ts'
import {
  AUTO_PLATFORMS, AUTO_PROBLEM, NO_KEY, SERIES_PROBLEM, accountKey, autoSchedulePayload, autoScheduleProblems, deviceTimeZone, parseAutoPrefs,
  storedAutoPrefs, tiktokChoices, type AutoPrefs,
} from '../../../core/apps/clip/jobs/clip-jobs.ts'
import { store, stored } from './home-parts'
import { TikTokLegal } from '../../../ui/TikTokLegal'
import { Check } from '../../../ui/Check'

const AUTO_PREFS = 'pc.auto'
const PER_DAY_MAX = 24
type CreatorState = CreatorInfo | { error: string }
const accountName = (a: Account) => a.name || (a.handle ? `@${a.handle}` : a.username ? `@${a.username}` : `${PLATFORM_LABEL[a.platform]} ${a.id}`)

/** État de « Programmer automatiquement » : préférences de l'appareil, comptes vidéo qui peuvent publier (lus quand la
 *  case est cochée), options des créateurs TikTok choisis, problèmes, option à envoyer. `enabled` : « Clips + montage »
 *  avec une clé, seul cas où la case compte. */
export function useAutoSchedule(enabled: boolean) {
  const run = useAdmin()
  const [prefs, setPrefs] = useState<AutoPrefs>(() => parseAutoPrefs(stored(AUTO_PREFS)))
  useEffect(() => { store(AUTO_PREFS, storedAutoPrefs(prefs)) }, [prefs])
  const [accounts, setAccounts] = useState<Account[] | null>(null)
  const [err, setErr] = useState('')
  const [creators, setCreators] = useState<Record<number, CreatorState>>({})
  const asked = useRef(new Set<number>())
  const active = enabled && prefs.on
  useEffect(() => {
    if (!active || accounts) return
    run(() => getAccounts(ALL))
      .then(list => setAccounts(list.filter(a => (AUTO_PLATFORMS as readonly string[]).includes(a.platform) && a.can_publish && !a.needs_reconnect)))
      .catch(e => setErr(errorText(e)))
  }, [active, accounts, run])
  const chosen = active ? (accounts || []).filter(a => prefs.picked.includes(accountKey(a))) : []
  // Comptes TikTok comparés par valeur : un tableau neuf aux mêmes comptes ne relit rien.
  const tiktokKey = chosen.filter(a => a.platform === 'tiktok').map(a => a.id).join(',')
  useEffect(() => {
    for (const id of tiktokKey.split(',').filter(Boolean).map(Number)) {
      if (asked.current.has(id)) continue
      asked.current.add(id)
      creatorInfo(id).then(ci => setCreators(c => ({ ...c, [id]: ci }))).catch(e => setCreators(c => ({ ...c, [id]: { error: errorText(e) } })))
    }
  }, [tiktokKey])
  const creatorProblems = chosen.filter(a => a.platform === 'tiktok').flatMap(a => {
    const ci = creators[a.id]
    if (!ci) return []
    if ('error' in ci) return [`${accountName(a)} : ${ci.error}`]
    return ci.can_post && ci.creator ? [] : [`${accountName(a)} : ${ci.message || t('publication impossible pour le moment.')}`]
  })
  return {
    prefs, set: (p: Partial<AutoPrefs>) => setPrefs(x => ({ ...x, ...p })), active, accounts, err, chosen, creators,
    rules: active ? autoScheduleProblems(prefs, chosen) : [], creatorProblems: active ? creatorProblems : [],
    problems: active ? [...autoScheduleProblems(prefs, chosen), ...creatorProblems] : [],
    payload: () => active ? autoSchedulePayload(prefs, chosen, deviceTimeZone()) : null,
  }
}
export type AutoState = ReturnType<typeof useAutoSchedule>

const FieldErr = ({ show, text }: { show: boolean; text: string }) => show ? <span className="tiny field-err" role="alert">{t(text)}</span> : null

/** Contenu de « Programmer automatiquement » : interrupteur, comptes, rythme, TikTok ; chaque erreur sous son contrôle. */
export function AutoScheduleBox({ a, hasKey, license }: { a: AutoState; hasKey: boolean; license?: string | null }) {
  const p = a.prefs
  const head = (
    <label className="pc-switch-row">
      <span className="grow"><b>{t('Programmer automatiquement')}</b><span className="small muted">{!hasKey ? t(NO_KEY) : p.on
        ? t('Relus et bons, les clips sont programmés dans les créneaux libres de ces comptes, avec textes et miniature de l’IA.')
        : t('Les clips restent à programmer à la main.')}</span></span>
      <input type="checkbox" role="switch" className="nt-switch" checked={hasKey && p.on} disabled={!hasKey} onChange={e => a.set({ on: e.target.checked })} />
    </label>
  )
  if (!hasKey || !p.on) return head
  const org = a.chosen[0]?.org_id ?? null
  const tiktoks = a.chosen.filter(x => x.platform === 'tiktok')
  const ready = tiktoks.map(x => a.creators[x.id]).flatMap(ci => ci && !('error' in ci) && ci.creator ? [ci.creator] : [])
  const tk = tiktokChoices(ready)
  return (
    <div className="col" style={{ gap: 14 }}>
      {head}
      <section className="col" style={{ gap: 8 }} aria-label={t('Comptes')}>
        <span className="pc-label">{t('Comptes')}</span>
        {a.err && <span className="tiny field-err">{a.err}</span>}
        {!a.accounts && !a.err && <span className="tiny muted">{t('Lecture des comptes…')}</span>}
        {a.accounts && !a.accounts.length && <span className="tiny muted">{t('Aucun compte vidéo connecté : connectez TikTok, YouTube, Instagram ou Facebook dans Mes réseaux.')}</span>}
        <div className="pc-accs">
          {(a.accounts || []).map(x => {
            const k = accountKey(x), on = p.picked.includes(k)
            const other = !on && a.chosen.length > 0 && (x.org_id ?? null) !== org
            return (
              <button key={k} type="button" className="pc-acc" aria-pressed={on} disabled={other}
                      onClick={() => a.set({ picked: on ? p.picked.filter(y => y !== k) : [...p.picked, k] })}
                      title={other ? t('Autre espace : une publication appartient à un seul espace') : undefined}>
                <Avatar src={x.avatar_url} name={accountName(x)} platform={x.platform} size="sm" />
                <span className="col" style={{ minWidth: 0 }}><b className="small pc-ellipsis">{accountName(x)}</b><span className="tiny muted">{PLATFORM_LABEL[x.platform]}{x.owner && !x.mine ? ` · ${x.owner}` : ''}</span></span>
                {on && <Icon name="check" size={16} />}
              </button>
            )
          })}
        </div>
        <FieldErr show={!!a.accounts?.length && a.rules.includes(SERIES_PROBLEM.noAccount)} text={SERIES_PROBLEM.noAccount} />
        <FieldErr show={a.rules.includes(SERIES_PROBLEM.spaces)} text={SERIES_PROBLEM.spaces} />
      </section>
      <section className="col" style={{ gap: 8 }} aria-label={t('Rythme')}>
        <span className="pc-label">{t('Rythme')}</span>
        <div className="pc-rhythm pc-auto-rhythm">
          <label className="field">{t('Clips par jour')}
            <input className="input" type="number" inputMode="numeric" min={1} max={PER_DAY_MAX} value={p.perDay}
                   onChange={e => a.set({ perDay: Math.max(1, Math.min(PER_DAY_MAX, Number(e.target.value) || 1)) })} />
          </label>
          <label className="field">{t('De')}<input className="input" type="time" value={p.from} onChange={e => a.set({ from: e.target.value })} /></label>
          <label className="field">{t('À')}<input className="input" type="time" value={p.to} onChange={e => a.set({ to: e.target.value })} /></label>
        </div>
        <FieldErr show={a.rules.includes(SERIES_PROBLEM.range)} text={SERIES_PROBLEM.range} />
        <span className="tiny muted">{t('Heures de cet appareil ({tz}). Seuls les clips déjà programmés sur ces comptes comptent pour trouver les créneaux libres.', { tz: deviceTimeZone() })}</span>
      </section>
      {tiktoks.length > 0 && (
        <section className="col" style={{ gap: 8 }} aria-label="TikTok">
          <span className="pc-label">TikTok</span>
          {tiktoks.some(x => !a.creators[x.id]) && <span className="tiny muted">{t('Lecture des options du compte TikTok…')}</span>}
          <label className="field">{t('Qui peut voir les clips')}
            <select className="select" value={p.privacy} onChange={e => a.set({ privacy: e.target.value as TikTokPrivacy })}
                    aria-invalid={a.rules.includes(AUTO_PROBLEM.privacy)}>
              <option value="" disabled>{t('Choisir…')}</option>
              {tk.privacy.map(v => <option key={v} value={v}>{t(TIKTOK_PRIVACY[v] || v)}</option>)}
            </select>
          </label>
          <FieldErr show={a.rules.includes(AUTO_PROBLEM.privacy)} text={AUTO_PROBLEM.privacy} />
          <div className="row" style={{ gap: 4, columnGap: 20 }}>
            <Check label={t('Commentaires')} checked={!tk.commentOff && p.comment} disabled={tk.commentOff} onChange={comment => a.set({ comment })} />
            <Check label={t('Duos')} checked={!tk.duetOff && p.duet} disabled={tk.duetOff} onChange={duet => a.set({ duet })} />
            <Check label={t('Collages')} checked={!tk.stitchOff && p.stitch} disabled={tk.stitchOff} onChange={stitch => a.set({ stitch })} />
          </div>
          <Check label={t('Contenu généré par IA')} hint={t('TikTok affiche l’étiquette « Généré par IA ».')} checked={p.aigc} onChange={aigc => a.set({ aigc })} />
          <span className="tiny muted"><TikTokLegal branded={false} /></span>
          {a.creatorProblems.map(x => <span key={x} className="tiny field-err" role="alert">{x}</span>)}
        </section>
      )}
      {license !== undefined && !isFreeLicense(license) && (
        <span className="tiny muted">{t('Vidéo d’un tiers ({license}) : vérifiez que vous avez le droit de la publier.', { license: licenseLabel(license) || t('licence inconnue') })}</span>
      )}
    </div>
  )
}
