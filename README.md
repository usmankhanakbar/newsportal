# NewsHub (newsportal) v1.1

Headlines from Business Recorder, Pakistan Today, Express Tribune, Daily Times and The Nation on one page, with a short summary of every
story when you pause on a headline. Ads appear only in the right-hand sidebar.

## How it works

- `headlines/scraper.py` collects the headlines (RSS feeds first, the papers' pages as a fallback) into a cache stored
  in files (`.newscache/`), shared by all Gunicorn workers. Pages never wait for a scrape: they show what's cached and a
  refresh starts in the background when it's more than 10 minutes old. A lock file stops two refreshes running at once.
- `python manage.py refresh_news` refreshes on demand; the systemd timer below runs it every 10 minutes. Each run also
  stores new stories in the database (the archive), summarises up to 30 of them, and deletes stories older than
  `ARCHIVE_DAYS` (365).
- Archive: `/archive/` (calendar and search) and `/archive/YYYY/M/D/` (one day's stories with their summaries).
- `headlines/summarize.py` makes the hover summaries: it fetches the article (only from the five papers' domains),
  picks its two or three most informative sentences, and caches the result for a day. If it can't, it shows the
  publisher's own description.
- Latest Sales (`/sales/`): deals you add in the admin (Headlines → Deals) or import from a CSV with
  `python manage.py import_deals deals.csv`. Deals aren't scraped: store terms such as Daraz's forbid it. Use the
  stores' affiliate links so clicks can earn a commission; affiliate links get `rel="sponsored"` automatically.
- Assistant: the "May I help you?" button (bottom right) opens a chat panel in the right column, below the top ad.
  `headlines/assistant.py` searches the archive and the live deals for the question, then asks a local Ollama model
  (`OLLAMA_MODEL`, default `fauxpaslife/Moonlight-16B-A3B-Instruct`) to answer from those results only. The matching
  stories and deals open in the main panel. It only answers about the news, the archive and shopping; anything else
  is declined without calling the model. If Ollama is down it still lists what it found. Endpoint: `POST /api/assistant/`,
  rate-limited to `ASSISTANT_PER_MINUTE` (12) per visitor. While the chat is open, the sticky ad stops sticking so
  nothing ever covers an ad.
- Backdrop: `headlines/static/headlines/backdrop.svg` (a newsroom on the left, a shopping mall on the right), made by
  `tools/make_backdrop.py`.
- Ads: `headlines/templates/partials/ad.html`, used twice in `base.html`'s sidebar (300×250 and a sticky 300×600).
  A unit only appears once its slot ID is in `.env`. While `DJANGO_DEBUG=True`, dashed placeholders show where ads go.

## Run on your laptop

```bash
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env              # then set DJANGO_DEBUG=True in .env
python manage.py migrate
python manage.py refresh_news     # first fetch (about a minute)
python manage.py runserver
python manage.py test headlines   # 35 tests, no network or Ollama needed
```

## Deploy on the VPS (Gunicorn + nginx already set up)

```bash
cd ~/service/newsportal
git pull
venv/bin/pip install -r requirements.txt
cp -n .env.example .env && nano .env      # set DJANGO_SECRET_KEY (and the ad slot IDs once you have them)
chmod 600 .env
venv/bin/python manage.py migrate
venv/bin/python manage.py collectstatic --noinput
venv/bin/python manage.py refresh_news
sudo systemctl restart newsportal
```

The assistant needs Ollama on the VPS (about 12 GB of free memory for Moonlight; set `OLLAMA_MODEL=llama3.2` in `.env`
for a smaller one), and Gunicorn started with `--threads 4 --timeout 120` plus `proxy_read_timeout 120s;` in nginx so
slow answers don't time out. Section 12 of the PDF guide has the commands.

```bash
ollama pull fauxpaslife/Moonlight-16B-A3B-Instruct
```

Keep the headlines fresh every 10 minutes with a systemd timer (one-time setup):

```bash
sudo tee /etc/systemd/system/newsportal-refresh.service >/dev/null <<'EOF'
[Unit]
Description=Refresh NewsHub headlines
[Service]
Type=oneshot
User=ubuntu
WorkingDirectory=/home/ubuntu/service/newsportal
ExecStart=/home/ubuntu/service/newsportal/venv/bin/python manage.py refresh_news --if-stale
EOF
sudo tee /etc/systemd/system/newsportal-refresh.timer >/dev/null <<'EOF'
[Unit]
Description=Refresh NewsHub headlines every 10 minutes
[Timer]
OnBootSec=1min
OnUnitActiveSec=10min
[Install]
WantedBy=timers.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now newsportal-refresh.timer
systemctl list-timers | grep newsportal
```

## Google AdSense

See the step-by-step guide in the conversation or below. In short:

1. AdSense → **Sites** → add your site and request a review (the AdSense code and `google-adsense-account` meta tag
   are already in `base.html`, using `ADSENSE_CLIENT` from `.env`).
2. While you wait, make sure `ads.txt` is reachable at the **root** domain, not only the subdomain.
3. Once approved: **Ads → By ad unit → Display ads**, create a fixed 300×250 unit and a fixed 300×600 unit, and put their
   slot numbers in `.env` as `ADSENSE_SLOT_SIDEBAR_TOP` and `ADSENSE_SLOT_SIDEBAR_STICKY`. Restart.
4. **Ads → By site → Auto ads: off** for this site, so Google doesn't add ads outside the sidebar.
5. **Privacy & messaging → European regulations**: publish the consent message.

The full step-by-step guide (GoDaddy DNS, Gunicorn, nginx, HTTPS, AdSense, sales) is in
NewsHub-VPS-Deployment-Guide.pdf.
