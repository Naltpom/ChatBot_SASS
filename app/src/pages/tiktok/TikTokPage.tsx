// /app/tiktok — module « Publication TikTok » de l'Espace client : connexion
// des comptes TikTok du client (Login Kit), liste des comptes, historique des
// publications. La publication se fait dans le composer (/app/tiktok/publish).
// Profil, statistiques et vidéos d'un compte quand il a accordé les autorisations
// Display API ; connexion par l'app Sandbox (administrateurs) pour les démontrer
// avant leur validation par TikTok. Français ou anglais (bouton FR / EN).
import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api } from '../../api'
import { useApiResource } from '../../hooks/useApiResource'
import { ErrorRetry } from '../../components/ErrorRetry'
import { Btn, Card, Chip, InfoBox, SectionTitle, Seg } from '../../ui'
import { errMsg } from '../../utils/errors'
import {
  FINAL_STATUSES, PRIVACY_LABELS, STATUS_LABELS, STATUS_TONES, TXT, TikTokAccount, TikTokConfig, TikTokPost,
  fmtDate, useTikTokSpace, videoUrl,
} from './common'
import { AccountInsights } from './AccountInsights'
import { LangSwitch } from './LangSwitch'
import { initialLang, useTtLang } from './i18n'

export default function TikTokPage() {
  const { lang, t } = useTtLang()
  const space = useTikTokSpace()
  const [params] = useSearchParams()
  const config = useApiResource<TikTokConfig>('/api/tiktok/config')
  const accounts = useApiResource<TikTokAccount[]>(`/api/tiktok/accounts${space.query}`)
  const posts = useApiResource<TikTokPost[]>(`/api/tiktok/posts${space.query}`)
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(
    params.get('connected')
      ? (initialLang() === 'en' ? `TikTok account “${params.get('connected')}” connected.` : `Compte TikTok « ${params.get('connected')} » connecté.`)
      : null,
  )

  // Historique : rafraîchi tant qu'une publication est en cours.
  const pending = posts.data?.some(p => !FINAL_STATUSES.has(p.status))
  useEffect(() => {
    if (!pending) return
    const t = setInterval(posts.reload, 5000)
    return () => clearInterval(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pending, space.query])

  const connect = async (sandbox = false) => {
    setBusy(sandbox ? 'sandbox' : 'connect'); setError(null)
    try {
      const { authorize_url } = await api<{ authorize_url: string }>('/api/tiktok/oauth/start', {
        method: 'POST', body: { org_id: space.orgId, ...(sandbox ? { sandbox: true } : {}) },
      })
      window.location.href = authorize_url
    } catch (e) {
      setError(errMsg(e)); setBusy(null)
    }
  }

  const disconnect = async (acc: TikTokAccount) => {
    const name = acc.display_name || (lang === 'en' ? 'this account' : 'ce compte')
    if (!window.confirm(lang === 'en'
      ? `Disconnect ${name}? The authorization will be revoked at TikTok and the tokens deleted from Chapote.`
      : `Déconnecter ${name} ? L'autorisation sera révoquée chez TikTok et les jetons supprimés de Chapote.`)) return
    setBusy(`acc-${acc.id}`); setError(null); setNotice(null)
    try {
      const r = await api<{ warning: string | null }>(`/api/tiktok/accounts/${acc.id}`, { method: 'DELETE' })
      setNotice(r.warning || (lang === 'en' ? `Account “${name}” disconnected.` : `Compte « ${name} » déconnecté.`))
      accounts.reload()
    } catch (e) {
      setError(errMsg(e))
    } finally {
      setBusy(null)
    }
  }

  const enabled = config.data?.enabled
  const composeHref = (acc: TikTokAccount) =>
    `/app/tiktok/publish?account=${acc.id}${space.spaceParam ? `&${space.spaceParam}` : ''}`

  return (
    <div className="col g18" style={{ maxWidth: 900 }}>
      <SectionTitle sub={t('Publiez vos vidéos sur vos comptes TikTok, directement ou en brouillon.')}
                    right={<div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                      <LangSwitch />
                      {config.data?.sandbox && (
                        <Btn kind="soft" onClick={() => connect(true)} disabled={!enabled || busy !== null}>
                          {busy === 'sandbox' ? t('Redirection…') : t('Connecter un compte Sandbox')}
                        </Btn>
                      )}
                      <Btn onClick={() => connect()} disabled={!enabled || busy !== null}>
                        {busy === 'connect' ? t('Redirection…') : t('Se connecter avec TikTok')}
                      </Btn>
                    </div>}>
        TikTok
      </SectionTitle>

      {space.hasOrg && (
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
          <span className="muted" style={{ fontSize: 13 }}>{t('Espace :')}</span>
          <Seg small value={space.perso ? 'perso' : 'org'} onChange={v => space.setPerso(v === 'perso')}
               options={[{ value: 'org', label: `Équipe ${space.orgName}` }, { value: 'perso', label: t('Espace perso') }]} />
        </div>
      )}

      {config.data && !enabled && (
        <InfoBox tone="warn" title={t('Module indisponible')}>
          {t("La publication TikTok n'est pas disponible pour le moment.")}
        </InfoBox>
      )}
      {notice && <InfoBox tone="go">{notice}</InfoBox>}
      {error && <InfoBox tone="danger" title={t('Erreur')}>{error}</InfoBox>}

      {/* Comptes connectés */}
      <div>
        <h3 style={{ fontSize: 15, margin: '0 0 10px' }}>{t('Comptes connectés')}</h3>
        {accounts.error ? (
          <ErrorRetry message={accounts.error} onRetry={accounts.reload} title={t('Impossible de charger les comptes')} />
        ) : accounts.loading && !accounts.data ? (
          <div className="muted" style={{ fontSize: 13.5 }}>{t('Chargement…')}</div>
        ) : !accounts.data?.length ? (
          <Card>
            <p className="muted" style={{ margin: 0, fontSize: 13.5 }}>
              {t('Aucun compte TikTok connecté. Cliquez sur « Se connecter avec TikTok » pour autoriser Chapote à publier sur votre compte.')}
            </p>
          </Card>
        ) : (
          <div className="col" style={{ gap: 12 }}>
            {accounts.data.map(acc => (
              <Card key={acc.id}>
                <div data-testid="tiktok-account" style={{ display: 'flex', alignItems: 'center', gap: 14, flexWrap: 'wrap' }}>
                  {acc.avatar_url
                    ? <img src={acc.avatar_url} alt="" width={48} height={48} referrerPolicy="no-referrer"
                           style={{ borderRadius: '50%', objectFit: 'cover', flexShrink: 0 }} />
                    : <div style={{ width: 48, height: 48, borderRadius: '50%', background: 'var(--line, #e5e7eb)', flexShrink: 0 }} />}
                  <div style={{ flex: 1, minWidth: 180 }}>
                    <div style={{ fontWeight: 600, fontSize: 15 }}>
                      {acc.display_name || t('Compte TikTok')}
                      {acc.username && <span className="muted" style={{ fontWeight: 500 }}> @{acc.username}</span>}
                    </div>
                    <div style={{ display: 'flex', gap: 6, marginTop: 6, flexWrap: 'wrap' }}>
                      {acc.needs_reconnect
                        ? <Chip tone="warn">{t('À reconnecter')}</Chip>
                        : <Chip tone="go">{t('Connecté')}</Chip>}
                      {acc.sandbox && <Chip tone="info">{t('Sandbox')}</Chip>}
                      {!acc.can_publish && !acc.can_upload && <Chip tone="danger">{t('Autorisations de publication manquantes')}</Chip>}
                    </div>
                  </div>
                  <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                    {acc.needs_reconnect ? (
                      <Btn kind="soft" onClick={() => connect(!!acc.sandbox)} disabled={!enabled || busy !== null}>{t('Reconnecter')}</Btn>
                    ) : (acc.can_publish || acc.can_upload) && enabled && (
                      <Link to={composeHref(acc)} className="btn btn-primary" style={{ textDecoration: 'none' }}>
                        {t('Publier une vidéo')}
                      </Link>
                    )}
                    {acc.can_disconnect && (
                      <Btn kind="ghost" onClick={() => disconnect(acc)} disabled={busy !== null}>
                        {busy === `acc-${acc.id}` ? t('Déconnexion…') : t('Déconnecter')}
                      </Btn>
                    )}
                  </div>
                </div>
                {acc.needs_reconnect && (
                  <div style={{ marginTop: 10 }}>
                    <InfoBox tone="warn">{t("L'autorisation TikTok de ce compte a expiré ou a été révoquée : reconnectez-le pour publier.")}</InfoBox>
                  </div>
                )}
                {!acc.needs_reconnect && !!acc.insights?.length && enabled && (
                  <div style={{ marginTop: 14, borderTop: '1px solid var(--line, #eee)', paddingTop: 14 }}>
                    <AccountInsights accountId={acc.id} />
                  </div>
                )}
              </Card>
            ))}
          </div>
        )}
        <p className="muted" style={{ fontSize: 12.5, margin: '10px 0 0' }}>{t(TXT.otherAccount)}</p>
      </div>

      {/* Historique */}
      <div>
        <h3 style={{ fontSize: 15, margin: '0 0 10px' }}>{t('Historique des publications')}</h3>
        {posts.error ? (
          <ErrorRetry message={posts.error} onRetry={posts.reload} title={t("Impossible de charger l'historique")} />
        ) : !posts.data?.length ? (
          <Card><p className="muted" style={{ margin: 0, fontSize: 13.5 }}>{t("Aucune publication pour l'instant.")}</p></Card>
        ) : (
          <Card nopad>
            <div className="table-scroll">
              <table className="kc">
                <thead>
                  <tr><th>{t('Date')}</th><th>{t('Compte')}</th><th>{t('Vidéo')}</th><th>{t('Mode')}</th><th>{t('Statut')}</th></tr>
                </thead>
                <tbody>
                  {posts.data.map(p => (
                    <tr key={p.id} data-testid="tiktok-post">
                      <td style={{ whiteSpace: 'nowrap' }}>{fmtDate(p.created_at, lang)}</td>
                      <td>{p.account_name || '—'}</td>
                      <td style={{ maxWidth: 280 }}>
                        <div style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                          {p.title || p.file_name || '—'}
                        </div>
                        {p.privacy_level && <div className="muted" style={{ fontSize: 12 }}>{PRIVACY_LABELS[p.privacy_level] ? t(PRIVACY_LABELS[p.privacy_level]) : p.privacy_level}</div>}
                      </td>
                      <td>{p.mode === 'direct' ? t('Publication directe') : t('Brouillon')}</td>
                      <td>
                        <Chip tone={STATUS_TONES[p.status] || 'info'}>{STATUS_LABELS[p.status] ? t(STATUS_LABELS[p.status]) : p.status}</Chip>
                        {videoUrl(p.account_username, p.post_ids?.[0]) && (
                          <div style={{ fontSize: 12, marginTop: 4 }}>
                            <a href={videoUrl(p.account_username, p.post_ids[0])!} target="_blank" rel="noreferrer">{t('Voir sur TikTok')} ↗</a>
                          </div>
                        )}
                        {p.error_message && <div style={{ fontSize: 12, color: 'var(--danger)', marginTop: 4 }}>{p.error_message}</div>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        )}
      </div>

      <p className="muted" style={{ fontSize: 12.5, margin: 0 }}>
        <Link to="/legal/publisher-cgu">{t("Conditions d'utilisation du module TikTok")}</Link>
        {' · '}<Link to="/legal/publisher-confidentialite">{t('Politique de confidentialité du module TikTok')}</Link>
      </p>
    </div>
  )
}
