# Changelog

## v1.2.1 (December 2026)
- **Business Recorder** (`/brecorder/`) and **Pakistan Today** (`/pakistantoday/`) replace Dawn and The News, whose
  Cloudflare protection refuses requests from data-centre servers. Both are read from their public RSS feeds.
- Dawn and The News stay in the code, switched off by default (`NEWSHUB_SKIP_PAPERS=dawn,the_news`), so their
  archived stories keep their names and they can come back if the papers allow the server. Set it to `none` to try.
- A paper whose site returns no headlines (for example Dawn and The News, whose Cloudflare protection refuses requests
  from data-centre servers) is left out of the nav, the front page and the Daily News tabs instead of showing an
  empty box. Its page still opens, with a note.
- `NEWSHUB_SKIP_PAPERS` in `.env` (e.g. `dawn,the_news`) stops fetching those papers at all.
- 38 tests.

## v1.2 (December 2026)
- **Assistant**: a "May I help you?" chat button in the lower-right corner. It opens a panel in the right column below
  the top ad, answers questions about today's news, any archived day and Latest Sales, and opens the matching stories
  (with hover summaries and links to their archive day) or deals in the main panel. "Back to the page" restores it.
- Answers come from a local Ollama model (`OLLAMA_MODEL`, default `fauxpaslife/Moonlight-16B-A3B-Instruct`) that is
  given only the stories and deals NewsHub found, so it cannot invent headlines or prices. Dates such as "yesterday",
  "last week" or "12 December", store names and "under Rs 50,000" are understood. Off-topic questions are declined
  without a model call. If Ollama is unreachable, the search results are still shown.
- Rate limit per visitor (`ASSISTANT_PER_MINUTE`, default 12). Settings: `OLLAMA_URL`, `OLLAMA_MODEL`, `OLLAMA_TIMEOUT`.
- Ads: the chat never covers an ad; while it's open the sticky ad scrolls normally. Ad boxes now have a solid card.
- **Backdrop**: a newsroom (video wall, city clocks, desks) and a shopping mall (shopfronts, escalator, sale banners)
  behind the page, faded so the text stays easy to read.
- Deploy: Gunicorn `--threads 4 --timeout 120` and nginx `proxy_read_timeout 120s` (PDF guide, section 12).
- 35 tests.

## v1.1 (December 2026)
- **Archive** (`/archive/`): every collected story is stored in the database with its summary and kept for a year
  (`ARCHIVE_DAYS`, default 365). Browse by day on a calendar, or search headlines and summaries. Each day has its own
  page (`/archive/2026/12/25/`) listed in the sitemap.
- **Summaries are stored**: a hover summary is saved with its story the first time it's made, so it's never fetched
  again. `refresh_news` also summarises up to 30 new stories per run (`--summaries N`), one request a second.
- Stories older than a year are deleted automatically on each refresh.
- Feed publication dates are kept, so stories land on the right archive day.
- Admin: Headlines → Articles, to correct a summary or remove a story on a publisher's request.

## v1.0
- Shared headline cache (fixes Daily News under Gunicorn), Dawn restored, hover summaries, sidebar-only ads,
  About / Privacy / Terms / Contact pages, Latest Sales with affiliate deals, green and white banner.
