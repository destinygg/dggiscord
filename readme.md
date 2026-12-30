# dggiscord

## User Commands

| Command                                                         | Description                                        | Permissions           |
| --------------------------------------------------------------- | -------------------------------------------------- | --------------------- |
| /sync                                                           | Sync your Dgg subscription and/or username         | All Users             |
| /syncother `member`                                             | Sync another member's Dgg subscription and username | Privileged Users Only |
| /sync-settings [`action`: enable\|disable] [`setting`: subscription\|username\|all] | View or change sync settings | Privileged Users Only |
| /hubchannel {set `channel`\|get\|unset}                          | Set, show, or remove the hub channel for notifications | Server Admins Only |
| /hubrole {set `role` [`event`]\|get\|unset [`event`]}            | Set, show, or remove the roles mentioned in hub posts | Server Admins Only |
| /live                                                           | Show whether Destiny is live, or what destiny.gg is hosting | All Users      |
| /youtube                                                        | Show Destiny's latest YouTube video                | All Users             |
| /vods                                                           | Show Destiny's latest stream VODs                  | All Users             |
| /debug                                                          | Show the bot's version and uptime                  | Bot Owner Only        |

All commands are slash commands and only work in servers. `/hubchannel`, `/hubrole` and `/debug` are hidden from members without _Administrator_ by default; a server can change who sees them under _Server Settings → Integrations_. The bot still checks permissions when a command runs.

> Note: A privileged user is the server owner, the bot owner, or a user with one of the following permissions: _Manage Roles_, _Manage Channels_, _Manage Server_, _Administrator_.

## Flair and Subscription Roles

With subscription sync on, the bot keeps a role for each entry in `dgg.flair.translate` and gives it to the members entitled to it. An entry is either a flair's name, such as `flair12`, given to members who have that flair, or one of these subscriptions:

| Entry                                       | Given to members who                 |
| ------------------------------------------- | ------------------------------------ |
| `subscriber-tier-1` … `subscriber-tier-5`   | Subscribe on destiny.gg at that tier |
| `twitch-subscriber`                         | Subscribe on Twitch                  |

A role is named and colored after its flair: for a subscription, the flair the website gives for it, which admins choose under _Automatic Flairs_. When they choose another flair, the bot restyles the same role, and while a subscription gives no flair its role stays as it is. A flair's role is deleted when the flair is deleted on the website; any role is deleted when its entry is removed from `translate`.

The flairs subscriptions gave before admins could choose them (`flair13`, `flair1`, `flair3`, `flair8`, `flair42`, `flair9`) still work in `translate`, as the subscription they stood for.

## Hub Channel Notifications

Run `/hubchannel set` with a channel to make it the server's hub channel. The bot needs _View Channel_, _Send Messages_ and _Embed Links_ there. The bot posts there when the stream goes live and when a new video is uploaded. If another platform goes live (or one ends) during the same stream, the bot edits the go-live post to show where the stream is live instead of posting again. `/hubchannel unset` turns notifications off.

`/hubrole set` makes hub posts mention the chosen role. Its `event` option picks which posts: _Going live_, _New videos_, or _Both_ (the default), so a server can ping one role for streams and another for videos. The role must be mentionable, or the bot needs the _Mention @everyone, @here, and All Roles_ permission, for the mention to notify anyone. `/hubrole unset` removes the role for the chosen `event`, or both by default.

The bot polls the website's `/api/info/stream` and `/api/info/videos` endpoints. `/live` and `/vods` also read `/api/info/hosting` and `/api/info/vods` when someone runs them. The optional `dgg.hub` block in `config.json` changes the endpoints, links and timing (see `config.example.json`):

| Setting           | Default                                  | Description                                                                         |
| ----------------- | ---------------------------------------- | ----------------------------------------------------------------------------------- |
| `stream_endpoint` | `https://www.destiny.gg/api/info/stream` | Where the live status is read from                                                  |
| `videos_endpoint` | `https://www.destiny.gg/api/info/videos` | Where new videos are read from                                                      |
| `hosting_endpoint` | `https://www.destiny.gg/api/info/hosting` | Where `/live` reads what destiny.gg is hosting                                    |
| `vods_endpoint`   | `https://www.destiny.gg/api/info/vods`   | Where `/vods` reads the latest VODs                                                 |
| `bigscreen_link`  | `https://www.destiny.gg/bigscreen`       | The destiny.gg watch link in go-live posts                                          |
| `poll_interval`   | `60`                                     | Seconds between polls                                                               |
| `live_cooldown`   | `30`                                     | Minutes the stream must be offline before going live is announced again             |
| `video_max_age`   | `24`                                     | Hours; new videos published longer ago than this are skipped (e.g. on a source switch) |

When the bot starts with no saved state, it records the current stream status and videos without posting them.

## Creating a Bot User

1. Create a new application in the [Discord developer portal](https://discord.com/developers/applications)

2. Enable required intents

   1. Open the app's _Bot_ settings
   2. Under _Privileged Gateway Intents_, enable _Server Members Intent_

3. Invite the bot to your server

   1. Navigate to the app's _OAuth2_ settings
   2. Under _Scopes_, toggle the _bot_ and _applications.commands_ checkboxes
   3. Under _Bot Permissions_, toggle the _Manage Roles_ and _Manage Nicknames_ checkboxes
   4. (Optional) To use hub notifications, also toggle _View Channels_, _Send Messages_ and _Embed Links_ (or grant them on the hub channel)
   5. Open the _Generated URL_ in your web browser
   6. Follow the on-screen instructions to complete the process

The bot registers its slash commands globally when it starts.

## Runnin' It

Docker:

```
mkdir cfg
cp config.example.json ./cfg/config.json
<edit config.json>
docker compose up
```

Console:

```
git clone https://github.com/destinygg/dggiscord.git .
mkdir cfg
cp config.example.json ./cfg/config.json
<edit config.json>

pip install -r requirements.txt
python3 ./dggiscord/app.py [--config <alternative location>]
```

## Updatin' It

```
docker compose up -d --build
```

## Tests

```
pip install -r requirements.txt
python -m unittest discover -s tests -t .
```

## Database Migrations

Database migrations run automatically when the application starts. The system will create a `migrations` table to track applied migrations, and execute any that are pending. You can manage migrations manually using `./dggiscord/migrate.py [--config <path>] {status|upgrade|downgrade [version]|create}`; with no command it shows the status.
