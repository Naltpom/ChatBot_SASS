# Social media MCP server: schedule posts from ChatGPT or Claude

A social media MCP server lets an AI assistant like Claude, ChatGPT or Mistral use your scheduling tool for you: create and schedule posts, read analytics, reply to comments. With Chapote CM's MCP server, you type "schedule my video for tomorrow at 6 pm on YouTube and Instagram" (Instagram: Meta beta), and the assistant creates the post in your calendar, shows you a summary, then schedules it once you approve. It acts with your permissions, never more.

## How it works

MCP (Model Context Protocol) is an open standard: a service exposes a set of tools, and your AI assistant can call them when you ask. Chapote CM's remote MCP server lives at `https://cm.chapote.fr/mcp` and uses OAuth, so it works as a custom connector in Claude, ChatGPT, Le Chat and code editors.

The assistant never posts to Instagram or YouTube directly. It goes through Chapote CM, which publishes at the scheduled time with the accounts you already connected, exactly as if you had clicked the button in the app. The technical reference (server URL, full tool list, an upload example for agents) is on the [MCP connector page](/connecteur-mcp).

## What you can ask your assistant

The server's tools span two apps: Content Manager (calendar, posts, analytics) and Community Manager (comments and direct messages). Here is what real requests look like, and the tools behind them:

| What you ask | What the assistant does | Tools |
|---|---|---|
| "Schedule this video for tomorrow at 6 pm on YouTube and Instagram" | Finds your accounts, creates the post, validates and schedules it (Instagram: Meta beta) | `content_list_accounts`, `content_create_media_post`, `content_submit_post` |
| "What's going out this week?" | Reads the calendar for that period | `content_calendar` |
| "Move Thursday's post to 7 pm and shorten the caption" | Edits time and text on a post that hasn't gone out | `content_update_target` |
| "Yesterday's video failed on one network, retry it" | Reads the post, then retries the failed target | `content_get_post`, `content_retry_target` |
| "Which videos did best this month?" | Reads the dashboard, published videos and their numbers | `content_overview`, `content_list_videos`, `content_stats` |
| "Write a Threads poll for tomorrow at noon" | Creates a text post, poll or thread and schedules it (Threads: Meta beta) | `content_create_post` |
| "Show me comments to handle and draft replies" | Reads comments, then replies, hides or marks them as read | `community_list_comments`, `community_reply`, `community_hide` |
| "When someone comments GUIDE, reply automatically" | Creates a keyword rule | `community_create_keyword_rule` |

Before creating anything, the assistant can ask Chapote CM which post types your account can create, and on which networks (`content_post_kinds`). So it won't offer a format your account doesn't support.

## Example: "schedule my video for tomorrow at 6 pm on YouTube and Instagram"

Here is what happens when you send that request in Claude or ChatGPT, with a link to your video:

1. The assistant lists your connected accounts and picks your YouTube channel and Instagram account.
2. It creates the post with the video URL, the time (tomorrow, 6 pm) and your caption.
3. It shows you the summary: accounts, time, text. This is your chance to fix anything.
4. Once you approve, it submits: Chapote CM downloads the video, checks the file against each network's rules, then schedules it.
5. The post shows up in your calendar, and you can later ask the assistant how it's doing.

One thing to know: **from a chat app (claude.ai, ChatGPT, Le Chat), the video has to be at a public https URL**, or already in your Chapote CM library. An agent with file and shell access, like Claude Code, can upload a video from your disk itself, in chunks, using the upload links the server returns.

## What you get on each network

The assistant can never do more than the app, so it inherits the app's limits:

- **YouTube**: Shorts and videos go out at the scheduled time.
- **Instagram, Threads, Facebook**: posts go out at the scheduled time for beta accounts. Opening them to every account is waiting on Meta's review.
- **TikTok**: while TikTok's audit is in progress, your video lands in your TikTok app as a draft or posted privately, and you finish publishing it yourself. Details: [how to schedule TikTok videos](/en/guides/schedule-tiktok-videos).
- **LinkedIn**: posts go to your personal profile.
- **Podcasts**: episodes are scheduled in the app, not through the assistant. See [how to schedule podcast episodes](/en/guides/schedule-podcast-episodes).

The exact status of each feature, network by network, is on the [features page](/fonctionnalites), and accepted formats are on [post types](/types-de-publication).

## Connect your assistant

The server URL is always `https://cm.chapote.fr/mcp`. When you connect, a Chapote CM page opens where you choose which apps you entrust (Content Manager, Community Manager) and the level: read-only, or read and act.

