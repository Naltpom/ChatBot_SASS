import { locale, t } from './i18n'
import { createFormat } from '../core/format.ts'

export {
  METRIC_LABEL, STATUS, TIKTOK_BC_URL, TIKTOK_MUSIC_URL, TIKTOK_PRIVACY, addDays, cap, dayKey, sameDay, startOfWeek, toLocalInput,
} from '../core/format.ts'

export const { num, short, signed, fmtTime, fmtDate, fmtDateTime, fmtDayTime, fmtDuration, fmtSize, relDay, pct, fmtAgo } = createFormat(locale, t)
