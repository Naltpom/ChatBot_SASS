// Fenêtre (i) d'un type de publication : description, réseaux ouverts et leurs règles, puis mes comptes, grisés quand ils
// ne peuvent pas recevoir ce type.
import { useId } from 'react'
import { PLATFORM_LABEL, type Account, type PostKind } from '../api'
import { BY_ACCOUNT, formatRule, type RuleFormat } from '../core/post-kinds.ts'
import { isPlatform } from '../core/platforms.ts'
import { PlatformLogo } from '../components/PlatformLogo'
import { Avatar, Sheet } from '../components/ui'
import { num } from '../format'
import { t } from '../i18n'
import { kindAccounts, kindInfo, type AccountOff, type KindInfo } from './kind-info-logic'

const FORMAT: RuleFormat = { t, num }

function offText(off: AccountOff, kind: string, platform: string): string {
  return off === 'routine'
    ? t('Reel seulement : compte géré par la routine')
    : t('Pas de « {kind} » sur {platform}', { kind, platform })
}

function Platforms({ info }: { info: KindInfo }) {
  return (
    <ul className="kind-info-list">
      {info.platforms.map(p => (
        <li key={p.platform} className="col" style={{ gap: 4 }}>
          <span className="row-nw strong" style={{ gap: 8, alignItems: 'center' }}>
            {isPlatform(p.platform) && <PlatformLogo platform={p.platform} size={18} />}{p.label}
          </span>
          {p.rules.length > 0 && (
            <ul className="kind-info-rules small">
              {p.rules.map(r => (
                <li key={`${r.key}:${r.text}`}>
                  {formatRule(r, FORMAT)}{r.byAccount && <span className="muted"> · {t(BY_ACCOUNT)}</span>}
                </li>
              ))}
            </ul>
          )}
        </li>
      ))}
    </ul>
  )
}

export function KindInfoSheet({ kind, postKinds, maxUploadBytes, accounts, onClose }: {
  kind: PostKind; postKinds: Partial<Record<string, readonly string[]>> | null | undefined
  maxUploadBytes: number | null | undefined; accounts: readonly Account[]; onClose: () => void
}) {
  const id = useId()
  const info = kindInfo(kind, postKinds, maxUploadBytes)
  const label = t(info.label)
  const rows = kindAccounts(postKinds, kind, accounts)
  return (
    <Sheet title={label} onClose={onClose} describedBy={`${id}-desc`} className="kind-info-sheet">
      <p id={`${id}-desc`} className="kind-info-desc">{t(info.description)}</p>
      <section className="col" style={{ gap: 8 }} aria-labelledby={`${id}-nets`}>
        <h2 id={`${id}-nets`} className="kind-info-h">{t('Réseaux')}</h2>
        <Platforms info={info} />
        {info.upload.map(r => <p key={r.key} className="small muted kind-info-upload">{t('Tous les réseaux : {rule}', { rule: formatRule(r, FORMAT) })}</p>)}
      </section>
      {rows.length > 0 && (
        <section className="col" style={{ gap: 8 }} aria-labelledby={`${id}-accounts`}>
          <h2 id={`${id}-accounts`} className="kind-info-h">{t('Vos comptes')}</h2>
          <ul className="kind-info-list">
            {rows.map(({ account: a, off }) => (
              <li key={`${a.platform}:${a.id}`} className={`kind-info-account${off ? ' off' : ''}`}>
                <Avatar src={a.avatar_url} name={a.name} platform={a.platform} size="sm" />
                <span className="grow col" style={{ minWidth: 0, gap: 0 }}>
                  <span className="ellipsis strong">{a.name || PLATFORM_LABEL[a.platform]}</span>
                  <span className="tiny muted">{off ? offText(off, label, PLATFORM_LABEL[a.platform]) : PLATFORM_LABEL[a.platform]}</span>
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </Sheet>
  )
}
