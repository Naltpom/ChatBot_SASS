// Options de YouTube Studio d'une cible YouTube (Nouvelle publication, modification depuis le planning) : catégorie,
// licence, langues, date d'enregistrement, intégration, statistiques, placement de produit, contenu synthétique,
// abonnés prévenus, playlists et premier commentaire, fichiers de sous-titres, et ce que l'API ne permet pas de régler.
import { Icon } from '../../../ui/ui'
import { YT_CAPTION_EXTENSIONS, YT_CATEGORIES, YT_LICENSES, YT_NOTIFY_FROZEN_HINT, YT_STUDIO_ONLY, YT_STUDIO_ONLY_HINT, type YouTubeLicense } from '../../../core/socle/youtube.ts'
import { t } from '../../../lib/i18n'

import type { CaptionPick, YouTubeOpts } from './youtube-options'
import { Check } from '../../../ui/Check'

interface FieldsProps { o: YouTubeOpts; set: (p: Partial<YouTubeOpts>) => void; busy: boolean }

/** Réglages que YouTube ne laisse plus changer (vidéo envoyée, ou sortie) : affichés, désactivés. */
export interface StudioFrozen { notify?: boolean; firstComment?: boolean }

/** `playlistsOn`, `captionsOn` : fonctions annoncées par /config (playlists et premier commentaire, sous-titres). */
export function YouTubeStudioFields({ o, set, busy, playlistsOn, captionsOn, frozen = {} }: FieldsProps & { playlistsOn: boolean; captionsOn: boolean; frozen?: StudioFrozen }) {
  return (
    <details style={{ borderTop: '1px solid var(--border)', paddingTop: 12 }}>
      <summary className="small strong">{t('Options YouTube Studio')}</summary>
      <div className="col" style={{ gap: 12, paddingTop: 12 }}>
        <ChoiceFields o={o} set={set} busy={busy} />
        <Check label={t('Autoriser l’intégration sur d’autres sites')} checked={o.embeddable} disabled={busy} onChange={v => set({ embeddable: v })} />
        <Check label={t('Statistiques de la vidéo visibles par tous')} checked={o.publicStats} disabled={busy} onChange={v => set({ publicStats: v })} />
        <Check label={t('Placement de produit payant')} hint={t('YouTube affiche une mention au début de la vidéo.')} checked={o.paidPlacement} disabled={busy} onChange={v => set({ paidPlacement: v })} />
        <Check label={t('Contenu modifié ou synthétique réaliste')} hint={t('Une personne, un lieu ou un événement réaliste créé ou modifié (IA comprise).')} checked={o.synthetic} disabled={busy} onChange={v => set({ synthetic: v })} />
        <Check label={t('Prévenir les abonnés')} hint={frozen.notify ? t(YT_NOTIFY_FROZEN_HINT) : t('Réglé à l’envoi de la vidéo : YouTube ne permet plus de le changer ensuite.')}
               checked={o.notify} disabled={busy || frozen.notify} onChange={v => set({ notify: v })} />
        {playlistsOn && <PlaylistFields o={o} set={set} busy={busy} commentFrozen={frozen.firstComment === true} />}
        {captionsOn && <CaptionFiles o={o} set={set} busy={busy} />}
        <div className="col" style={{ gap: 4 }}>
          <span className="small strong">{t('À régler dans YouTube Studio')}</span>
          <span className="field-hint">{YT_STUDIO_ONLY.map(s => t(s)).join(' · ')}</span>
          <span className="field-hint">{t(YT_STUDIO_ONLY_HINT)}</span>
        </div>
      </div>
    </details>
  )
}

