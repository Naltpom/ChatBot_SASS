# How to schedule podcast episodes with a free RSS feed

To schedule a podcast episode, you need a host that publishes your RSS feed at the time you pick: Spotify, Apple Podcasts and other listening apps read that feed and add the episode on their own. Chapote CM hosts the feed for free during its beta: you schedule an audio file or a video to your show, and the episode goes into the feed at its date. You submit the feed to each platform once, by hand.

## How podcast distribution actually works

You don't "upload" a podcast to Spotify or Apple. A podcast lives in an RSS feed, a public file that describes the show (title, artwork, categories) and lists its episodes (audio, title, description, date). Listening platforms check that feed regularly and pick up every new episode.

So scheduling an episode means telling your host: "add this audio to the feed on this day, at this time." That is exactly what Chapote CM does.

## What Chapote CM does for your podcast

- **One RSS feed per show**, served at an address like `https://cm.chapote.fr/podcast/your-show.xml`.
- **Scheduled episodes** from the same "New post" screen as your videos. An MP3 or M4A file is kept as is; a video (MP4, MOV, WebM) becomes an episode using its audio track. Formats and limits: [post types](/types-de-publication).
- **The show settings Apple and Spotify ask for**: title, description, author, language, one to three official Apple Podcasts categories, square artwork from 1,400 to 3,000 px, explicit flag, episodic or serial show.
- **Per-episode fields**: title, description, episode and season numbers, type (full, trailer, bonus), plus optional artwork and transcript (VTT, SRT, TXT or JSON).
- **A feed preview** that lists anything missing before you submit.
- **Download counts measured by Chapote CM**, per day and per app, counted once per listener and episode over 24 hours, bots excluded.

Files are hosted in France (OVHcloud). The data handled is described in the [podcast privacy policy](/legal/podcast-confidentialite).

## Set up your show

1. [Create your Chapote CM account](/inscription), then go to My networks → Connect an account → Podcast.
2. Fill in the title, description, author and language.
3. Enter the owner email. It will be **public in the feed** and will receive the platforms' verification codes, so use a dedicated address (podcast@your-domain.com), not your personal one.
4. Pick one to three categories and the show type.
5. Add the artwork: a square JPEG or PNG between 1,400 and 3,000 px.
6. Check the feed address. It is built from the title and locks once the first episode is published, because platforms will follow that address.
7. Keep "Lock the feed" checked if you don't want another host to be able to import your show.

## Schedule an episode

1. Open New post and pick your file: audio (MP3, M4A) or a video.
2. Check your show among the accounts. You can also check your YouTube channel or other networks to publish the video version at the same time.
3. In the Podcast panel, keep the shared title and caption or write episode-specific ones, then add the episode number, season and type if you want.
4. Pick the date and time, then confirm.
5. Chapote CM prepares the audio. The episode only enters the feed once its audio is ready and its time has come.

Platforms then re-read the feed every few hours, so the episode shows up on each of them with a delay that depends on the platform, not to the minute.

Publishing the video version on YouTube too? See [how to schedule YouTube Shorts](/en/guides/schedule-youtube-shorts).

## Submit your feed to Spotify and Apple Podcasts

You submit the feed **once per platform**, after at least one episode is live: platforms reject an empty feed. In Chapote CM, the "Submit to platforms" button on your show gives you the link and steps for each one.

| Platform | Where to submit | Verification |
|---|---|---|
| Spotify | Spotify for Creators: "Find an existing show", then "Somewhere else", paste the feed URL ([Spotify help](https://support.spotify.com/us/creators/article/claiming-your-podcast-on-spotify-for-creators/)) | 8-digit code sent to the feed's email |
| Apple Podcasts | Apple Podcasts Connect: "+", "New Show", "Add a show with an RSS feed" ([Apple help](https://podcasters.apple.com/support/submit-a-show)) | Feed validation, then review by Apple |
| YouTube Music | YouTube Studio: Create → New podcast → Submit RSS feed ([YouTube help](https://support.google.com/youtube/answer/13525207?hl=en)) | Available in a list of countries, including the US, UK and Canada ([list](https://support.google.com/youtube/answer/14106258?hl=en)) |
| Amazon Music, Deezer | Their podcaster portals, paste the feed URL | Depends on the platform |
| Podcast Index | The "Add" page, no account needed | None |

Apple requires a public feed with no password, and files served by a server that supports byte-range requests ([Apple's feed requirements](https://podcasters.apple.com/support/829-validate-your-podcast)). Chapote CM's feed meets both. Once your show is accepted, you can save its page on each platform in Chapote CM to find it later.

On Spotify for Creators, a show can only be claimed once: if a teammate already claimed it, ask them to invite you.

## What Chapote CM doesn't do

- **It doesn't connect to your Spotify or Apple accounts.** There is no token: you submit the feed yourself, and you remove the show from their side yourself if needed.
- **No video podcast in the feed.** From a video, Chapote CM only keeps the audio for the episode. Publish the video itself on YouTube.
- **No platform analytics.** The listens shown are the downloads Chapote CM counts when an app fetches the audio. Spotify's and Apple's own numbers stay in their dashboards.
- **No monetization and no dynamic ad insertion.**
- **No import of an existing show** from another host, and no automatic feed redirect if you move to another host later.
- **No episodes through an AI assistant.** The [MCP connector](/connecteur-mcp) schedules videos and posts, but podcast audio goes through the app. More in [posting to social media with AI](/en/guides/post-to-social-media-with-ai).

On storage, your post files count toward your workspace quota (20 GB by default). An episode's audio stays on the servers as long as the episode exists, since the feed has to serve it.

## Chapote CM or a dedicated podcast host?

Other services host podcasts for free too. Spotify for Creators, for example, creates an RSS feed when you publish your first episode, which you then enable to submit your show to Apple Podcasts and other apps ([Spotify help](https://support.spotify.com/us/creators/article/your-rss-feed/)).

Chapote CM makes sense if you already juggle videos across several networks: one calendar for your Shorts, Reels, posts and episodes, and an interview video that also becomes an audio episode. If you need a video podcast, monetization or a specialist host's detailed analytics, a dedicated tool will serve you better. The up-to-date list of what Chapote CM does, network by network, is on the [features page](/fonctionnalites).

Want to try it with your next show? [Create your account](/inscription).

## Frequently asked questions

### Is Chapote CM's podcast hosting free?

Yes, Chapote CM is free during the beta, RSS feed included. Your post files count toward your workspace storage quota, which is 20 GB by default.

### Do I have to resubmit to Spotify for every episode?

No. You submit the feed URL once per platform; after that, each platform re-reads the feed on its own and adds every new episode at its date.

### Can I turn a video into a podcast episode?

Yes. Pick an MP4, MOV or WebM video in New post and check your show: Chapote CM keeps the video's audio for the episode. The video itself doesn't go into the feed.

### Why doesn't my episode show up on Spotify or Apple Podcasts right away?

The episode enters the feed at its scheduled time, then each platform re-reads the feed on its own schedule, usually every few hours. The delay depends on the platform, not on Chapote CM.

### Will my email address be visible?

Yes, the owner email is public in the feed, because platforms use it to verify that the show is yours. Use an address dedicated to the show rather than your personal one.
