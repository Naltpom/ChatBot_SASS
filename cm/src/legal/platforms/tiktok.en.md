# Privacy Policy – TikTok (Chapote CM)

*This is a translation; the French version prevails.*

Last updated: December 11, 2026.

This page describes what Chapote CM ([cm.chapote.fr](https://cm.chapote.fr)) does with the data obtained from TikTok when you connect an account to it. It supplements the [Chapote CM Privacy Policy](/privacy), which remains the reference text for the whole service (account, storage, hosting, processors).

## 1. Purpose

Chapote CM lets you connect your own TikTok accounts and send them the videos you schedule, at the time you choose, from a single screen alongside your other networks.

The connection goes through the TikTok app **"Chapote Publisher"**, published for Chapote CM, with TikTok Login Kit and the Content Posting API. Chapote CM only sends what you or a member of your team scheduled; it never publishes anything on its own.

**Before TikTok's audit.** Direct, public posting requires an audit by TikTok; its status is shown at the top of this page. Until it is approved:

- as a **draft**, the video arrives in the inbox of your TikTok app: you add the caption there (Chapote CM gives it to you to copy) and publish it from the app;
- as a **direct post**, TikTok only accepts the "Only me" visibility: the video is published **privately**. If you asked for it, a direct post refused by TikTok is sent as a draft instead.

A video scheduled by an automation, with nobody to choose its visibility at posting time, is always sent as a draft, as TikTok's content sharing rules require. Chapote CM makes no promise about when the audit will end.

## 2. Permissions requested

When you connect, TikTok shows you the permissions requested by "Chapote Publisher":

- `user.info.basic`: read the app-scoped account ID, display name and profile picture;
- `video.upload`: send a video as a draft to the inbox of your TikTok app;
- `video.publish`: publish a video directly, with the visibility and settings you choose (comments, duets, stitches, branded content, AI-generated content).

Three read permissions are only requested once approved by TikTok; until they are, Chapote CM reads no figures from your account:

- `user.info.profile`: read the username, bio, verified badge and profile link;
- `user.info.stats`: read the account's follower, following, like and video counts;
- `video.list`: read the list of your recent public videos with their views, likes, comments and shares.

If you refuse a permission, the feature that depends on it does not work for that account (for example, without `video.upload`, no draft can be sent); reconnecting the account lets you grant it.

## 3. Data processed

- **Account**: app-scoped ID (`open_id`), display name, username (returned by TikTok at posting time), profile picture, permissions granted.
- **Tokens** issued by TikTok (access token valid for 24 hours, refresh token valid for one year), **stored encrypted**; they are never displayed, never sent to your browser or to the mobile app, and never written to logs.
- **Posting information** read from TikTok before each upload: visibility options offered for the account, maximum video duration, settings turned off by the creator, and whether the account can post at that moment.
- **Content you publish**: video, caption, hashtags, settings, scheduled time, team member who created the post, status returned by TikTok and ID of the published video. For the upload, TikTok downloads the video from Chapote CM through a **private link**, valid only during the upload, or receives it in chunks; the temporary copy prepared for TikTok is erased once the upload is over.
- **Figures** (only if `user.info.stats` or `video.list` is granted): followers, likes and video count of the account; views, likes, comments and shares of its recent public videos, collected regularly.

Chapote CM reads neither your TikTok comments nor your messages (TikTok does not give apps like Chapote CM access to them), nor your follower list, nor other people's accounts.

## 4. Purposes and legal basis

This data is used **only** to provide the service you request: connecting the account and keeping the connection active, sending your videos according to TikTok's rules, showing the schedule and status of your posts and, if TikTok has approved it, their figures.

Legal basis: **performance of the contract** between you and Chapote CM (Article 6.1.b GDPR), and the authorization you give TikTok yourself when connecting. The data is **neither sold nor rented**, nor used for advertising, profiling or training artificial intelligence models. It is only shared with **TikTok**, the necessary recipient of your posts.

## 5. Retention

- **Tokens**: as long as the account is connected; deleted immediately on disconnection, and as soon as Chapote CM detects that access was removed from TikTok.
- **Post files**: according to the storage rules of the [Privacy Policy](/privacy#retention-periods) (space quota and retention chosen in Settings → Storage).
- **Post history**: 12 months.
- **Disconnected account**: its posts and collected figures are kept, hidden, and restored if you reconnect it, until "Delete data" (Accounts page) or the deletion of your Chapote CM account.
- **Database backups**: 30 days, then erased.

## 6. Removing access

- **From Chapote CM**: Accounts page → TikTok account → **"Disconnect"**. The authorization is revoked with TikTok, the tokens are deleted immediately and upcoming posts on that account are cancelled.
- **From TikTok**: in the app, Settings and privacy → **Security** → **Authorized apps and services** → "Chapote Publisher" → **Remove access**. Chapote CM deletes the tokens as soon as it detects the removal, and the account shows as needing to be reconnected.

Videos already published and drafts already in your TikTok app stay there: you manage them from TikTok.

## 7. Deleting your data

- **From Chapote CM**: once the account is disconnected, Accounts page → **"Delete data…"** (confirmed by a code sent by email) erases the account, its posts and its figures.
- **Delete everything**: Settings → My account → **"Delete my account"**; the authorization is revoked with TikTok and your data is deleted **within 7 days**.

## 8. Your rights

You have the right of **access**, **rectification**, **erasure**, **restriction**, **portability** and **objection** regarding your data. To exercise them: [rgpd@chapote.fr](mailto:rgpd@chapote.fr). You may also lodge a complaint with the **CNIL** ([www.cnil.fr](https://www.cnil.fr)).

## 9. TikTok terms and policy

When you connect an account, you remain bound by TikTok's rules, and TikTok also processes your data on its side:

- [TikTok Terms of Service](https://www.tiktok.com/legal/terms-of-service);
- [TikTok Privacy Policy](https://www.tiktok.com/legal/privacy-policy);
- [TikTok Community Guidelines](https://www.tiktok.com/community-guidelines).

## 10. Contact

Chapote CM is published under the Chapote brand ([legal notice](/mentions-legales)). For any question about this page or your data: [rgpd@chapote.fr](mailto:rgpd@chapote.fr).

See also the Chapote CM [Privacy Policy](/privacy) and [Terms of Use](/terms).
