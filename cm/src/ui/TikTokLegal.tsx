import { TIKTOK_BC_URL, TIKTOK_MUSIC_URL } from '../lib/format'
import { t } from '../lib/i18n'

/** Mentions de TikTok à accepter avant de publier (contenu de marque ou non). */
export function TikTokLegal({ branded }: { branded: boolean }) {
  return branded
    ? <>{t('En publiant, vous acceptez la')} <a href={TIKTOK_BC_URL} target="_blank" rel="noreferrer">Branded Content Policy</a>{t(' et la ')}<a href={TIKTOK_MUSIC_URL} target="_blank" rel="noreferrer">Music Usage Confirmation</a>{t(' de TikTok.')}</>
    : <>{t('En publiant, vous acceptez la')} <a href={TIKTOK_MUSIC_URL} target="_blank" rel="noreferrer">Music Usage Confirmation</a>{t(' de TikTok.')}</>
}
