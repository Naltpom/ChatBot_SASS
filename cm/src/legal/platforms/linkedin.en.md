# Privacy Policy – LinkedIn (Chapote CM)

*This is a translation; the French version prevails.*

Last updated: December 11, 2026.

This page describes what Chapote CM ([cm.chapote.fr](https://cm.chapote.fr)) does with the data obtained from LinkedIn when you connect a profile to it. It supplements the [Chapote CM Privacy Policy](/privacy), which remains the reference text for the whole service (account, storage, hosting, processors).

## 1. Purpose

Chapote CM lets you connect your **personal** LinkedIn profile and publish the content you schedule to it, at the time you choose: text, one image, several images, videos and PDF documents.

The connection goes through Chapote's LinkedIn app, with the LinkedIn products "Sign In with LinkedIn using OpenID Connect" and "Share on LinkedIn". Chapote CM only publishes what you or a member of your team scheduled; it never publishes anything on its own.

**Statistics**: Chapote CM reads **no statistics** from your LinkedIn posts for now. This access requires approval by LinkedIn, which is pending; no date has been announced.

## 2. Permissions requested

When you connect, LinkedIn shows you the permissions requested by Chapote's app:

- `openid` and `profile`: identify you and read your profile name, the address of its picture and the app-scoped member ID;
- `email`: LinkedIn sends your profile's email address at sign-in; Chapote CM **never stores** it;
- `w_member_social`: publish on your behalf on your profile. This permission is write-only: it does not allow reading your posts, their comments or their figures.

If you refuse a permission, the feature that depends on it does not work for that profile (without `w_member_social`, nothing can be published); reconnecting the profile lets you grant it.

## 3. Data processed

- **Profile**: name, address of the picture at LinkedIn, app-scoped member ID (from which the post author, `urn:li:person:…`, is built), permissions granted.
- **Tokens** issued by LinkedIn (access token valid for 60 days; refresh token only if LinkedIn issues one to the app), with their expiry date, **stored encrypted**; they are never displayed, never sent to your browser or to the mobile app, and never written to logs.
- **Content you publish**: text, images (with their alternative text), video, PDF document and its title, hashtags, scheduled time, team member who created the post, post ID returned by LinkedIn. Chapote CM itself uploads the files to LinkedIn at posting time.

At each regular check, Chapote CM reads your profile's name and picture again, which also lets it see whether access was removed. It reads neither your posts, nor your comments, nor your statistics, nor your connections, nor your messages.

## 4. Purposes and legal basis

This data is used **only** to provide the service you request: connecting the profile and keeping the connection active, publishing your content, and showing the schedule and status of your posts.

Legal basis: **performance of the contract** between you and Chapote CM (Article 6.1.b GDPR), and the authorization you give LinkedIn yourself when connecting. The data is **neither sold nor rented**, nor used for advertising, profiling or training artificial intelligence models. It is only shared with **LinkedIn**, the necessary recipient of your posts.

## 5. Retention

- **Tokens**: as long as the profile is connected; deleted immediately on disconnection, and as soon as Chapote CM detects that access was removed from LinkedIn.
- **Email address** sent by LinkedIn: never stored.
- **Post files**: according to the storage rules of the [Privacy Policy](/privacy#retention-periods) (space quota and retention chosen in Settings → Storage).
- **Post history**: 12 months.
- **Disconnected profile**: kept, hidden, and restored if you reconnect it, until "Delete data" (Accounts page) or the deletion of your Chapote CM account.
- **Database backups**: 30 days, then erased.

## 6. Removing access

- **From Chapote CM**: Accounts page → LinkedIn profile → **"Disconnect"**. The tokens are deleted immediately and upcoming posts on that profile are cancelled.
- **From LinkedIn**: Settings → Data privacy → Other applications → **Permitted services** → remove Chapote's app. Chapote CM deletes the tokens as soon as it detects the removal, and the profile shows as needing to be reconnected.

Posts already live stay on your LinkedIn profile: you manage them from LinkedIn.

## 7. Deleting your data

- **From Chapote CM**: once the profile is disconnected, Accounts page → **"Delete data…"** (confirmed by a code sent by email) erases the profile and the history of its posts.
- **Delete everything**: Settings → My account → **"Delete my account"**; your data is deleted **within 7 days**.

## 8. Your rights

You have the right of **access**, **rectification**, **erasure**, **restriction**, **portability** and **objection** regarding your data. To exercise them: [rgpd@chapote.fr](mailto:rgpd@chapote.fr). You may also lodge a complaint with the **CNIL** ([www.cnil.fr](https://www.cnil.fr)).

## 9. LinkedIn terms and policy

When you connect a profile, you remain bound by LinkedIn's rules, and LinkedIn also processes your data on its side:

- [LinkedIn User Agreement](https://www.linkedin.com/legal/user-agreement);
- [LinkedIn Privacy Policy](https://www.linkedin.com/legal/privacy-policy);
- [LinkedIn API Terms of Use](https://www.linkedin.com/legal/l/api-terms-of-use).

## 10. Contact

Chapote CM is published under the Chapote brand ([legal notice](/mentions-legales)). For any question about this page or your data: [rgpd@chapote.fr](mailto:rgpd@chapote.fr).

See also the Chapote CM [Privacy Policy](/privacy) and [Terms of Use](/terms).
