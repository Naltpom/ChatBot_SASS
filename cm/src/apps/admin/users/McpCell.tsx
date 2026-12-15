import { t } from '../../../lib/i18n'
import { MCP_NOTE_MAX, mcpChoiceOf, mcpLocked, mcpSourceText, type McpFeatureState } from '../../../core/socle/mcp-access.ts'
import type { OverrideChoice } from '../../../core/socle/network-admin.ts'
import { mcpNoteValue, mcpPickValue } from './users-logic'

const MCP_CHOICES: [OverrideChoice, string][] = [['default', 'Par défaut'], ['on', 'Activée'], ['off', 'Désactivée']]

/** Réglage MCP d'une ligne du profil (accès d'app, fonctionnalité, réseau, nature) : choix, état effectif, source et
 *  note de l'exception. Fermée dans l'app : grisé, l'exception gardée reste visible dans la source. `onPut` n'envoie
 *  qu'au canal mcp. Sans état reçu du serveur : un tiret. */
export function McpCell({ s, name, disabled, onPut }: {
  s: McpFeatureState | null | undefined; name: string; disabled: boolean; onPut: (enabled: boolean | null, note?: string | null) => void
}) {
  if (!s) return <td className="muted">—</td>
  const c = mcpChoiceOf(s)
  const locked = mcpLocked(s)
  const [text, vars] = mcpSourceText(s)
  return (
    <td>
      <div className="col" style={{ gap: 6, alignItems: 'flex-start' }}>
        <div className="adm-seg" role="group" aria-label={t('MCP : {name}', { name })}>
          {MCP_CHOICES.map(([v, l]) => (
            <button key={v} type="button" className={v === 'off' ? 'deny' : undefined} aria-pressed={c === v} disabled={disabled || locked}
                    onClick={() => { const next = mcpPickValue(s, v); if (next !== undefined) onPut(next) }}>{t(l)}</button>
          ))}
        </div>
        <span className={`adm-pf-state${s.on ? ' on' : ''}`}>{t(s.on ? 'Activée' : 'Désactivée')}</span>
        <span className="adm-pf-src">{t(text, vars)}</span>
        {c !== 'default' && !locked && (
          <input key={`${s.override}-${s.note ?? ''}`} type="text" className="input adm-pf-note" maxLength={MCP_NOTE_MAX}
                 defaultValue={s.note || ''} placeholder={t('Note (facultative)')} aria-label={t('Note MCP pour « {name} »', { name })}
                 onBlur={e => { const note = mcpNoteValue(s, e.target.value); if (note !== undefined) onPut(s.override, note) }} />
        )}
      </div>
    </td>
  )
}
