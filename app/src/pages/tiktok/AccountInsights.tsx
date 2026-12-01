// Profil (user.info.profile), statistiques (user.info.stats) et vidéos récentes avec leurs chiffres
// (video.list) d'un compte TikTok connecté. Affiché seulement si le compte a accordé au moins une de ces
// autorisations ; relu chez TikTok à chaque ouverture (rien n'est stocké par Chapote).
import { useApiResource } from '../../hooks/useApiResource'
import { Btn, InfoBox } from '../../ui'
import { TikTokInsights, fmtCount, profileUrl } from './common'
import { useTtLang } from './i18n'

export function AccountInsights({ accountId }: { accountId: number }) {
  const { lang, t } = useTtLang()
  const r = useApiResource<TikTokInsights>(`/api/tiktok/accounts/${accountId}/insights`)
  if (r.error) {
    return <InfoBox tone="warn" title={t('Impossible de lire le profil TikTok')}>{r.error}</InfoBox>
  }
  if (!r.data) return <div className="muted" style={{ fontSize: 13 }}>{t('Chargement du profil TikTok…')}</div>
  const { profile, stats, videos } = r.data
  const link = profile?.profile_url || profileUrl(profile?.username)
  const tiles: [string, number | null | undefined][] = stats ? [
    ['Abonnés', stats.follower_count], ['Abonnements', stats.following_count],
    ["J'aime", stats.likes_count], ['Vidéos', stats.video_count],
  ] : []
  return (
    <div className="col" style={{ gap: 14 }} data-testid="tiktok-insights">
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10 }}>
        <strong style={{ fontSize: 13.5 }}>{t('Profil et statistiques')}</strong>
        <Btn kind="ghost" small onClick={r.reload}>{t('Rafraîchir')}</Btn>
      </div>
      {profile && (
        <div data-testid="tiktok-profile" style={{ fontSize: 13.5 }}>
          <div style={{ fontWeight: 600 }}>
            {profile.display_name}
            {profile.username && <span className="muted" style={{ fontWeight: 500 }}> @{profile.username}</span>}
            {profile.is_verified && <span title={t('Compte vérifié')} style={{ marginLeft: 6, color: '#20d5ec' }}>✔</span>}
          </div>
          {profile.bio && <div className="muted" style={{ marginTop: 4, whiteSpace: 'pre-line' }}>{profile.bio}</div>}
          {link && <a href={link} target="_blank" rel="noreferrer" style={{ fontSize: 12.5 }}>{t('Ouvrir le profil TikTok')} ↗</a>}
        </div>
      )}
      {stats && (
        <div data-testid="tiktok-stats" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(110px, 1fr))', gap: 10 }}>
          {tiles.map(([label, value]) => (
            <div key={label} style={{ border: '1px solid var(--line, #e5e7eb)', borderRadius: 10, padding: '10px 12px' }}>
              <div className="muted" style={{ fontSize: 12 }}>{t(label)}</div>
              <div style={{ fontWeight: 700, fontSize: 18 }}>{fmtCount(value, lang)}</div>
            </div>
          ))}
        </div>
      )}
      {videos && (
        <div data-testid="tiktok-videos">
          <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 6 }}>{t('Vidéos récentes')}</div>
          {!videos.length ? (
            <div className="muted" style={{ fontSize: 13 }}>{t('Aucune vidéo publique sur ce compte.')}</div>
          ) : (
            <div className="table-scroll">
              <table className="kc">
                <thead>
                  <tr><th>{t('Vidéo')}</th><th>{t('Vues')}</th><th>{t("J'aime")}</th><th>{t('Commentaires')}</th><th>{t('Partages')}</th></tr>
                </thead>
                <tbody>
                  {videos.map(v => (
                    <tr key={v.id}>
                      <td style={{ maxWidth: 260 }}>
                        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                          {v.cover_image_url && <img src={v.cover_image_url} alt="" width={32} height={42} referrerPolicy="no-referrer"
                                                     style={{ objectFit: 'cover', borderRadius: 4, flexShrink: 0 }} />}
                          {v.share_url
                            ? <a href={v.share_url} target="_blank" rel="noreferrer" style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{v.title || v.id}</a>
                            : <span>{v.title || v.id}</span>}
                        </div>
                      </td>
                      <td>{fmtCount(v.view_count, lang)}</td>
                      <td>{fmtCount(v.like_count, lang)}</td>
                      <td>{fmtCount(v.comment_count, lang)}</td>
                      <td>{fmtCount(v.share_count, lang)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
