# Upgrade and deploy your own copy

This repository is a Python/Flask app that renders videos with FFmpeg and runs background posting schedulers in the same process. It also stores history and scheduler state in JSON files. A small always-on Linux VPS is the most direct deployment target; a serverless web host will not keep the schedulers running.

## Before deploying

The current dashboard has no login or access control. Several routes can trigger publishing, change schedulers, and stop the app. Keep it on your own computer or behind a private network/VPN until authentication is added. Do not expose port 5001 directly to the public internet. The app's default `HOST=127.0.0.1` is local-only; changing it to `0.0.0.0` makes it reachable on the network and is not safe by itself.

Set your own strong `SECRET_KEY`, enter only Page IDs and credentials for Pages you own or have permission to manage, and keep `.env` private; it is ignored by Git. Start with `AUTO_POSTING_ENABLED=false` and YouTube publishing disabled while checking generated content.

## Make your own GitHub repository

The configured Git remote currently points to `kiwi-fits/News`, which appears to be your friend's repository. Do not push your changes there.

1. Ask your friend whether they want you to fork their project or make a separate copy. A fork retains the source relationship; a separate repository is more independent.
2. Create the destination repository under your GitHub account. Do not include credentials or generated videos.
3. From your local project folder, inspect `git status` and make sure the files you intend to copy are included. This project uses Git LFS for audio, PNG, and TTF assets; ensure Git LFS is installed and those assets transfer successfully.
4. Point `origin` at your new repository, then push your own branch. Replace the placeholder with your repository URL:

   ```sh
   git remote rename origin friend
   git remote add origin https://github.com/YOUR-USERNAME/YOUR-REPOSITORY.git
   git push -u origin main
   ```

   If you intend to work from a newly cloned copy instead, clone your new repository and copy the project files into it. Never push to `friend` unless your friend explicitly asks you to.

## Run a private copy locally

Install Python 3.10+ and FFmpeg. From the project folder:

```sh
git lfs install
git lfs pull
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
cp .env.example .env
```

Edit `.env`: set a random `SECRET_KEY`, leave `AUTO_POSTING_ENABLED=false`, and leave all publishing credentials blank until you are ready. Then launch directly:

```sh
HOST=127.0.0.1 python app.py
```

Open `http://127.0.0.1:5001`. Use `python app.py` or `./start_studio.sh` for your own copy. The launcher does not pull code from Git; update your copy deliberately with Git when you are ready.

## Connect Facebook Page publishing

This publisher posts Reels to a Facebook **Page** you manage; it does not post to a personal profile. Your Facebook account needs the Page's `CREATE_CONTENT` task. Meta requires the Page token to have `pages_manage_posts`, `pages_read_engagement`, and `pages_show_list` permissions for Page video publishing. See Meta's [Page Videos requirements](https://developers.facebook.com/docs/graph-api/reference/page/videos/) and [Graph API Explorer guide](https://developers.facebook.com/docs/graph-api/guides/explorer/).

1. In Meta for Developers, create/select an app you control and open the Graph API Explorer.
2. Select your app and generate a User access token with `pages_show_list`, `pages_manage_posts`, and `pages_read_engagement`.
3. Query `/me/accounts?fields=id,name,access_token,tasks`. Copy the ID and Page `access_token` for your Page, and confirm the Page tasks include `CREATE_CONTENT`. Meta documents this endpoint at [User Accounts](https://developers.facebook.com/docs/graph-api/reference/user/accounts/).
4. Put those values in your local `.env` as `FB_PAGE_ID` and `FB_ACCESS_TOKEN`. Set `FB_GRAPH_API_VERSION=v27.0` (or another version currently supported by Meta), restart the app, and confirm the dashboard shows Facebook as connected.
5. Generate a reel and publish it manually once. Check that the right Page receives it before enabling any automation. Never paste the Page token into chat or commit `.env`.

The app uploads a Page Reel through Meta's start, file-upload, and finish steps. See Meta's [Page Video Reels reference](https://developers.facebook.com/docs/graph-api/reference/page/video_reels/) and [Reels Publishing collection](https://www.postman.com/meta/facebook/collection/0s8mnxu/facebook-api/).

## VPS deployment outline

Use an Ubuntu VPS with enough disk space and memory for FFmpeg video rendering. Install Python, Git, Git LFS, and FFmpeg; clone your own repository into `/opt/news-studio`; create the virtual environment and install `requirements.txt`; and create `/etc/news-studio.env` with mode `600`. Set at least `HOST=127.0.0.1`, a random `SECRET_KEY`, and `AUTO_POSTING_ENABLED=false`. Create a `newsstudio` service account, ensure it owns `/opt/news-studio`, copy `deploy/news-studio.service.example` to `/etc/systemd/system/news-studio.service`, then run `sudo systemctl daemon-reload`, `sudo systemctl enable --now news-studio`, and inspect logs with `sudo journalctl -u news-studio -f`. Access the dashboard through an SSH tunnel or a VPN. If you need a public URL, add authentication and HTTPS at a reverse proxy before making it reachable; the app itself currently has no login.

Keep the project directory writable by the service account: the app writes generated media and JSON state there. Back up the state JSON files and generated media. Do not commit `.env`, tokens, OAuth client secrets, or generated videos. Only enable automatic publishing after validating the account credentials, page permissions, posting frequency, and a manually generated sample.

## Upgrade checklist

- Add dashboard authentication and protect state-changing API routes before any public deployment.
- Replace the built-in Flask development server with a production WSGI server and supervise it as a service.
- Move mutable JSON state to a persistent data directory or a database; keep it out of disposable deployment storage.
- Pin and periodically update Python dependencies, and document the required FFmpeg version and fonts.
- Add a backup/restore procedure for history and scheduler state.
- Review Facebook/YouTube permissions, API quotas, and content before enabling unattended posting.

## What is still needed to finish deployment

I can prepare the repository changes here, but publishing it requires your destination GitHub repository and authenticated GitHub access. To proceed with an actual deploy, provide the URL of your own repository and tell me which VPS/provider you want to use. Do not paste API tokens or passwords into chat; configure those directly in the server's secret/environment settings.
