// Registre des plateformes de l'app, partie écrans : ce qui a besoin de React Native pour chaque plateforme
// (panneau d'options du Composer, mention légale, carte « Publication » de la fiche du compte, textes traduits du
// choix des comptes). Les données pures (logo, couleurs, textes, règles du Composer) sont dans lib/platforms.ts,
// testé avec Node ; une plateforme a une entrée dans chacun des deux fichiers (Record<Platform, …> : TypeScript
// refuse un oubli).
import type { ComponentType, ReactElement } from 'react'
import { Pressable, Switch, Text, View } from 'react-native'
import { setYoutubeAccount, PLATFORM_LABEL, type Account, type Config, type PostKind } from './api'
import type { ManagedAccount } from './api-accounts'
import { TIKTOK_BC_URL, TIKTOK_MUSIC_URL, TIKTOK_PRIVACY } from './format'
import { locale, t } from './i18n'
import { Field, Row, Txt } from '../ui/kit'
import { space, useTheme } from '../ui/theme'
import { accKey, FB_FORMAT_LABEL, KIND_LABEL, THREADS_REPLY_LABEL } from '../apps/content/planning/compose'
import { openLink } from '../ui/open-link'
import { Choice } from '../apps/content/planning/ui'
import { FacebookPanel, InstaPanel, PodcastPanel, ThreadsPanel, TikTokPanel, YouTubePanel, type Common, type Media } from '../apps/content/planning/Panels'
import { EPISODE_TYPE_LABEL } from '../core/apps/content/composer/podcast.ts'
import { visibilityLabel } from '../core/socle/youtube.ts'
import { LINKEDIN_POLL_DURATIONS, LINKEDIN_VISIBILITY_LABEL, youtubeFormat, type CreatorState, type LinkedInPollDuration, type FacebookOpts, type InstaOpts, type LinkedInOpts, type LinkedInVisibility, type Opts, type Platform,
  type PodcastOpts, type ThreadsOpts, type TikTokOpts, type YouTubeOpts } from './platforms'

/** Ce que le Composer donne au panneau d'options d'un compte. */
export interface PanelProps {
  account: Account; o: Opts; set: (patch: Partial<Opts>) => void; busy: boolean
  /** Options du compte lues chez la plateforme (TikTok). */
  ci: CreatorState | undefined
  media: Media; common: Common; kind: PostKind; config: Config | null
  /** Image de couverture envoyée à part (Instagram ; miniature d'une vidéo YouTube longue). */
  cover: { uri: string | null; pick: () => void; remove: () => void; fromDrive: boolean }
}
/** Vidéo choisie dans le Composer (durée en secondes, null : pas encore connue). */
export interface VideoContext { duration: number | null; config: Config | null }
/** Ce que la fiche du compte donne à la carte « Publication ». */
export interface SheetPublicationProps {
  a: ManagedAccount; org: number | null; manage: boolean; busy: string | null
  run: (id: string, fn: () => Promise<unknown>, ok: string) => void
}

export interface PlatformUi {
  /** Complément du nom dans le choix des comptes (« · Short »). */
  detail: (a: Account, video: VideoContext) => string
  /** Réglages choisis, en quelques mots (liste des comptes de l'étape 2). */
  summary: (o: Opts, kind: PostKind) => string
  /** Panneau d'options du compte (étape des réglages, fenêtre de validation). */
  panel: (p: PanelProps) => ReactElement
  /** Mention sous le Composer quand au moins un compte de ce réseau est choisi (après l'étape 1). */
  LegalNotice?: ComponentType<{ accounts: Account[]; opts: Record<string, Opts | undefined> }>
  /** Carte « Publication » de la fiche du compte. */
  SheetPublication?: ComponentType<SheetPublicationProps>
}

