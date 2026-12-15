// Chaînes Twitch de la personne (docs/CM.md, « Twitch ») : session normale, accès de Clip Maker. Connectées dans
// Mes réseaux, lues par Clip Maker.
import { call } from './http'
import { twitchAccountsPath, twitchOAuthPath } from '../core/socle/api-paths.ts'
import type { TwitchAccounts } from '../core/socle/twitch.ts'

export const getTwitchAccounts = () => call<TwitchAccounts>(twitchAccountsPath())
export const startTwitchOAuth = () => call<{ authorize_url: string }>(twitchOAuthPath('start'), { method: 'POST' })
export const disconnectTwitch = (id: number) => call<{ ok: boolean }>(twitchAccountsPath(id), { method: 'DELETE' })
