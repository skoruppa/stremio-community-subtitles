# Stremio Community Subtitles Addon

![Version](https://img.shields.io/badge/version-0.9.5-blue.svg)
![License](https://img.shields.io/badge/license-MIT-green.svg)
![Status](https://img.shields.io/badge/status-Active-brightgreen.svg)

<div align="center">
  <img src="https://raw.githubusercontent.com/skoruppa/stremio-community-subtitles/refs/heads/main/static/logo.png" alt="SCS Logo" width="256">
</div>

A Nuvio/Stremio addon that enables you to use custom subtitles on any device - something normally only possible on a desktop. Simply upload your subtitle files for the video you just started watching, and they'll be instantly available across all your devices through the addon.

Every subtitle you upload helps build a community database that benefits all users. Multiple subtitle provider integrations (OpenSubtitles, SubDL, SubSource, Subs.ro, Napisy24, TheSubtitleDB) allow manual selection of any available subtitles and linking them to specific video versions, ensuring perfectly synchronized subtitles for future viewers.

## ✨ Features

- **📱 Cross-Device Subtitle Support** - Use custom subtitles on web, mobile, TV, or desktop
- **🌍 Community Database** - Your uploads help other users watching the same files
- **🌓 Light, Dark & System Themes** - Match the website to your preferred appearance automatically
- **🤖 Automatic Subtitle Selection** - Subtitles are selected automatically based on your video file
- **📤 Upload Without Watching** - Find a movie, series or anime by title and upload subtitles without starting playback
- **📦 Whole Seasons at Once** - Upload a ZIP or RAR archive and every file is matched to its episode
- **🎯 Multiple Subtitle Providers** - Connect to six external providers for enhanced subtitle search
- **🔍 Manual Provider Selection** - Choose any available subtitle from connected providers for a specific video
- **🔗 Link to Video Version** - Linked subtitles stay synced for future viewers
- **🧠 Viewing History Integration**
- **🗳️ Voting System**
- **🧹 Manage Your Data**
  - uploaded subtitles
  - your provider selections
  - your votes

### ✅ New in 0.9

- **🎨 New look** - Every page is redesigned, for phones too, with your own subtitles highlighted and community subtitles always first
- **📤 New upload page** - Search by title with posters, pick a recently watched video, or paste an ID or a link
- **📦 Season uploads** - Add a ZIP or RAR archive, or many files at once, also with several seasons, and correct any match by hand
- **🔤 Automatic encoding detection** - No more guessing the encoding of your file
- **🆔 TVDB IDs** - Videos opened with a TVDB ID now find subtitles too
- **🍥 More anime subtitles** - Long series are also searched by the season numbers that providers use, and community subtitles are shared between Kitsu, MyAnimeList and IMDb IDs
- **⏸️ Pause a provider** - Turn a provider off without disconnecting it
- **🏷️ Clearer labels** - See where each subtitle comes from and whether it was selected automatically or by you, and reset your choice with one click
- **🗣️ Your language first** - The subtitle language you most likely want opens first, based on the website and browser language
- **⬇️ Install in Nuvio** - One click installation in Nuvio, next to Stremio
- **🌍 More subtitle languages** - Bosnian, Malayalam and Latin American Spanish
- **🌐 Website in 16 languages** - German, Russian, Japanese and Romanian are new
- **🚀 Performance** - Faster pages, subtitle lists and downloads

---

## 🚀 Installation

1. Visit [The Addon Website](https://stremio-community-subtitles.top)
2. Create an account and confirm your email
3. Log in
4. Go to the [installation page](https://stremio-community-subtitles.top/configure)
5. Click "Install in Nuvio" or "Install in Stremio", or copy your personal addon link and add it in the addon settings of your player
6. Done!

## 🔐 Subtitle Provider Integration

Connect to external subtitle providers from [account settings](https://stremio-community-subtitles.top/account):

**Supported Providers:**
- **OpenSubtitles** - Requires an OpenSubtitles.com account
- **SubDL** - Requires an API key
- **SubSource** - Requires an API key
- **Subs.ro** - Requires an API key, mostly Romanian subtitles
- **Napisy24** - No account needed, Polish subtitles only
- **TheSubtitleDB** - No account needed

Once connected:

- Subtitles are fetched automatically from all active providers
- You can manually select subtitles from any provider for any video
- You can **link** provider subtitles to your video version for the community

## 📱 Usage

### Quick Start

1. Start watching something in Nuvio/Stremio
2. Visit the addon website - your current video will appear automatically
3. Upload a subtitle or select one from connected providers
4. The subtitle becomes available instantly across devices

### Upload Without Playback

1. Open the [upload page](https://stremio-community-subtitles.top/content/upload)
2. Search for the title, or paste an ID or a link from IMDb or Kitsu
3. Drop one subtitle file, several files, or a ZIP or RAR archive with the whole season
4. Check the matched episodes, correct them if needed, and upload

Later, you can link them to a specific video hash once confirmed in sync.

### Automatic Matching

- The addon selects the best subtitle for your file
- Works with uploaded subs and all connected providers

## 🧹 Manage Your Uploaded Data

Management panels allows you to view and delete:
- your uploaded subtitles
- your manual subtitle selections
- your votes

## 🔐 Privacy

Read the privacy policy here:  
➡️ **[PRIVACY.md](https://github.com/skoruppa/stremio-community-subtitles/blob/main/privacy.md)**

## 🎯 How It Works

- Upload subtitles via the website while watching a video
- They're matched by **video hash**
- You (and others) can instantly use them on any device
- You can also "link" provider subtitles to the correct video version
- Everyone benefits from what the community uploads and links

## 🌐 Translations

**We need your help!** The interface translation system is ready, but we need community translators.

👉 **[Join us on Crowdin](https://crowdin.com/project/stremio-community-subtitles)** to help translate the interface!

After changing texts in the code, refresh the source file for Crowdin (`-k _l` is needed for the texts in forms):

```bash
pybabel extract -F babel.cfg -k _l -o translations/messages.pot .
```

**Translation Status:**
- 🇬🇧 English - ✅ Complete (base language)
- 🇵🇱 Polski (Polish) - ✅ Complete
- 🇻🇳 Tiếng Việt (Vietnamese) - ✅ Complete
- 🇪🇸 Español (Spanish) - ✅ Complete
- 🇸🇦 العربية (Arabic) - ✅ Complete
- 🇵🇹 Português (Portuguese) - ✅ Complete
- 🇧🇷 Português (BR) - ✅ Complete
- 🇹🇷 Türkçe (Turkish) - ✅ Complete
- 🇫🇷 Français (French) - ✅ Complete
- 🇮🇹 Italiano (Italian) - ✅ Complete
- 🇨🇳 中文 (Chinese) - ✅ Complete
- 🇮🇱 עברית (Hebrew) - 🟡 Needs review
- 🇩🇪 Deutsch (German) - 🟡 Needs review
- 🇷🇺 Русский (Russian) - 🟡 Needs review
- 🇯🇵 日本語 (Japanese) - 🟡 Needs review
- 🇷🇴 Română (Romanian) - 🟡 Needs review

The newest texts are machine translated, and languages marked "Needs review" mostly so. Corrections from native speakers are very welcome on Crowdin.

## 🤝 Support

If you want to thank me for the addon, you can [buy me a coffee](https://ko-fi.com/skoruppa) ☕

## 🔗 Links

🌐 Website: [https://stremio-community-subtitles.top](https://stremio-community-subtitles.top)  
💻 Source Code: [https://github.com/skoruppa/stremio-community-subtitles](https://github.com/skoruppa/stremio-community-subtitles)

## 🐳 Self-Hosting with Docker

The addon is self-hostable! Deploy your own instance with Docker in minutes:

```bash
git clone --recurse-submodules https://github.com/skoruppa/stremio-community-subtitles.git
cd stremio-community-subtitles
cp .env.docker.example .env
# Edit .env and set your SECRET_KEY
docker compose up -d
docker compose exec app python run.py init-db
docker compose exec app python run.py create-roles
docker compose exec app python run.py init-anime-db
```

**Features:**
- MariaDB included (no external DB needed)
- Local subtitle storage (no cloud required)
- Email verification disabled by default
- Only SECRET_KEY required to start

**Optional API keys** (add them to `.env`):

| Variable | What it adds |
| --- | --- |
| `OPENSUBTITLES_API_KEY` | Lets users connect OpenSubtitles |
| `TMDB_API_KEY` | Posters and titles |
| `SIMKL_CLIENT_ID` | More subtitles for long anime |
| `TVDB_API_KEY` | Support for videos opened with a TVDB ID |
| `MAL_CLIENT_ID` | Titles for videos opened with a MyAnimeList ID |

**Updating:**
```bash
git pull --recurse-submodules
docker compose up -d --build
```

See **[DOCKER.md](DOCKER.md)** for complete deployment guide.

## 🙌 Credits

**Data sources**

<a href="https://www.themoviedb.org"><img src="static/credits/tmdb.svg" alt="TMDB" height="14"></a>

This product uses the TMDB API but is not endorsed or certified by TMDB.

<a href="https://thetvdb.com"><picture><source media="(prefers-color-scheme: dark)" srcset="static/credits/tvdb-dark.png"><img src="static/credits/tvdb-light.png" alt="TheTVDB" height="32"></picture></a>

Metadata provided by [TheTVDB](https://thetvdb.com). Please consider adding missing information or [subscribing](https://thetvdb.com/subscribe).

Titles and anime data also come from [Cinemeta](https://v3-cinemeta.strem.io), [Kitsu](https://kitsu.app), [MyAnimeList](https://myanimelist.net), [Simkl](https://simkl.com) and [anime-lists](https://github.com/Fribb/anime-lists).

**Contributors**

Thanks to [everyone who contributed code](https://github.com/skoruppa/stremio-community-subtitles/graphs/contributors), to the translators on Crowdin, and to everyone who uploads subtitles. Bug reports, ideas and pull requests are welcome in [Issues](https://github.com/skoruppa/stremio-community-subtitles/issues).

## 📄 License

MIT License - see [LICENSE](LICENSE) for details.