export const PLATFORM_UI: Record<Platform, PlatformUi> = {
  tiktok: {
    detail: a => (a.can_direct === false ? ` · ${t('brouillon dans l’app')}` : ''),
    summary: o => {
      const tk = o as TikTokOpts
      return tk.mode === 'draft' ? t('brouillon dans l’app') : `${t('publication directe')}${tk.privacy ? ` · ${(TIKTOK_PRIVACY[tk.privacy] ? t(TIKTOK_PRIVACY[tk.privacy]) : tk.privacy).toLowerCase()}` : ''}`
    },
    panel: p => <TikTokPanel account={p.account} o={p.o as TikTokOpts} ci={p.ci} busy={p.busy} set={p.set} media={p.media} common={p.common} image={p.cover} kind={p.kind} />,
    LegalNotice: TikTokLegal,
    SheetPublication: ({ a }) => (
      <Txt small>{t('Publication directe : {v}', { v: a.can_direct ? t('oui') : t('non') })} · {t('Brouillons : {v}', { v: a.can_draft ? t('oui') : t('non') })}</Txt>
    ),
  },
  youtube: {
    detail: (_a, v) => ` · ${t(youtubeFormat(v.duration, v.config))}`,
    summary: o => {
      const y = o as YouTubeOpts
      return `${t(visibilityLabel(y.visibility))}${y.kids === 'yes' ? ` · ${t('pour enfants')}` : ''}`
    },
    panel: p => <YouTubePanel o={p.o as YouTubeOpts} busy={p.busy} set={p.set} common={p.common} config={p.config}
      duration={p.media.duration} cover={p.cover} />,
    SheetPublication: YouTubePublicDomain,
  },
  instagram: {
    detail: a => ` · Reel${a.mode === 'routine' ? ' · routine' : ''}`,
    summary: (o, kind) => (kind === 'story' ? t('Story (24 h, sans légende)') : (o as InstaOpts).feed ? t('Reel + fil') : t('Reel seulement')),
    panel: p => p.kind === 'story'
      ? <Txt small muted>{t('La story reste visible 24 h. Instagram ne permet ni légende ni sticker (lien, sondage, lieu, mention) par une application : ajoutez-les depuis l’app Instagram si besoin.')}</Txt>
      : <InstaPanel o={p.o as InstaOpts} busy={p.busy} set={p.set} media={p.media} common={p.common} canTrial={p.account.mode !== 'routine'} image={p.cover} />,
  },
  threads: {
    detail: () => '',
    summary: o => t('Réponses : {who}', { who: t(THREADS_REPLY_LABEL[(o as ThreadsOpts).replyControl] || 'Tout le monde').toLowerCase() }),
    panel: p => <ThreadsPanel o={p.o as ThreadsOpts} busy={p.busy} set={p.set} common={p.common} kind={p.kind} max={p.config?.threads_text_max || 500}
      shareScope={!(p.account.missing_scopes || []).includes('threads_share_to_instagram')} />,
  },
  facebook: {
    detail: () => ` · ${t('Page')}`,
    summary: (o, kind) => (kind === 'video' ? t(FB_FORMAT_LABEL[(o as FacebookOpts).format]) : `${t('Page Facebook')} · ${t(KIND_LABEL[kind]).toLowerCase()}`),
    panel: p => p.kind === 'story'
      ? <Txt small muted>{t('La story reste visible 24 h, sans texte : Facebook n’en accepte pas par l’API.')}</Txt>
      : <FacebookPanel o={p.o as FacebookOpts} busy={p.busy} set={p.set} common={p.common} kind={p.kind} max={p.config?.facebook_description_max || 5000} />,
  },
  podcast: {
    detail: () => ` · ${t('Épisode')}`,
    summary: o => {
      const pd = o as PodcastOpts
      return [pd.episode.trim() ? t('Épisode {n}', { n: pd.episode.trim() }) : '', t(EPISODE_TYPE_LABEL[pd.type]).toLowerCase()].filter(Boolean).join(' · ')
    },
    panel: p => <PodcastPanel o={p.o as PodcastOpts} busy={p.busy} set={p.set} common={p.common} />,
  },
  linkedin: {
    detail: () => '',
    summary: o => t('Visible par : {who}', { who: t(LINKEDIN_VISIBILITY_LABEL[(o as LinkedInOpts).visibility]).toLowerCase() }),
    panel: p => <LinkedInPanel o={p.o as LinkedInOpts} busy={p.busy} set={p.set} common={p.common} kind={p.kind} max={p.config?.linkedin_text_max || 3000} />,
  },
}

/** LinkedIn : texte propre (déjà rempli avec le texte commun), qui peut voir la publication, texte alternatif d'une
 *  image, titre d'un document (celui de la publication). */
