// Mise en forme (dans la langue choisie) et libellés communs : façade de core/format.ts et core/dates.ts
// (shared/cm-core/, mêmes règles que l'app), branchée sur la locale et la traduction du site.
import { makeFormat } from './core/format.ts'
import { locale, t } from './i18n'

export const {
  num, short, signed, fmtTime, fmtDate, fmtDateTime, fmtDayTime, fmtDuration, fmtSize, relDay, pct, fmtAgo, greeting, endText,
} = makeFormat({ locale, t })
export { STATUS, TIKTOK_PRIVACY, TIKTOK_MUSIC_URL, TIKTOK_BC_URL, METRIC_LABEL } from './core/format.ts'
export { dayKey, startOfWeek, addDays, sameDay, toLocalInput, cap, frameTime } from './core/dates.ts'
