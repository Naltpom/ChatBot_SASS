// Fenêtre (i) d'un type de publication : description, plateformes et leurs règles, comptes de la personne.
import { View } from 'react-native'
import type { Account, Config, PostKind } from '../../lib/api'
import type { RuleFormat } from '../../core/post-kinds.ts'
import { num } from '../../lib/format'
import { t } from '../../lib/i18n'
import { Avatar, Row, Sheet, Txt } from '../../ui/kit'
import { space, useTheme } from '../../ui/theme'
import { kindInfo, type RuleLine } from './kind-info'

const FORMAT: RuleFormat = { t, num }

function Rule({ rule }: { rule: RuleLine }) {
  return (
    <Txt small>
      {`• ${rule.text}`}
      {rule.byAccount ? <Txt small muted>{` · ${rule.byAccount}`}</Txt> : null}
    </Txt>
  )
}

export function KindInfoSheet({ visible, kind, config, accounts, onClose }:
  { visible: boolean; kind: PostKind; config: Config | null; accounts: Account[]; onClose: () => void }) {
  const { c } = useTheme()
  const info = kindInfo(kind, config, accounts, FORMAT)
  return (
    <Sheet visible={visible} title={info.label} onClose={onClose}>
      <Txt>{info.description}</Txt>
      <View style={{ gap: space.sm }}>
        <Txt small bold>{t('Plateformes')}</Txt>
        {info.platforms.length ? info.platforms.map(p => (
          <View key={p.platform} style={{ gap: 2 }}>
            <Txt bold>{p.label}</Txt>
            {p.rules.map((r, i) => <Rule key={i} rule={r} />)}
          </View>
        )) : <Txt small muted>{t('Aucune plateforme ne propose ce type pour l’instant.')}</Txt>}
        {info.upload ? <Txt small muted>{info.upload.text}</Txt> : null}
      </View>
      <View style={{ gap: space.sm }}>
        <Txt small bold>{t('Vos comptes')}</Txt>
        {info.accounts.length ? info.accounts.map(({ account: a, reason }) => (
          <Row key={`${a.platform}:${a.id}`} gap={space.sm}>
            <View style={{ opacity: reason ? 0.4 : 1 }}><Avatar src={a.avatar_url} name={a.name} platform={a.platform} size={32} /></View>
            <View style={{ flex: 1, minWidth: 0 }}>
              <Txt small bold numberOfLines={1} color={reason ? c.faint : c.text}>{a.name || a.platform}</Txt>
              {reason ? <Txt size={12} muted>{reason}</Txt> : null}
            </View>
          </Row>
        )) : <Txt small muted>{t('Aucun compte où vous pouvez publier.')}</Txt>}
      </View>
    </Sheet>
  )
}