function ChoiceFields({ o, set, busy }: FieldsProps) {
  return (
    <>
      <div className="row" style={{ alignItems: 'flex-start' }}>
        <label className="field" style={{ flex: '1 1 180px' }}>{t('Catégorie')}
          <select className="select" value={o.category} disabled={busy} onChange={e => set({ category: e.target.value })}>
            {YT_CATEGORIES.map(([v, l]) => <option key={v} value={v}>{t(l)}</option>)}
          </select>
        </label>
        <label className="field" style={{ flex: '1 1 180px' }}>{t('Licence')}
          <select className="select" value={o.license} disabled={busy} onChange={e => set({ license: e.target.value as YouTubeLicense })}>
            {YT_LICENSES.map(([v, l]) => <option key={v} value={v}>{t(l)}</option>)}
          </select>
        </label>
      </div>
      <div className="row" style={{ alignItems: 'flex-start' }}>
        <label className="field" style={{ flex: '1 1 120px' }}>{t('Langue de la vidéo')}
          <input className="input" value={o.language} disabled={busy} autoComplete="off" spellCheck={false} placeholder="fr" onChange={e => set({ language: e.target.value })} />
        </label>
        <label className="field" style={{ flex: '1 1 120px' }}>{t('Langue parlée')}
          <input className="input" value={o.audioLanguage} disabled={busy} autoComplete="off" spellCheck={false} placeholder="fr" onChange={e => set({ audioLanguage: e.target.value })} />
        </label>
        <label className="field" style={{ flex: '1 1 160px' }}>{t('Date d’enregistrement')}
          <input className="input" type="date" value={o.recordingDate} disabled={busy} onChange={e => set({ recordingDate: e.target.value })} />
        </label>
      </div>
      <span className="field-hint">{t('Langues : un code comme « fr », « en » ou « pt-BR ». Vide : le réglage de la chaîne.')}</span>
    </>
  )
}

function PlaylistFields({ o, set, busy, commentFrozen }: FieldsProps & { commentFrozen: boolean }) {
  return (
    <>
      <label className="field">{t('Playlists')}
        <textarea className="textarea" rows={2} value={o.playlistText} disabled={busy} onChange={e => set({ playlistText: e.target.value })} placeholder={t('Contes en entier')} />
        <span className="field-hint">{t('Une par ligne : son titre (créée si la chaîne ne l’a pas) ou son identifiant (PL…). 5 au plus.')}</span>
      </label>
      <label className="field">{t('Premier commentaire')}
        <textarea className="textarea" rows={2} value={o.firstComment} disabled={busy || commentFrozen} onChange={e => set({ firstComment: e.target.value })} />
        <span className="field-hint">{commentFrozen ? t('Publié à la sortie de la vidéo : il ne se modifie plus ici.')
          : t('Publié à la sortie de la vidéo. YouTube ne permet pas de l’épingler par l’API : épinglez-le dans YouTube Studio.')}</span>
      </label>
    </>
  )
}

const CAPTION_ACCEPT = YT_CAPTION_EXTENSIONS.map(e => `.${e}`).join(',')

function CaptionFiles({ o, set, busy }: FieldsProps) {
  const put = (i: number, p: Partial<CaptionPick>) => set({ captions: o.captions.map((c, j) => (j === i ? { ...c, ...p } : c)) })
  return (
    <div className="col" style={{ gap: 8 }}>
      <span className="small strong">{t('Sous-titres')}</span>
      {o.captions.map((c, i) => (
        <div key={`${i}-${c.file.name}`} className="row-nw" style={{ gap: 8, alignItems: 'center' }}>
          <input className="input" style={{ width: 80 }} value={c.language} disabled={busy} autoComplete="off" spellCheck={false} placeholder="fr"
                 aria-label={t('Langue des sous-titres {name}', { name: c.file.name })} onChange={e => put(i, { language: e.target.value })} />
          <span className="grow ellipsis small">{c.file.name}</span>
          <button type="button" className="btn btn-sm btn-ghost" disabled={busy} aria-label={t('Retirer {name}', { name: c.file.name })}
                  onClick={() => set({ captions: o.captions.filter((_, j) => j !== i) })}><Icon name="close" size={14} /></button>
        </div>
      ))}
      <label className="btn btn-sm" style={{ alignSelf: 'flex-start' }}>
        <Icon name="plus" />{t('Ajouter un fichier de sous-titres')}
        <input type="file" accept={CAPTION_ACCEPT} className="sr-only" disabled={busy}
               onChange={e => { const f = e.target.files?.[0]; if (f) set({ captions: [...o.captions, { language: o.captions.length ? '' : o.language, file: f }] }); e.target.value = '' }} />
      </label>
      <span className="field-hint">{t('.srt ou .vtt, 2 Mo au plus, un fichier par langue. Envoyés à YouTube avec la vidéo.')}</span>
    </div>
  )
}