1. **Claude**: Customize → Connectors → "Add custom connector", paste the URL, then authorize. Custom connectors work on every plan, with one custom connector on the Free plan ([Anthropic help](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp)). The connector page also has a link that pre-fills the form.
2. **ChatGPT**: on the web, Plugins → "+" → "Add custom MCP server". According to OpenAI's help center, this is available to Business, Enterprise and Edu workspaces, where an admin creates the connection ([OpenAI help](https://help.openai.com/en/articles/12584461-developer-mode-and-mcp-connectors)).
3. **Mistral (Le Chat)**: Connectors → "Add Connector" → custom MCP connector tab, paste the URL, then sign in with OAuth. You can keep each function on manual approval ([Mistral docs](https://docs.mistral.ai/le-chat/knowledge-integrations/connectors/mcp-connectors)).
4. **Claude Code**: one terminal command, `claude mcp add --transport http cm https://cm.chapote.fr/mcp`.
5. **VS Code (Copilot), Cursor, Perplexity** (paid plans): an install link or a remote connector, covered on the [MCP connector page](/connecteur-mcp).

Gemini and DeepSeek don't accept custom connectors yet.

## Security: you stay in control

- **No password goes to the AI.** The connection uses OAuth: you sign in on Chapote CM's page, and the assistant gets an access token.
- **Never more than you.** The assistant acts on your behalf with your permissions. You can give it less: one app only, or read-only.
- **Your approval before it acts.** Write tools are annotated as such, so the assistant asks you first, and Chapote CM's server instructions tell it to confirm with you before publishing, canceling or deleting.
- **Revoke at any time.** In Settings → AI & MCP, you see every connected assistant and a log of its calls, without the content exchanged. Revoke one, or all, and access stops immediately.
- **Global kill switch.** The Chapote CM team can turn the server off for everyone within seconds.

An assistant can get a time zone or an account wrong: always read the summary before saying yes. Starting read-only is a good way to try it out.

## What doesn't work yet

- **The MCP server isn't open to every account yet.** It is built, and access is being opened account by account. If the MCP tab doesn't show up in Settings → AI & MCP, it isn't open for you yet.
- **No files from your computer in a chat app**: you need a public URL, or an agent with a shell.
- **No podcast episodes** through the assistant.
- **Chapote CM doesn't generate visuals**: the assistant schedules what you give it.

## Other social media MCP servers

Several scheduling tools now have their own MCP server. From their public pages, checked on December 11, 2026:

| Tool | MCP server | Plan needed |
| --- | --- | --- |
| Buffer | Buffer MCP ([MCP page](https://buffer.com/mcp)) | Every plan, Free included |
| Metricool | Metricool MCP ([pricing](https://metricool.com/pricing/)) | Every plan, Free included |
| Hootsuite | Hootsuite MCP connectors for ChatGPT, Claude, Gemini and Copilot ([plans](https://www.hootsuite.com/plans)) | Every plan; no free plan, from $69 a month billed annually |
| Chapote CM | `https://cm.chapote.fr/mcp`, OAuth | Free during the beta; opened account by account |

On December 4, 2026, Planable, Iconosquare, Publer and Vista Social kept their AI assistant or MCP connection for paid plans. Chapote CM's server covers both scheduling (Content Manager) and comments and messages (Community Manager), and you choose per app between read-only and read-and-act access. Detailed comparisons: [Chapote CM vs Metricool](/en/alternatives/metricool), [vs Buffer](/en/alternatives/buffer) and [vs Hootsuite](/en/alternatives/hootsuite).

Chapote CM is free during the beta. To try it with your assistant, [create your account](/inscription), connect your networks, then check whether the MCP tab is open for you.

## Frequently asked questions

### What is a social media MCP server?

It is an address you add to your AI assistant so it can use a service's tools, here your content calendar, analytics and comments. MCP (Model Context Protocol) is an open standard supported by Claude, ChatGPT, Mistral and others.

### What's the difference between an LLM and an MCP server?

The LLM is the model that understands your request and writes the answer, like the one behind Claude or ChatGPT. The MCP server is the bridge to an outside service: it gives the model tools it can call, such as "create a post" or "read comments", within the permissions you granted.

### Is there a free social media MCP server?

Yes. According to their pages checked on December 11, 2026, Buffer and Metricool include their MCP server on their free plans, and Chapote CM's is free during the beta, though it is opened account by account. Hootsuite's comes with paid plans only.

### Can ChatGPT post to Instagram?

Yes, if ChatGPT is connected to a scheduling tool through an MCP server. With Chapote CM, ChatGPT creates and schedules the post, and Chapote CM publishes it with your connected Instagram account; opening Instagram to every account is still waiting on Meta's review.

### Can the assistant publish without asking me?

Tools that publish, cancel or delete are flagged as actions, and Chapote CM tells the assistant to get your confirmation first. You can also give it read-only access.

### How do I revoke my assistant's access?

Open Settings → AI & MCP, MCP tab, and revoke that assistant's connection, or all of them. Its access stops immediately.
