# Privacy Policy – Chapote CM (cm.chapote.fr)

*This is a translation; the French version prevails.*

Last updated: December 11, 2026.

Chapote CM ([cm.chapote.fr](https://cm.chapote.fr)) is Chapote's social media management tool: scheduling and publishing your videos (and, on Threads, Facebook Pages and LinkedIn, your images and text posts) on TikTok, YouTube, Instagram, Threads, Facebook and LinkedIn, tracking their statistics and comments, hosting the RSS feed of your podcasts and connecting a Twitch channel so that Clip Maker can read its clips and streams. Post files are stored by Chapote; accounts that have already linked a Google Drive can keep archiving their content there. It shares the account and infrastructure of [chapote.fr](https://chapote.fr). This policy describes the data processed by Chapote CM, in accordance with the **GDPR** (Regulation (EU) 2016/679) and the French Data Protection Act (loi Informatique et Libertés).

## 1. Data controller

- **Nathan Provost**, an individual (private person, not registered in the French national business register), publisher of the service under the Chapote brand.
- Address: 1 rue du Danube, 78990 Élancourt, France.
- Contact: [rgpd@chapote.fr](mailto:rgpd@chapote.fr).

## 2. Data collected

- **Account**: name, email address, password (stored hashed), space and team, members' roles.
- **Connected social media accounts** (TikTok, YouTube, Instagram, Threads, Facebook Pages): identifier, name, username, picture; for a Facebook Page, its name, category, the person's role on the Page and the (app-scoped) identifier of the person who connected it; **OAuth tokens** issued by each platform (Page token for Facebook).
- **Connected Twitch channels** (Clip Maker): channel identifier and username, display name, profile picture, affiliate or partner status, permissions granted, **OAuth tokens** issued by Twitch; the channel's clips and past broadcasts are read from Twitch and, if stream copying is turned on, finished broadcasts are copied to our servers to be cut.
- **Connected LinkedIn profiles** (personal profile): name, address of the profile picture at LinkedIn, app-scoped member identifier (from which the author of posts, `urn:li:person:…`, is derived), permissions granted, **OAuth tokens** issued by LinkedIn (access token valid for 60 days, and refresh token if LinkedIn issues one) and their expiry dates. Chapote CM does not read the profile's posts, comments, statistics, connections or messages.
- **Podcast shows**: title, subtitle, description, author, owner name and email address, language, categories, website, copyright, image, the show's addresses on listening platforms; for each episode, audio, title, description, image, transcript, numbers and dates. This information, except the addresses on the platforms, is published in the show's public RSS feed (an episode's, once the episode is published).
- **Podcast listens**: for each listen to an episode, the episode, the date and time, and the recognized listening app (Spotify, Apple Podcasts… or "other"). To count the same person only once over 24 hours, a **fingerprint** (SHA-256) of their IP address and browser is computed with a random daily salt; the IP address is never stored in clear, the fingerprint is erased after 48 hours and each salt after 2 days.
- **Google Drive connection** (optional, only for accounts that have already linked one): email address of the connected Google account, OAuth refresh **token**, identifiers of the folders and files created by Chapote CM.
- **Published content**: videos, images, audio, PDF documents (LinkedIn), covers, titles, captions, hashtags, publishing settings, scheduled dates, links and identifiers of posts returned by the platforms, history.
- **Statistics and comments** on the posts of the connected accounts, where the platform allows it.
- **Storage activity log**: for each file uploaded or deleted, its size, its type (video, image, audio, other), its origin (post, library, draft…), the time, the space concerned and the person who triggered it (section 7).
- **Audience measurement** of the website and the mobile app: section 10.
- **Technical data**: connection and error logs (without any token or password); when the account is created, the fraud prevention record (section 3) and bot verification data (section 5).

## 3. Purposes and legal basis

This data is used **solely** to provide the service requested by the user: signing in, linking their accounts, scheduling and publishing their content, displaying its tracking (status, statistics, comments), storing the files of their posts, publishing the feed of their podcasts, reading the clips and streams of their Twitch channel and, if they have linked a Google Drive, archiving their content there.

Legal basis: **performance of the contract** (Article 6(1)(b) GDPR) entered into with the user, and the authorization the user gives each platform (TikTok, Google, Meta, LinkedIn, Twitch) themselves when connecting. Technical logs, sign-up fraud prevention (below) and bot verification (section 5) are based on **legitimate interest** (security of the service, Article 6(1)(f)). The storage activity log is also based on **legitimate interest**: sizing the storage, applying quotas and preparing possible billing. Counting podcast listens is based on the **legitimate interest** of the show's author in knowing their audience, as listening platforms provide no statistics: it keeps one row per listen (episode, date and time, app), with no IP address and no fingerprint beyond 48 hours. Audience measurement of the website and the app is described, with its legal basis, in section 10.

### Sign-up fraud prevention

To spot fake accounts and automated sign-ups, a record is made **once per account**: when it is created by email, Google or Apple **from Chapote CM** (the cm.chapote.fr website or its mobile app), or, for an account created elsewhere (chapote.fr, music.chapote.fr) or earlier, when it joins the Chapote CM waiting list. Nothing is recorded on later sign-ins.

- **Data recorded**: sign-up method (email, Google, Apple) and app used; **truncated IP address prefix** (for example 203.0.113.x) and **fingerprints hashed with a secret key** of the address and its subnet (they make it possible to recognize the same address without keeping it in clear); **country and city** derived from the IP address at the time of the record; **user-agent** (identification string of the browser or app, from which the browser, system and device type are derived); preferred **languages** of the device and the language header sent by the browser; **time zone** of the device; source page (sign-up, sign-in, app); for Google, how the account was chosen and the Chapote client (website or app) to which Google issued the token; **result of the bot verification**; **time taken to fill in** the form; a score and its reasons (disposable address, several accounts from the same network, country different from the time zone…). The full IP address is never stored, and no device fingerprint (fonts, screen, graphics rendering…) is computed.
- **Geolocation**: country and city are read from a database installed on our servers (DB-IP IP to City Lite, [db-ip.com](https://db-ip.com), CC BY 4.0 license): the IP address is not sent to any third party for this.
- **Purpose**: securing account creation and the waiting list, spotting accounts created by bots or in bulk.
- **Legal basis**: **legitimate interest** (security of the service and fraud prevention, Article 6(1)(f) GDPR). The time zone and languages are read from your browser or device without prior consent, as this reading serves only to secure the sign-up (Article 82 of the French Data Protection Act).
- **No automated decision**: the score is only an indicator. No account is refused, blocked or deleted on its basis: only Chapote's administrator looks at the record and decides, after human review, to mark an account as suspect or to remove it from the waiting list (Article 22 GDPR). The administrator's sign-up notification shows the method, the country and the risk level, never the IP address or the city. The bot verification of email sign-up on the website (section 5) may, for its part, reject a form filled in by a bot or sent too fast: simply try again.
- **Retention**: **6 months** after the record, then deleted automatically; deleted earlier with the account.
- **Your rights**: right of **access** to this record and right to **object** (Article 21 GDPR), to be exercised at [rgpd@chapote.fr](mailto:rgpd@chapote.fr) (see also section 9).

## 4. Google Drive

The Google Drive connection is **optional** and reserved for accounts that have already linked one: a new account can no longer link one, and does not need one to publish, because post files are stored by Chapote (sections 6 and 7). It uses only the `https://www.googleapis.com/auth/drive.file` scope.

- **Limited access**: Chapote CM accesses **only the files and folders it has created itself or that you have opened with it**. It does not see the rest of your Drive.
- **Use**: **archiving your own content in your own Drive**. Chapote CM creates the "cm.chapote.fr" folder at the root of your Drive and stores in it, for each post, the video, the caption, the cover and an `infos.json` file (title, date, status and links of the post). These files may be read again by Chapote CM to retry a post that failed.
- **Library (optional, same accounts)**: if you yourself share a Google Drive folder with Chapote's address, Chapote accesses that folder, and only that folder, with the permission you give it (read or edit), in order to offer you its videos to publish. Remove this sharing in Google Drive to stop.
- **No resale, no sharing with third parties**, no use for advertising or profiling, and **no use to train artificial intelligence models**.
- No person accesses this data, except with your express consent, for security purposes (investigating abuse) or to comply with the law.

cm.chapote.fr's use and transfer to any other app of information received from Google APIs will adhere to the [Google API Services User Data Policy](https://developers.google.com/terms/api-services-user-data-policy), including the Limited Use requirements.

## 5. Recipients

Data is transmitted only to the platforms required for what the user requests: **TikTok**, **Google / YouTube**, **Meta (Instagram, Threads, Facebook)** and **LinkedIn** for posts, **Twitch** to read the clips and streams of a connected channel, and **Google Drive** for archiving if you have linked one. A podcast show's feed is public: listening platforms (Spotify, Apple Podcasts, Deezer, Amazon Music, YouTube Music, Podcast Index) and their listeners' apps read it, along with its episodes. For Instagram, Threads and Facebook to fetch the file of a post, Chapote sends them a temporary access link, valid for 2 hours. No data is sold or rented.

**Hosting and storage processor**: **OVHcloud** (OVH SAS, 2 rue Kellermann, 59100 Roubaix, France) hosts the Chapote CM servers in France and stores, in its **Object Storage** service (Gravelines region, France), post files and backup copies of the database. This data stays in the European Union.

**Artificial intelligence**: **Anthropic** (Anthropic Ireland, Limited, provider of the Claude models) acts as a processor, through its API, for two functions:

- **Clip Maker** (by invitation): to pick the best moments of a video, edit, adjust and review its clips, and write the texts and choose the thumbnail of an automatically scheduled clip, Chapote sends Anthropic the video's timestamped transcript (made on our servers), its details (title, channel, description, chapters, keywords, view count, thumbnail), the instructions you enter and images taken from the video and the clips. This applies to an uploaded video, a link you provide, or a clip or stream from a connected Twitch channel. Legal basis: **performance of the contract** (Article 6(1)(b)).
- **Chapote CM Assistant** (the website's help bubble): your questions, the address of the page you are viewing and the pages viewed before opening the assistant go through chapote.fr (same publisher, OVH servers in France), and are then sent to Anthropic to write the answer. Legal basis: **legitimate interest** (answering the questions you ask, Article 6(1)(f)). If you turn it on (Settings → AI & MCP → Chatbot), the assistant also reads your statistics, your schedule and, if you check the box, your titles and captions, under account names replaced with aliases, only with your **consent** (Article 6(1)(a)), which you can withdraw at any time: details in the [AI Policy](/politique-ia).

Anthropic processes this data on servers in the United States; this transfer is covered by the European Commission's standard contractual clauses. Anthropic does not use this data to train its models and deletes it within 30 days (except content flagged as violating its usage policies, kept for up to 2 years).

**Notifications**: to send the mobile app's notifications (post published or failed, new comments…), Chapote sends **Expo** (United States), the app's sending service, your phone's notification token, the title and text of the notification, and the identifier of what it opens in the app. Expo relays them to Google's Firebase Cloud Messaging (Android) or Apple's notification service (iPhone), which display them on the phone. Browser notifications, if you turn them on on the website, go through your browser's notification service (Google, Mozilla, Microsoft or Apple, depending on the browser): the message is handed to it encrypted, and it keeps it for up to 24 hours if the browser cannot be reached.

**Audience measurement**: **PostHog** measures the audience of the website and the mobile app, as a processor, on its servers in Frankfurt (European Union). **Microsoft Clarity** is used only on the website, and only if you accept it; Microsoft Ireland Operations Limited is its controller, with a transfer to Microsoft Corporation (United States) covered by standard contractual clauses. Details: section 10.

**Bot verification**: the sign-up page of the cm.chapote.fr website (email sign-up; with Google or Apple, the result is attached if it is already ready), account creation in the mobile app and the "Give feedback" form without an account are protected by **Cloudflare Turnstile**, a service of **Cloudflare, Inc.** (United States). Your browser sends Cloudflare your **IP address** and **technical characteristics of your browser and device** (headers, connection fingerprint); our servers send it the verification token with your IP address to obtain the result. Purpose: preventing automated sign-ups and submissions; legal basis: **legitimate interest** (security of the service, Article 6(1)(f)). No advertising cookies, no profiling. Cloudflare acts as a processor for this verification, and as a controller to improve its bot detection ([Turnstile Privacy Addendum](https://www.cloudflare.com/turnstile-privacy-policy/)). The transfer to the United States is covered by Cloudflare's certification under the **EU-U.S. Data Privacy Framework** and, failing that, by the European Commission's standard contractual clauses. In the mobile app, the verification runs in a cm.chapote.fr web page embedded in the app.

## 6. Hosting and data protection

- **Hosting**: **OVH SAS** (2 rue Kellermann, 59100 Roubaix, France), servers located **in France**.
- **File storage**: post files (videos, images, audio, documents, covers) are stored by Chapote in a private space of **OVH Object Storage**, **Gravelines (France)** region.
- **Backups**: a copy of the database is made every night in another private space of OVH Object Storage (Gravelines, France), off the server; tokens remain encrypted in it.

These measures protect all your data, including data obtained through Google APIs (Google Drive OAuth token, email address of the connected Google account, identifiers of the Drive folders and files created by Chapote CM):

- **Encryption in transit**: the website and the mobile app communicate with our servers only over HTTPS (TLS); the browser is required to always use HTTPS (HSTS) and the session cookie is sent only over HTTPS. Our servers call the Google, TikTok, Meta, LinkedIn, Twitch and Anthropic APIs, and OVH Object Storage, only over HTTPS.
- **Encryption at rest**: OAuth tokens (Google Drive, TikTok, YouTube, Instagram, Threads, Facebook, LinkedIn, Twitch) are encrypted in the database (authenticated symmetric encryption). The encryption key is kept outside the database and outside the code. Tokens are never displayed, never transmitted to the browser or the mobile app, and never written to logs.
- **Passwords**: stored only in hashed and salted form (bcrypt), never in plain text.
- **Access control**: every request is checked by the server. A user can access only their own accounts and the account groups shared with them, according to the role given (Admin, Can post, Read-only).
- **Isolation**: uploaded files are stored in a private storage space, never published on the Internet. They are read only by authorized users, or by the publishing platform, through a temporary link valid for 2 hours. The database is not exposed to the Internet: only the application accesses it.
- **Logs**: tokens, passwords and the content of your files are never written to logs. The access logs of the application and its web servers do not record any URL parameters (OAuth authorization codes, signed links), and temporary storage links are never written to logs. The only exception: if the application is temporarily unreachable (for example during an update), the web server's error log may record the full URL of a request. These logs are kept for no more than 14 days, and an OAuth authorization code can be used only once and expires quickly.
- **Minimization**: Chapote CM requests only the permissions required for the service. For Google Drive, only `https://www.googleapis.com/auth/drive.file`. Data is kept only for the periods set out in section 7.
- **Incident**: in the event of a personal data breach, the publisher notifies the CNIL within 72 hours and informs the persons concerned where required by law (Articles 33 and 34 GDPR).

Data obtained through Google APIs is **never sold**, nor used for advertising or profiling, nor to **train artificial intelligence or machine learning models**. It is used in accordance with the [Google API Services User Data Policy](https://developers.google.com/terms/api-services-user-data-policy), including the Limited Use requirements.

## 7. Retention periods

- **OAuth tokens** (social media and Google Drive): as long as the account or the Drive is connected; deleted **immediately** upon disconnection from Chapote CM, and as soon as access revoked from the platform is detected.
- **Post files** (videos, images, audio, documents, covers) stored by Chapote: kept as long as the post is a draft, is scheduled, in progress, or can be retried after a failure (30 days after the failure). Once published, they stay until the **storage quota** of the space that holds the accounts requires otherwise (20 GB by default, adjustable by Chapote), or until the end of the **retention period** chosen in Settings → Storage: 7, 30 or 90 days after publication, or never. The person who holds that space is notified when it is almost full (90%), then full.
- **When the quota is reached**: to make room for a new file, the files of posts published more than 72 hours ago are deleted, **oldest first**. On the website and the up-to-date app, the list of these posts is shown before the upload, and nothing is deleted without your confirmation; for a post made by an automation, a tool connected with a token or an older version of the app, room is made automatically. If Chapote lowers the quota and the space then exceeds it, these deletions only take place after **30 days' notice** from the "full" notification; until then, a new upload that cannot find room is refused. The cover, caption, statistics, links and schedule of those posts are kept. A draft, or a post that is scheduled, in progress or still retryable, is never deleted: if there is no other room, the new upload is refused.
- **Space that has linked a Google Drive**: files are deleted from Chapote's storage once stored in your Drive and all their posts are complete (48 more hours in case of failure, to allow a retry), and no more than 7 days while awaiting archiving. Files archived in your Drive belong to you and remain there: you manage them yourself.
- **Chosen retention period**: the files of posts published longer ago are deleted automatically, with the same safeguards: a draft, or a post that is scheduled, in progress or still retryable, is never deleted. The cover, caption, statistics, links and schedule remain.
- **Podcasts**: an episode's audio and images are kept on our servers, in France, as long as the episode exists, because the feed must serve them; a deleted episode leaves the feed and its files are erased. Listens, one row per listen (episode, date and time, app), are kept as long as the show and the episode exist; a listen's fingerprint is erased after 48 hours.
- **Twitch stream copies** (if copying is turned on): erased after a few days (7 by default), and immediately when the channel is disconnected.
- **Files that no longer belong to any post** (deleted post): deleted from storage within 24 hours.
- **Storage activity log** (section 2): 24 months in detail, then only daily totals, deleted after 5 years (only a byte balance per space then remains, with no date and no person). When your account is deleted, its entries lose any link to you and to your space: they are only used for totals across the whole service.
- **Database backup copies**: kept for 30 days, then deleted automatically. Data deleted from Chapote CM therefore disappears from the copies no later than 30 days afterwards.
- **Post history**: 12 months.
- **Collected comments**: no more than 12 months.
- **Statistics, videos and comments collected for a disconnected account**: kept, hidden, and restored if you reconnect it, until "Delete data" (Accounts page) or the deletion of your account. Two exceptions: for a YouTube channel, they are deleted within the hour after disconnection (Google's rules require 7 days at most); a data deletion request made through Meta deletes them right away.
- **Sign-up fraud prevention record** (section 3): 6 months, then deleted automatically; deleted earlier with the account.
- **Account**: until it is deleted; the associated data is then deleted **within 7 days**, and the files stored by Chapote for its posts within the following 24 hours, except accounting records (music.chapote.fr orders and subscriptions, kept for 10 years under article L123-22 of the French Commercial Code) and what belongs to another person's team (posts created in their team, accounts connected in their space).
- **Account created by email from Chapote CM and never confirmed** (waiting list, while Chapote CM is in private beta): if the email address is not confirmed **within 7 days** of signing up and the account has no other activity (team, connected account, post, Drive, purchase or subscription, other sign-in method…), the account and its place on the waiting list are **deleted automatically**, as with "Delete my account". If you have started the waiting list questionnaire, a reminder email with the confirmation link is sent to you **at least 2 days before**.

## 8. Revoking access and deleting your data

- **Google Drive** (if you have linked one): in Chapote CM, Settings → "Storage" → **"Remove"**: the token is deleted, and the authorization is revoked with Google as soon as no other storage in your space uses that Google account. You can also remove access from your Google account: [myaccount.google.com/permissions](https://myaccount.google.com/permissions). Files already archived remain in your Drive.
- **Social media**: Accounts page → "Disconnect", or from the platform's settings.
- **Twitch**: Accounts page → Twitch section → **"Disconnect"**: the token is revoked with Twitch, the channel and its data are deleted from Chapote CM, and its stream copies are erased. You can also remove access from Twitch (Settings → Connections): Chapote CM then deletes the tokens as soon as it detects the removal, and the channel shows as needing reconnection; disconnect it to delete the rest.
- **Podcasts**: Accounts page → show → **"Disconnect"**: upcoming episodes are cancelled, but the feed and the episodes already published are still served, just as a video stays online on a platform. Once the show is disconnected, **"Delete data…"** (show owner, confirmed by a code received by email) deletes the show, its episodes, their files and its listens: the feed is no longer served. Listening platforms may keep their own copy: remove the show from them if needed.
- **Deletion of all your data**: Settings → My account → **"Delete my account"**, in the app or on the website: the account is closed immediately and your data is deleted **within 7 days** ([details](https://chapote.fr/suppression-compte.html), in French). You can also write to [rgpd@chapote.fr](mailto:rgpd@chapote.fr); deletion is then carried out **within 7 days**.

**Page for each network**: permissions requested, data processed, retention, removing access and deletion, network by network: [TikTok](/legal/tiktok-confidentialite), [YouTube](/legal/youtube-confidentialite), [Instagram](/legal/instagram-confidentialite), [Threads](/legal/threads-confidentialite), [Facebook](/legal/facebook-confidentialite), [Podcasts](/legal/podcast-confidentialite), [LinkedIn](/legal/linkedin-confidentialite) and [Twitch](/legal/twitch-confidentialite).

### Instagram

The connection to Instagram goes through the Meta app **"Chapote Publisher"**. To remove access and delete the data linked to an Instagram account:

- **From Chapote CM**: Accounts page → Instagram account → **"Disconnect"**. The access token is deleted immediately and upcoming posts on that account are cancelled.
- **From Instagram**: Settings → **Apps and websites** → "Chapote Publisher" → **Remove**. Meta notifies Chapote CM, which immediately deletes the access token and disconnects the account.
- **Data deletion request**: from Instagram or Facebook, you can request the deletion of the data shared with "Chapote Publisher". Meta then gives you a **confirmation code** and a link to track the status of the request. The account's token, name and picture, as well as the videos, comments and statistics collected, are deleted immediately.

Without a deletion request, the videos, comments and statistics of a disconnected account are kept, hidden, until "Delete data" or the deletion of your account (section 7). Posts already live on Instagram stay on your account: you manage them from Instagram.

### Threads and Facebook Pages

The connection to Threads and Facebook Pages goes through the same Meta app **"Chapote Publisher"**. Chapote CM publishes the content you schedule, reads its statistics, the replies and comments received and (Facebook Pages) the Page's Messenger messages, so that you can answer them from Chapote CM.

- **From Chapote CM**: Accounts page → Threads profile or Facebook Page → **"Disconnect"**. The token is deleted immediately and upcoming posts on that account are cancelled.
- **From Threads**: Settings → Account → **Website permissions** → "Chapote Publisher" → **Remove**. **From Facebook**: Settings & privacy → Settings → **Business integrations** → "Chapote Publisher" → **Remove**. Meta notifies Chapote CM, which immediately deletes the tokens and disconnects the accounts.
- **Data deletion request**: from Threads or Facebook, Meta gives you a **confirmation code** and a tracking link (`cm.chapote.fr/api/cm/threads/data-deletion/…` or `…/facebook/data-deletion/…`). Tokens, picture and profile, as well as collected posts, comments, messages and statistics, are deleted immediately.

Messenger messages are not stored by Chapote CM: they are read from Meta when the conversation is opened.

### LinkedIn

Connecting a personal LinkedIn profile goes through Chapote's LinkedIn app, with the LinkedIn products "Sign In with LinkedIn using OpenID Connect" and "Share on LinkedIn". Chapote CM only publishes the content you schedule.

- **From Chapote CM**: Accounts page → LinkedIn profile → **"Disconnect"**. The tokens are deleted from Chapote CM immediately and upcoming posts on that profile are cancelled. The authorization remains granted on LinkedIn: remove it from LinkedIn as well.
- **From LinkedIn**: Settings & Privacy → Data privacy → Other applications → **Permitted services** → remove Chapote's app. Chapote CM deletes the tokens as soon as it detects the removal, and the profile shows as needing reconnection.

The disconnected profile is kept, hidden, until "Delete data" or the deletion of your account (section 7). Posts already live on LinkedIn stay on your profile: you manage them from LinkedIn.

## 9. Your rights

You have the right of **access**, **rectification**, **erasure**, **restriction**, **portability** and **objection** regarding your data. To exercise them: [rgpd@chapote.fr](mailto:rgpd@chapote.fr). You may also lodge a complaint with the **CNIL** ([www.cnil.fr](https://www.cnil.fr)).

See also the [Terms of Use](/terms).

## 10. Cookies

The cm.chapote.fr website measures its audience to see how Chapote CM is used and improve it. None of these tools is used for advertising: Microsoft Clarity is loaded with advertising refused.

### Without your consent: anonymous measurement

As long as you have not made a choice, and if you refuse, the website sends **PostHog** an anonymous measurement: pages viewed and leaving the page, clicks on buttons and links, website errors, page display speed, and a few steps of the journey (sign-up, connecting a network, scheduling a post…). Nothing is written on your device: the anonymous identifier stays in memory and changes on every page load, and visits are neither linked to your account nor recorded. What you type, your email address, your name and your username are never sent, and sensitive areas (tokens, secrets) are never captured.

This data goes through a cm.chapote.fr relay (address `/ingest`), which hands it to PostHog, on its servers in Frankfurt (European Union). The relay passes your IP address on to PostHog, never the website's cookies.

This anonymous measurement neither reads nor writes anything on your device, so it falls outside the consent that Article 82 of the French Data Protection Act requires for cookies and trackers. It is based on our **legitimate interest** in improving the service (Article 6(1)(f) GDPR).

### With your consent: analytics cookies

If you click **Accept**:

- **PostHog** keeps an identifier on your device (cookie `ph_…_posthog`, kept for 365 days, and browser storage) to recognize your next visits. Once you are signed in, your visits are linked to your account by its number, never by your email address. PostHog also records your visits, to see where people drop off: input fields and sensitive areas are masked.
- **Microsoft Clarity** is loaded: click maps and visit recordings, sensitive areas masked. It sets its own cookies (`_clck`, `_clsk`, `CLID`, `MUID`, `ANONCHK`, `SM`), whose lifetime Microsoft sets ([Microsoft's list](https://learn.microsoft.com/en-us/clarity/setup-and-installation/cookie-list)). Microsoft keeps recordings for 30 days and click maps for up to 9 months. For Clarity, Microsoft Ireland Operations Limited acts as controller; data is stored in the Azure cloud and transferred to Microsoft Corporation (United States) under standard contractual clauses.

Legal basis: your **consent** (Article 6(1)(a) GDPR and Article 82 of the French Data Protection Act).

### Mobile app

The Chapote CM app measures its audience with **PostHog**, on its servers in Frankfurt (European Union), always anonymously: screens opened (without identifiers), opening, moving to the background and returning to the app, and the same journey steps as the website, with the operating system (Android or iOS) and the app version. Nothing is written on the phone (a new anonymous identifier each time the app opens) or linked to your account. No capture of taps, no screen recording, no error or notification tracking by PostHog; never any typed text, email address, username, name or token. The app therefore does not ask for your consent: this measurement is based on our **legitimate interest** (Article 6(1)(f) GDPR).

### Your choice

When you arrive on the website, a window asks for your choice, except on the legal pages: **Refuse** or **Accept**, two buttons of the same size. It only closes with one of the two, and refusing does not deprive you of anything.

Your choice is kept in this browser, on this device, with no expiry date: the window does not come back unless you clear it. You can change your mind at any time with the **Analytics cookies** setting just below. Withdrawing your consent erases the PostHog and Clarity cookies from this device, then reloads the page: only the anonymous measurement remains.