function LinkedInPanel({ o, busy, set, common, kind, max }: { o: LinkedInOpts; busy: boolean; set: (p: Partial<LinkedInOpts>) => void
  common: Common; kind: PostKind; max: number }) {
  const { c } = useTheme()
  const base = common.caption || common.title
  const shown = o.text || base
  const own = !!o.text && o.text !== base
  return (
    <View style={{ gap: space.sm }}>
      <View style={{ gap: 6 }}>
        <Field label={t('Texte LinkedIn')} value={shown} onChangeText={v => set({ text: v === base ? '' : v })} maxLength={max} editable={!busy} multiline
          placeholder={t('Le texte de la publication')}
          hint={t(own ? '{n} / {max} · propre à ce réseau' : '{n} / {max} · le texte commun', { n: shown.length.toLocaleString(locale()), max: max.toLocaleString(locale()) })} />
        {own ? (
          <Pressable onPress={() => set({ text: '' })} disabled={busy} accessibilityRole="button" style={{ minHeight: 36, justifyContent: 'center' }}>
            <Txt small bold color={c.accent}>{t('Reprendre le texte commun')}</Txt>
          </Pressable>
        ) : null}
      </View>
      <Choice label={t('Visible par')} value={o.visibility} disabled={busy} onChange={v => set({ visibility: v })}
        options={(['PUBLIC', 'CONNECTIONS'] as const).map(v => [v, t(LINKEDIN_VISIBILITY_LABEL[v])] as [LinkedInVisibility, string])} />
      {kind === 'image' ? (
        <Field label={t('Texte alternatif (facultatif)')} value={o.alt} editable={!busy} onChangeText={v => set({ alt: v })} maxLength={1000}
          hint={t('Décrit l’image pour les personnes qui ne la voient pas.')} />
      ) : null}
      {kind === 'document' ? <Txt small muted>{t('Titre du document : {title}', { title: common.title.trim() || '—' })}</Txt> : null}
      {kind === 'text' ? (
        <>
          <Field label={t('Lien avec aperçu (facultatif)')} value={o.link || ''} editable={!busy} onChangeText={v => set({ link: v })} placeholder="https://…"
            autoCapitalize="none" keyboardType="url" hint={t('LinkedIn affiche une carte cliquable sous le texte. Il ne lit pas la page : écrivez son titre ici.')} />
          {o.link?.trim() ? (
            <>
              <Field label={t('Titre de l’aperçu')} value={o.linkTitle || ''} editable={!busy} onChangeText={v => set({ linkTitle: v })} maxLength={200} placeholder={common.title} />
              <Field label={t('Description de l’aperçu (facultatif)')} value={o.linkDescription || ''} editable={!busy} onChangeText={v => set({ linkDescription: v })} maxLength={300} />
            </>
          ) : null}
        </>
      ) : null}
      {kind === 'poll' ? (
        <>
          <Choice label={t('Durée du sondage')} value={o.pollDuration || 'THREE_DAYS'} disabled={busy} onChange={v => set({ pollDuration: v })}
            options={LINKEDIN_POLL_DURATIONS.map(([v, l]) => [v, t(l)] as [LinkedInPollDuration, string])} />
          <Txt small muted>{t('La question et les choix sont ceux du sondage ; le texte LinkedIn s’affiche au-dessus.')}</Txt>
        </>
      ) : null}
    </View>
  )
}

/** TikTok : en publiant, on accepte ses règles (Music Usage Confirmation, et Branded Content Policy pour un contenu de marque). */
function TikTokLegal({ accounts, opts }: { accounts: Account[]; opts: Record<string, Opts | undefined> }) {
  const { c } = useTheme()
  const branded = accounts.some(a => { const o = opts[accKey(a)] as TikTokOpts | undefined; return o?.mode === 'direct' && o.commercial && o.branded })
  return (
    <Txt size={12} muted>
      {t('En publiant, vous acceptez')}{' '}
      {branded ? <><Text style={{ color: c.accent }} onPress={() => openLink(TIKTOK_BC_URL)} accessibilityRole="link">{t('la Branded Content Policy')}</Text>{t(' et ')}</> : null}
      <Text style={{ color: c.accent }} onPress={() => openLink(TIKTOK_MUSIC_URL)} accessibilityRole="link">{t('la Music Usage Confirmation')}</Text>{t(' de TikTok.')}
      {' '}{t('Le traitement peut prendre quelques minutes avant que la vidéo soit visible.')}
    </Txt>
  )
}

/** YouTube : n'accepter que des œuvres du domaine public (évite les réclamations de droits d'auteur). */
function YouTubePublicDomain({ a, org, manage, busy, run }: SheetPublicationProps) {
  const { c } = useTheme()
  return (
    <Row style={{ justifyContent: 'space-between' }}>
      <View style={{ flex: 1 }}>
        <Txt small bold>{t('N’accepter que le domaine public')}</Txt>
        <Txt small muted>{t('Refuse les vidéos marquées « Œuvre protégée » ou « Droits inconnus », pour éviter les réclamations de droits d’auteur.')}</Txt>
      </View>
      <Switch value={!!a.public_domain_only} disabled={!manage || busy === 'pd'} trackColor={{ true: c.primary }}
        accessibilityLabel={t('N’accepter que le domaine public')}
        onValueChange={v => run('pd', () => setYoutubeAccount(org, a.id, { public_domain_only: v }),
          v ? t('Cette chaîne n’accepte plus que des œuvres du domaine public.') : t('Réglage « domaine public seulement » retiré.'))} />
    </Row>
  )
}

/** Partie écrans du Composer pour une plateforme. Plateforme inconnue de l'app (serveur plus récent) : celle
 *  d'Instagram, comme ses réglages (planning/compose.ts) et la dernière branche des anciens `if`. */
export const composerUi = (p: string): PlatformUi => (PLATFORM_UI as Record<string, PlatformUi | undefined>)[p] ?? PLATFORM_UI.instagram

/** Nom de la plateforme et son complément (« YouTube · Short », « YouTube · Vidéo »), pour le choix des comptes du Composer. */
export const accountDetail = (a: Account, video: VideoContext) =>
  `${PLATFORM_LABEL[a.platform]}${(PLATFORM_UI as Record<string, PlatformUi | undefined>)[a.platform]?.detail(a, video) ?? ''}`
