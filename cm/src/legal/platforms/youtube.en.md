# Privacy Policy – YouTube (Chapote CM)

*This is a translation; the French version prevails.*

Last updated: December 11, 2026.

This page describes what Chapote CM ([cm.chapote.fr](https://cm.chapote.fr)) does with the data obtained from Google and YouTube when you connect a channel to it. It supplements the [Chapote CM Privacy Policy](/privacy), which remains the reference text for the whole service (account, storage, hosting, processors).

**Chapote CM uses YouTube API Services.** By connecting a channel, you also agree to the [YouTube Terms of Service](https://www.youtube.com/t/terms), and your data is also processed under the [Google Privacy Policy](https://policies.google.com/privacy).

## 1. Purpose

Chapote CM lets you connect your own YouTube channels, publish the Shorts and videos you schedule to them at the time you choose, and track their figures from a single screen.

The connection goes through Google sign-in (OAuth 2.0) and the YouTube Data API v3. Chapote CM only publishes what you or a member of your team scheduled; it never publishes anything on its own.

## 2. Permissions requested

When you connect, Google shows you the permissions requested by Chapote CM:

- `https://www.googleapis.com/auth/youtube.upload`: upload the videos you scheduled, with their settings, and set the thumbnail of a long video;
- `https://www.googleapis.com/auth/youtube.readonly`: read the channel's name, ID, handle and picture, the processing status of the videos uploaded by Chapote CM, and the public figures of the channel and its recent videos.

Once approved by Google, the `https://www.googleapis.com/auth/youtube.force-ssl` permission is **requested alone**, instead of the two above, which it covers (least privilege). It is also used to read the comments on your recent videos, post your replies and hide the ones you choose; add a video to your playlists and post its first comment; upload its captions; and, for a video uploaded by Chapote CM before its release, apply your changes or remove it if you cancel the post. A channel connected with the two permissions above keeps them until you reconnect it.

One optional permission is only requested if Chapote CM turns it on:

- `https://www.googleapis.com/auth/yt-analytics.readonly`: read the detailed statistics of a video (retention, average view duration, traffic sources) when you open them.

If you refuse a permission, the feature that depends on it does not work for that channel (for example, without `youtube.upload`, nothing can be published); reconnecting the channel lets you grant it.

## 3. Data processed

- **Channel**: ID, name, handle (@), picture address, permissions granted, whether it may upload long videos.
- **Tokens** issued by Google (access token valid for one hour, refresh token), **stored encrypted**; they are never displayed, never sent to your browser or to the mobile app, and never written to logs.
- **Content you publish**: video, cover, title, description, tags, category, languages, visibility, release time, YouTube settings (made for kids, altered or synthetic content, subscriber notification, license, embedding, product placement…), playlists, first comment, captions, team member who created the post, video ID and link returned by YouTube.
- **Figures**: the channel's subscribers, views and video count; for its recent videos, title, link, thumbnail, date, duration, views, likes and comment count, collected regularly, including for videos published outside Chapote CM.
- **Comments** (with `youtube.force-ssl`): for videos from the last 30 days, text, author name and channel ID, date, like count, replies, and what you do with them in Chapote CM (reply, hide, labels).
- **Detailed statistics** (with `yt-analytics.readonly`): read from YouTube when you open them, kept in memory for 30 minutes, **never stored** in the database.

Chapote CM does not read your subscriber list, your other Google services or other people's channels.

## 4. Purposes, legal basis and limited use

This data is used **only** to provide the service you request: connecting the channel and keeping the connection active, publishing your videos, showing the schedule, status and figures of your posts, and handling their comments.

Legal basis: **performance of the contract** between you and Chapote CM (Article 6.1.b GDPR), and the authorization you give Google yourself when connecting.

Chapote CM's use and transfer to any other app of information received from Google APIs adheres to the [Google API Services User Data Policy](https://developers.google.com/terms/api-services-user-data-policy), **including the Limited Use requirements**. In particular, this data is **neither sold nor rented**, nor used for advertising, profiling or training artificial intelligence models; it is only shared with **Google / YouTube**, the necessary recipient of your posts; and nobody reads it, except with your express consent, for security (investigating abuse) or to comply with the law.

## 5. Retention

- **Tokens**: as long as the channel is connected; deleted immediately on disconnection, and as soon as Chapote CM detects that access was removed from your Google account.
- **Post files**: according to the storage rules of the [Privacy Policy](/privacy#retention-periods) (space quota and retention chosen in Settings → Storage).
- **Post history**: 12 months. **Collected comments**: 12 months at most.
- **Disconnected channel**: its collected videos, comments and figures are **deleted within the hour** after disconnection (Google's rules require 7 days at most).
- **Database backups**: 30 days, then erased.

## 6. Removing access

- **From Chapote CM**: Accounts page → YouTube channel → **"Disconnect"**. Videos uploaded ahead and not yet released are removed from YouTube, the authorization is revoked with Google, the tokens are deleted immediately and upcoming posts on that channel are cancelled.
- **From your Google account**: the [third-party apps with access to your account](https://myaccount.google.com/permissions) page → Chapote → **Remove access**. Chapote CM deletes the tokens as soon as it detects the removal, and the channel shows as needing to be reconnected; disconnect it in Chapote CM to have its collected data deleted.

Videos already released stay on your channel: you manage them from YouTube Studio.

## 7. Deleting your data

- **From Chapote CM**: disconnecting already deletes the channel's collected videos, comments and figures; Accounts page → **"Delete data…"** (confirmed by a code sent by email) then erases the channel and the history of its posts.
- **Delete everything**: Settings → My account → **"Delete my account"**; the authorization is revoked with Google and your data is deleted **within 7 days**.

## 8. Your rights

You have the right of **access**, **rectification**, **erasure**, **restriction**, **portability** and **objection** regarding your data. To exercise them: [rgpd@chapote.fr](mailto:rgpd@chapote.fr). You may also lodge a complaint with the **CNIL** ([www.cnil.fr](https://www.cnil.fr)).

## 9. YouTube and Google terms and policies

When you connect a channel, you remain bound by the rules of YouTube and Google, which also process your data on their side:

- [YouTube Terms of Service](https://www.youtube.com/t/terms);
- [Google Privacy Policy](https://policies.google.com/privacy);
- [Revoke Chapote CM's access to your Google account](https://myaccount.google.com/permissions);
- [Google API Services User Data Policy](https://developers.google.com/terms/api-services-user-data-policy).

## 10. Contact

Chapote CM is published under the Chapote brand ([legal notice](/mentions-legales)). For any question about this page or your data: [rgpd@chapote.fr](mailto:rgpd@chapote.fr).

See also the Chapote CM [Privacy Policy](/privacy) and [Terms of Use](/terms).
