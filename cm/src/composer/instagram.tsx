// Instagram (Reels) dans la Nouvelle publication : légende, Reel dans le fil, Reel d'essai (versions montrées
// d'abord aux non-abonnés), couverture (image de la vidéo ou image envoyée à part).
import { Icon } from '../components/ui'
import { t } from '../i18n'
import { useSession } from '../session'
import { trialMax, type InstaOpts as CoreInstaOpts } from '../core/composer.ts'
import { Check, OwnText, Section, Thumb, type ComposerUi, type PanelBase, type PanelExtras } from './parts'

// Règles (réglages, options de l'API, problèmes, récapitulatif) : core/composer.ts. Propre au site : les fichiers
// des versions d'essai (File), envoyés par pages/Composer.tsx.
// Reel d'essai (montré d'abord aux non-abonnés) : '' = Reel normal ; versions = vidéos / couvertures / légendes en plus.
export interface TrialVersion { file: File | null; cover: File | null; text: string }
export type InstaOpts = CoreInstaOpts<TrialVersion>

function TrialBox({ o, busy, set, mainCaption }: { o: InstaOpts; busy: boolean; set: (p: Partial<InstaOpts>) => void; mainCaption: string }) {
  const versions = o.versions || []
  const max = trialMax(useSession().config)
  const put = (i: number, p: Partial<TrialVersion>) => set({ versions: versions.map((v, j) => (j === i ? { ...v, ...p } : v)) })
  return (
    <div className="col" style={{ gap: 10 }}>
      <Check label={t('Reel d’essai : montré d’abord aux non-abonnés')} checked={!!o.trial} disabled={busy}
             hint={t('Pour tester une vidéo sans la montrer à vos abonnés. Chaque version part comme un Reel séparé.')}
             onChange={v => set({ trial: v ? 'auto' : '', versions: v ? versions : [] })} />
      {o.trial && <>
        <fieldset className="col" style={{ gap: 6 }}>
          <legend className="small">{t('Ensuite')}</legend>
          <label className="check"><input type="radio" checked={o.trial === 'auto'} disabled={busy} onChange={() => set({ trial: 'auto' })} />{t('Instagram le partage à mes abonnés s’il marche')}</label>
          <label className="check"><input type="radio" checked={o.trial === 'manual'} disabled={busy} onChange={() => set({ trial: 'manual' })} />{t('Je décide moi-même dans l’app Instagram')}</label>
        </fieldset>
        <p className="small muted" style={{ margin: 0 }}>{t('Version 1 : la vidéo, la couverture et la légende ci-dessus.')}</p>
        {versions.map((v, i) => (
          <div key={i} className="card col" style={{ gap: 10, padding: 14 }}>
            <div className="row-nw" style={{ justifyContent: 'space-between', alignItems: 'center' }}>
              <strong>{t('Version {n}', { n: i + 2 })}</strong>
              <button type="button" className="btn btn-sm btn-ghost" disabled={busy} onClick={() => set({ versions: versions.filter((_, j) => j !== i) })}>{t('Retirer')}</button>
            </div>
            <label className="field">{t('Vidéo')}
              <input type="file" accept="video/mp4,video/quicktime" disabled={busy} onChange={e => put(i, { file: e.target.files?.[0] || null })} />
              <span className="field-hint">{v.file ? v.file.name : t('Vide : même vidéo que la version 1 (autre couverture ou autre légende).')}</span>
            </label>
            <label className="field">{t('Couverture')}
              <input type="file" accept="image/jpeg,image/png" disabled={busy} onChange={e => put(i, { cover: e.target.files?.[0] || null })} />
              <span className="field-hint">{v.cover ? v.cover.name : t('Vide : même couverture que la version 1.')}</span>
            </label>
            <label className="field">{t('Légende')}
              <textarea className="textarea" rows={3} maxLength={2200} value={v.text} disabled={busy} onChange={e => put(i, { text: e.target.value })} />
            </label>
          </div>
        ))}
        {1 + versions.length < max && (
          <button type="button" className="btn btn-sm" style={{ alignSelf: 'flex-start' }} disabled={busy}
                  onClick={() => set({ versions: [...versions, { file: null, cover: null, text: o.text || mainCaption }] })}>
            <Icon name="plus" />{t('Ajouter une version d’essai')}
          </button>
        )}
        <span className="field-hint">{t('{max} versions au plus. Comparez leurs vues dans les statistiques, puis gardez la meilleure.', { max })}</span>
      </>}
    </div>
  )
}

export function InstaPanel({ account, o, busy, set, media, common, image, mainCaption }: PanelBase<InstaOpts> & Pick<PanelExtras, 'media' | 'image' | 'mainCaption'>) {
  return (
    <Section title="Instagram" aside={account.mode === 'routine' ? t('Reel publié par la routine sur {name}', { name: account.name }) : t('Reel sur {name}', { name: account.name })}>
      <OwnText label={t('Légende Instagram')} value={o.text} common={common.caption} onChange={v => set({ text: v })} busy={busy} max={2200} />
      <Check label={t('Afficher aussi le Reel dans le fil')} checked={o.feed} disabled={busy} onChange={v => set({ feed: v })} />
      {account.mode !== 'routine' && <TrialBox o={o} busy={busy} set={set} mainCaption={mainCaption} />}
      <Thumb media={image.url ? undefined : media} value={o.coverMs} onChange={v => set({ coverMs: v })} busy={busy}
             note={image.url ? t('Image envoyée à part : c’est elle qui sert de couverture.')
               : <>{t('Une image de la vidéo, ou une autre image ci-dessous.')}{image.fromDrive ? <> {t('Image trouvée à côté de la vidéo dans le Drive : utilisée si vous ne choisissez rien.')}</> : null}</>}>
        <div className="row-nw" style={{ gap: 12, alignItems: 'center' }}>
          {image.url ? <img src={image.url} alt={t('Image de couverture choisie')} style={{ width: 54, height: 96, objectFit: 'cover', borderRadius: 8, flex: 'none' }} />
            : <span aria-hidden="true" style={{ width: 54, height: 96, borderRadius: 8, background: 'var(--surface-2)', flex: 'none' }} />}
          <div className="col grow" style={{ gap: 6 }}>
            <label className="btn btn-sm" style={{ alignSelf: 'flex-start' }}>
              {image.url ? t('Changer l’image') : t('Choisir une autre image')}
              <input type="file" accept="image/jpeg,image/png" className="sr-only" disabled={busy} onChange={e => image.pick(e.target.files?.[0] || null)} />
            </label>
            {image.url && <button type="button" className="btn btn-sm btn-ghost" style={{ alignSelf: 'flex-start' }} disabled={busy} onClick={() => image.pick(null)}>{t('Retirer')}</button>}
            <span className="field-hint">{t('JPEG ou PNG, 8 Mo au plus. Même image pour tous les comptes Instagram de la publication.')}</span>
          </div>
        </div>
      </Thumb>
    </Section>
  )
}

export const instagramUi: ComposerUi<InstaOpts> = { Panel: InstaPanel }
