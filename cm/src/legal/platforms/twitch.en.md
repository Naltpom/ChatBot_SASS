# Privacy Policy – Twitch (Chapote CM)

*This is a translation; the French version prevails.*

Last updated: December 11, 2026.

This page describes what Chapote CM ([cm.chapote.fr](https://cm.chapote.fr)) does with the data obtained from Twitch when you connect a channel to it. It supplements the [Chapote CM Privacy Policy](/privacy), which remains the reference text for the whole service (account, storage, hosting, processors).

## 1. Purpose

The Twitch channel is used by **Clip Maker**, the Chapote CM app that cuts videos into short clips, open by invitation. Once your channel is connected, Clip Maker lists its clips and past broadcasts, and you can turn them into projects: the best moments are found, reframed vertically and subtitled. The resulting clips can then be scheduled on your networks from Chapote CM, like any other video.

The connection goes through Chapote's Twitch app. **Nothing is published on Twitch**: Chapote CM only reads your channel.

## 2. Permissions requested

When you connect, Twitch shows you the permission requested by Chapote's app:

- `channel:manage:clips`: download your channel's clips to turn them into Clip Maker projects.

With the same token, Chapote CM also reads the channel's public information (profile, list of clips, past broadcasts, current live stream). If you refuse the permission, the channel cannot be connected.

## 3. Data processed

- **Channel**: ID, login, display name, profile picture, affiliate or partner status, permissions granted, time of the last token check.
- **Tokens** issued by Twitch (access token valid for a few hours, refresh token), **stored encrypted**; they are never displayed, never sent to your browser or to the mobile app, and never written to logs. As Twitch requires, each token is checked with Twitch at least once an hour.
- **Lists of clips and past broadcasts** (title, date, duration, thumbnail, views, clip author): read from Twitch when you open them, kept in memory for 2 minutes, **never stored** in the database. The clip download links given by Twitch are temporary and never kept.
- **Clip Maker projects**: the chosen clip or past-broadcast segment, its transcript (made on our servers), the clips produced and their settings.
- **Stream copies** (only if you turn on copying for the channel): each finished past broadcast is copied to our servers, in 1080p at most, to be cut faster.

To choose the best moments and suggest a clip's post texts and thumbnail, Clip Maker may send the segment's transcript, the video's information and a few images taken from the clips to **Claude**, **Anthropic**'s artificial intelligence model, when the Chapote team has turned this setting on; otherwise, this choice is made on our servers.

Chapote CM reads neither your followers, nor your chat, nor your revenue, nor other people's channels.

## 4. Purposes and legal basis

This data is used **only** to provide the service you request: connecting the channel and keeping the connection active, listing its clips and past broadcasts, and turning them into short clips.

Legal basis: **performance of the contract** between you and Chapote CM (Article 6.1.b GDPR), and the authorization you give Twitch yourself when connecting. The data is **neither sold nor rented**, nor used for advertising or profiling. It is only shared with **Twitch**, to read your channel, and, if the setting is on, with **Anthropic** for the analysis described above.

## 5. Retention

- **Tokens**: as long as the channel is connected; deleted on disconnection, and as soon as Chapote CM detects that access was removed from Twitch.
- **Stream copies**: erased after a few days (7 by default), earlier if the reserved space is full (oldest first), and immediately when the channel is disconnected.
- **Clip Maker projects**: each person's most recent projects are kept (40 by default, 20 for those started by an automation), older ones erased automatically; you can delete them at any time.
- **Database backups**: 30 days, then erased.

## 6. Removing access

- **From Chapote CM**: Accounts page → Twitch section → **"Disconnect"**. The token is revoked with Twitch, the channel and its data are deleted from Chapote CM, and its stream copies are erased.
- **From Twitch**: [Settings → Connections](https://www.twitch.tv/settings/connections) → Chapote's app → **Disconnect**. Chapote CM deletes the tokens as soon as it detects the removal, and the channel shows as needing to be reconnected; disconnect it in Chapote CM to delete the rest.

Your clips and past broadcasts stay on Twitch: Chapote CM does not touch them.

## 7. Deleting your data

- **From Chapote CM**: disconnecting deletes the channel, its tokens and its stream copies; Clip Maker projects are deleted from Clip Maker.
- **Delete everything**: Settings → My account → **"Delete my account"**; the authorization is revoked with Twitch and your data is deleted **within 7 days**.

## 8. Your rights

You have the right of **access**, **rectification**, **erasure**, **restriction**, **portability** and **objection** regarding your data. To exercise them: [rgpd@chapote.fr](mailto:rgpd@chapote.fr). You may also lodge a complaint with the **CNIL** ([www.cnil.fr](https://www.cnil.fr)).

## 9. Twitch terms and policy

When you connect a channel, you remain bound by Twitch's rules, and Twitch also processes your data on its side:

- [Twitch Terms of Service](https://www.twitch.tv/p/legal/terms-of-service/);
- [Twitch Privacy Notice](https://www.twitch.tv/p/legal/privacy-notice/);
- [Twitch Developer Agreement](https://www.twitch.tv/p/legal/developer-agreement/).

## 10. Contact

Chapote CM is published under the Chapote brand ([legal notice](/mentions-legales)). For any question about this page or your data: [rgpd@chapote.fr](mailto:rgpd@chapote.fr).

See also the Chapote CM [Privacy Policy](/privacy) and [Terms of Use](/terms).
