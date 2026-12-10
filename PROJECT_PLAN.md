# Viral Content Studio — Full Project Plan

> **Goal:** Produce **25 unique short clips per day** and cross-post each to **YouTube Shorts, Instagram Reels, Facebook Reels, X (Twitter), and TikTok** — **125 publish actions/day** — at **$0 recurring cost**, using **Neon (Postgres)**, **Render (free web host)**, and free AI/worker tiers. No local LLM, no high-end computer.

---

## 0. TL;DR

- The existing repo (`main.py`, `app.py`, `src/`) is a **single-video prototype**, not a 25–100/day factory. Keep it as a reference/UI prototype; rebuild the pipeline core around a **queue**.
- Target architecture: **dashboard on Render Free** → **metadata in Neon** → **jobs dispatched by GitHub Actions cron** → **FFmpeg render on Oracle Always-Free ARM or your Mac / Actions runner** → **media in Cloudflare R2** → **publish via official platform APIs** → **status + metrics back in Neon**.
- **YouTube, Instagram, Facebook** can genuinely do 25/day per account at $0 in API fees.
- **X** only if your developer portal still offers the free write tier (~1,500 posts/month). Otherwise it becomes ~$11/month — not $0.
- **TikTok** is the one platform that **cannot do 25 public posts/day at $0 on one account**. Use **inbox drafts** (15/day + rolling backlog) or **2 accounts**. Full auto public posting requires an app audit that a personal tool will not pass.
- Use existing captions/transcripts whenever possible. Do **not** LLM-score every candidate. One caption call per final clip.
- Do **not** run FFmpeg/Whisper on Render Free (0.1 CPU / 512 MB / sleeps / ephemeral disk).

---

## 1. Target Workload (define it precisely)

| Metric | Daily | Monthly (30d) |
|---|---:|---:|
| Unique clips | 25 | 750 |
| Platforms per clip | 5 | 5 |
| Publish actions | 125 | 3,750 |
| Finished video (~30s/clip) | ~12.5 min | ~6.25 hours |
| Storage at ~40 MB/clip (short retention) | ~1 GB | ~30 GB raw |
| Metadata rows (clip × platform) | 125 | 3,750 |

### Source math

25 finished clips of ~30s ≈ 12.5 minutes of output. Because you discard weak candidates, you must *search* far more source than you publish:

| Selection ratio | Source needed/day |
|---|---:|
| 1 good clip per 5 min | ~2.1 hours |
| 1 per 10 min | ~4.2 hours |
| 1 per 15 min | ~6.3 hours |
| 1 per 20 min | ~8.3 hours |

**Plan for 4–8 hours of source/day**, typically **4–6 videos of 1–2 hours each**, and generate **6–10 candidates per source** to keep the best 25.

### Platform capacity check (2026)

| Platform | Limit that matters | 25/day result |
|---|---|---|
| YouTube | `videos.insert` ≈ 100 uploads/day/project (own quota bucket, ~1 unit each) | ✅ Fine |
| Instagram | ~50–100 API publishes / rolling 24h / professional account | ✅ Fine |
| Facebook | Page-level limits, well above 25 | ✅ Fine |
| X | Free write tier ~1,500 posts/month (if still offered) | ⚠️ 750/mo fits *only if free tier exists* |
| TikTok | ~15 posts/24h per creator; unaudited apps = `SELF_ONLY` | ❌ 25/day on one account not possible |

**TikTok resolution:** 15 inbox drafts/day + 10 carried to next day, or split across 2 accounts (13 + 12) if/when an approved public-posting path exists.

---

## 2. Current Repo Audit — What Works and What Breaks

This section records the concrete findings from the code review. **No code was changed**; these are the reasons the existing code cannot scale.

### 2.1 Outright bugs

| Location | Bug | Impact |
|---|---|---|
| `app.py` (`run_clip_job`, `run_ad_job`) | Removes `--skip-upload`, then appends `--upload`, which is **not a valid argparse flag** | Auto-upload jobs fail immediately |
| `app.py` `disconnect_account` | Uses undefined `logger` and `time` (never imported); Windows-only `taskkill` | `NameError` on error path; not cross-platform |
| `src/scheduler/social_scheduler.py` | Stores timezone-aware ISO (`+00:00`) but compares to naive `datetime.now().isoformat()` | Posts fire at the wrong time (off by local UTC offset) |
| `.env` handling | `python-dotenv` is in requirements but **never loaded**; `Config.__post_init__` only reads `os.getenv` | `.env` / `.env.example` instructions don't work |
| `requirements.txt` | `flask` missing; heavy deps (`rembg[gpu]`, torch, whisper) unpinned; unused `nltk`, `textstat`, `ffmpeg-python`, `pydub` | Web UI can't install as documented; dependency conflicts |
| `--clip-duration` | Parsed but **never used** in `ClipDetector._generate_candidates` (only min/max used); scoring favors ~35s | User's requested clip length ignored |
| CLI `both` mode | Report written to `output/` root, not the session dir; cleanup deletes temp | Messy outputs, lost intermediates |

### 2.2 Quality / correctness issues

- **Whisper word timestamps never enabled** (`word_timestamps` not set) → `words` always empty → captions are segment-level blocks, often too long.
- **Subtitle font size 18** on 1080×1920 → tiny, unreadable on mobile.
- **`ass=` FFmpeg filter path not escaped** for spaces/colons; silently falls back to no subtitles.
- **Clipping depends on sentence-ending punctuation.** On long unpunctuated Whisper output, candidate generation can yield **zero clips** (verified: 1-hour unpunctuated transcript → 2 boundaries → 0 candidates).
- **Double download:** `yt-dlp` runs twice per video (download + `_get_video_info`); downloads full 1080p; `_get_video_info` does not pass cookies.
- **Double/triple encode:** cut/re-encode, then burn subtitles in a second re-encode.
- **3D ad mode:** pure-Python per-pixel mesh + ~300 full-res PNG frames + `-preset slow` → **minutes to tens of minutes per ad**. Drop from the critical path.
- **Compositor:** hardcoded Linux font path (`/usr/share/fonts/truetype/dejavu/...`) fails on macOS/Windows; incomplete text escaping; silent copy-on-failure fallback.

### 2.3 Upload / security / ops issues

- **Selenium uploader** uses outdated selectors/URLs, fixed `time.sleep`, no captcha/2FA handling, checks login only by URL, and **reports success without verifying the post**. New Chrome + `ChromeDriverManager().install()` per upload; sequential.
- **Hardcoded credentials**: `admin/admin123`, hardcoded Flask secret key; binds `0.0.0.0`.
- **`/api/check-deps` missing `@login_required`**.
- **Scheduler starts at import** → duplicate workers under reloader/multi-worker; no retries; no recovery of stuck `processing` rows; 30s poll; single worker; default 24h interval.
- **Templates inject a remote script** from `localhost:8000` with an embedded API key (`uccc_...`) in both `index.html` and `login.html` — remove before any public deploy.
- **In-memory jobs** in `app.py` → restart loses everything.

### 2.4 What to keep vs replace

| Keep | Replace |
|---|---|
| Pipeline concept (ingest → transcribe → select → render → post) | Synchronous single-URL execution |
| FFmpeg usage | Double encodes, `-preset slow` |
| Whisper concept | Per-process `openai-whisper`; use captions first, then faster-whisper/free API |
| Basic caption styling | Segment SRT + tiny fonts; use word-level ASS |
| Flask dashboard as a starting point | In-memory jobs; move to a real queue |
| SQLite scheduler as a prototype | Timezone bugs, 24h interval, single worker |
| 3D ad concept | Pure-Python renderer — drop from critical path |

---

## 3. Recommended $0 Architecture

```
┌─────────────────────────────────────────────────────────────┐
│ Render Free Web Service                                       │
│   Dashboard + manual approve/reject + API endpoints           │
│   (NO video processing, NO upload workers)                    │
└───────────────┬─────────────────────────────────────────────┘
                │
                ▼
┌─────────────────────────────────────────────────────────────┐
│ Neon Free Postgres                                            │
│   sources, candidates, clips, posts, accounts, tokens,        │
│   job status, metrics                                         │
└───────────────┬─────────────────────────────────────────────┘
                │
                ▼
┌─────────────────────────────────────────────────────────────┐
│ GitHub Actions (cron every 15–30 min)                         │
│   Scheduling, queue dispatch, light orchestration             │
└───────────────┬─────────────────────────────────────────────┘
                │
                ▼
┌─────────────────────────────────────────────────────────────┐
│ Render worker: Oracle Always-Free ARM  (or your Mac)          │
│   FFmpeg single-pass render; optional CPU transcription       │
└───────────────┬─────────────────────────────────────────────┘
                │
                ▼
┌─────────────────────────────────────────────────────────────┐
│ Cloudflare R2 Free (10 GB, free egress)                       │
│   master clips + public HTTPS URLs for IG/FB/TikTok           │
└───────────────┬─────────────────────────────────────────────┘
                │
                ▼
┌─────────────────────────────────────────────────────────────┐
│ Platform APIs: YouTube · Instagram · Facebook · X · TikTok    │
│   (TikTok = inbox drafts at $0)                               │
└─────────────────────────────────────────────────────────────┘
```

### Component notes

- **Render Free:** 0.1 CPU / 512 MB / sleeps after 15 min idle / ephemeral disk / no free background workers or cron. Use **only** for the dashboard and API.
- **Neon Free:** 0.5 GB storage, autosuspend. **Metadata only** — no media, no full raw transcripts. Use the **pooled** connection string.
- **GitHub Actions:** 2-core / 7 GB / 14 GB disk, 6h/job max; 2,000 min/month private, unlimited-ish public. Great for scheduling and light orchestration; use as fallback renderer.
- **Oracle Always-Free ARM:** up to 4 OCPU / 24 GB — best free always-on render/CPU-transcription worker when available.
- **Your Mac (8-core / 16 GB):** fine for 20–30 clips/day renders; use as an occasional worker.
- **Cloudflare R2:** 10 GB free, free egress. 25 clips × ~40 MB ≈ 1 GB/day → use a **5–7 day lifecycle rule**. `r2.dev` public URLs are rate-limited/testing-only; add a custom domain later.
- **Free AI APIs:** Gemini Flash / Groq / Mistral / OpenRouter fallback chain. Cache every response in Neon.

---

## 4. AI Stack for $0 (No Local LLM)

The key principle: **minimize AI calls**.

### 4.1 Transcription — captions first

1. **YouTube sources:** pull auto-captions/subtitles with `yt-dlp` — free.
2. **Podcasts:** use RSS-provided transcripts.
3. **Only if none exist:** call a free transcription API.

Free-tier candidates: **Groq Whisper**, **Google Gemini Flash (audio)**, **Cloudflare Workers AI Whisper**, **Hugging Face Inference Providers**.

> **Rule:** at least **70–80% of sources must already have captions/transcripts**. Do not plan to transcribe 4–8 hours/day on free tiers. CPU Whisper on a free worker is too slow.

### 4.2 Ranking — cheap signals first, LLM last

Cheap heuristics (no AI):

- sentence/thought boundaries
- audio energy, silence ratio, speech rate
- question / number / emotion keywords
- scene changes, face presence

Then send **only the top 5–8 candidates per source** to a free LLM. Do **not** send 40 candidates.

### 4.3 Captions/metadata — one call per final clip

Generate title + caption + hashtags once per clip per platform (or once + templates). Do not re-ask per platform.

### 4.4 Daily AI budget (25 clips)

| Task | Calls/day |
|---|---:|
| Candidate ranking: 6 sources × top 8 | ~48 |
| Final caption/title: 25 clips | 25 |
| Platform metadata variations | templates (0) |
| **Total** | **~75–100** |

Build a **provider fallback chain** + **response cache** in Neon so you never pay twice for the same prompt.

---

## 5. Platform-by-Platform API Plan

### 5.1 YouTube Shorts — easiest, free

**2026 reality:** `videos.insert` has its own quota bucket — ~**100 uploads/day/project**, ~1 unit each. The old "1,600 units = 6 uploads/day" advice is outdated. 25/day fits without a quota increase.

Setup:
1. Google Cloud project → enable **YouTube Data API v3**.
2. OAuth consent screen → OAuth 2.0 client.
3. Scope: `https://www.googleapis.com/auth/youtube.upload`.
4. Authorize channel once → store refresh token securely.
5. Upload via resumable `videos.insert`; set title, description, tags, category, privacy, `madeForKids`.
6. Shorts: vertical/square, **≤ 3 minutes**.

Caveat: OAuth app in **Testing** mode → refresh tokens can expire ~7 days. Either re-auth weekly, publish the app, or complete verification.

### 5.2 Instagram Reels — free for your own account

For **your own** account you do **not** need full app review:
- Meta app stays in **Development Mode**.
- Add your IG account as an **Instagram Tester**, accept the invite.
- Only accounts with a role on the app are accessible.

Requirements:
1. Instagram **Business/Creator** account.
2. Linked **Facebook Page**.
3. Meta app at developers.facebook.com.
4. Permissions: `instagram_basic`, `instagram_content_publish`, `pages_show_list`, `pages_read_engagement`, `business_management`.
5. Long-lived user token → Page token → IG Business Account ID.

Publish flow:
1. `POST /{ig-user-id}/media` with `media_type=REELS`, **public HTTPS `video_url`**, caption, `share_to_feed`.
2. Poll `GET /{container-id}?fields=status_code` until `FINISHED`.
3. `POST /{ig-user-id}/media_publish` with `creation_id`.
4. Store media ID.
5. Check `GET /{ig-user-id}/content_publishing_limit` before bursts.

Limits: ~50–100 API publishes/24h (Meta docs have shown both; read your app's live limit). Video must be publicly fetchable → **R2 public URL**.

### 5.3 Facebook Reels — same Meta app

For your own Page, development mode is enough.

Requirements:
- Page admin access.
- Permissions: `pages_manage_posts`, `pages_read_engagement`, `publish_video`.
- Page access token.

Flow: start upload → upload video → finish/publish → store video ID. 25/day is well within normal Page limits.

### 5.4 X / Twitter — verify free tier first ⚠️

- Historically a free **write-only** tier (~**1,500 posts/month**).
- Multiple 2026 reports: new developers moved to **pay-per-use** (~**$0.015/post**; more with links).
- 25/day = 750/month → fits free tier, else ~**$11.25/month** (not $0).

**Action:** check your X developer portal. If pay-per-use, **drop X from the automated launch** and post manually or add budget later.

Technical flow: OAuth 2.0 PKCE (or 1.0a) → media upload endpoint → `POST /2/tweets` → respect 280-char and media limits.

### 5.5 TikTok — the blocker ❌ for full auto at $0

| Path | Scope | Result | Audit? |
|---|---|---|---|
| **Direct Post** | `video.publish` | App posts publicly | Required for anything except `SELF_ONLY` |
| **Upload to Inbox** | `video.upload` | Draft lands in creator inbox; finish on phone | Different gate; user action |

Unaudited Direct Post:
- `SELF_ONLY` only; account must be private.
- Up to 5 users/24h.
- ~15 posts/24h per creator (shared across Direct Post clients).

Audit explicitly rejects:
- Apps copying arbitrary content from other platforms.
- Utilities that post to accounts you/your team manage.

**→ A personal 25/day TikTok auto-poster will not pass the audit.**

Practical $0 options:
1. **Inbox drafts** — 15/day uploaded, you tap publish on phone (semi-automated).
2. **Two accounts** — 13 + 12 split (only if an approved public path exists).
3. **Approved third-party scheduler** — limited free tiers.
4. **Browser automation** — possible but violates platform expectations and risks bans; not for the core business.

**Launch choice:** TikTok = **inbox drafts, 15/day + 10 queued**.

---

## 6. Data Model (Neon / Postgres)

Keep it simple and media-free.

```
accounts
  id, platform, handle, access_token(enc), refresh_token(enc),
  token_expires_at, status(active|paused|needs_reauth), daily_cap

sources
  id, url, kind(youtube|podcast|upload|other), rights_status,
  duration_s, language, transcript_ref, created_at

candidates
  id, source_id, start_s, end_s, transcript_excerpt,
  features_json (energy, rate, faces, scenes, keywords),
  llm_score, status(new|selected|rejected)

clips
  id, candidate_id, master_url, content_hash, duration_s,
  caption_json, created_at

posts
  id, clip_id, platform, account_id, status
      (pending|uploading|processing|published|failed),
  scheduled_at (UTC timestamptz!), attempt_count, last_error,
  platform_post_id, published_url, created_at
  UNIQUE (clip_id, platform, account_id)   -- idempotency

jobs
  id, type(ingest|transcribe|select|render|publish),
  payload_json, status, run_after, attempts, locked_at

metrics
  id, post_id, views, watch_time_s, likes, comments, shares, fetched_at

llm_cache
  id, prompt_hash, model, response_json, created_at
```

**Rules**
- All timestamps **`timestamptz` in UTC**. Never compare naive vs aware.
- `UNIQUE (clip_id, platform, account_id)` prevents double-post on retry.
- Use `SELECT ... FOR UPDATE SKIP LOCKED` (or a `locked_at` lease) for workers.
- Store **only the clip transcript excerpt**, not full-hour transcripts.
- Encrypt tokens (app-level secret from env); never in the frontend.

---

## 7. Pipeline Design

### 7.1 Stages

```
Source registry ──► Ingest ──► Transcribe (captions first) ──► Analyze/Rank
      ──► QC gate (auto + optional human) ──► Render (single pass)
      ──► Distribute (APIs) ──► Verify ──► Metrics ──► Feedback
```

### 7.2 Candidate generation

- Use VAD to drop silence/dead air.
- Align cuts to sentence/thought boundaries (use word timestamps when available).
- Generate 15–60s windows with overlap; keep exact start/end + transcript + word timings.
- Capture features: audio energy, silence ratio, speech rate, scene changes, faces, laughter/applause/music probability, position in source.

### 7.3 Scoring signals

1. **Hook** — first 1–3s: question, number, contradiction, strong claim.
2. **Payoff** — resolves the thought; no mid-sentence cut.
3. **Emotion** — energy, pitch variance, laughter, applause.
4. **Curiosity gap** — open loop, secret, surprise, conflict.
5. **Pace** — words/sec, silence ratio.
6. **Visual** — faces, scene changes, not static slides.
7. **Novelty** — not a duplicate (content hash / embedding).
8. **Platform fit** — duration, aspect ratio, topic.

Score cheap signals first; send **top 8–12 per source** to a free LLM with a strict rubric.

### 7.4 Rendering — ONE encode per clip

Single FFmpeg pass does:
- trim source segment
- auto-reframe to 9:16 (face/subject tracking; or center-crop fallback)
- scale/crop/pad
- **burn word-level ASS subtitles** (generated before render)
- add logo/watermark/progress bar
- normalize loudness to ~−14 LUFS
- encode H.264/AAC (or hardware NVENC/VideoToolbox)

Rules:
- Avoid `-preset slow`; use `fast`/`medium` for volume.
- One **master** per clip; platform variants only if required.
- 1080×1920, 30 fps, 20–45s, **no platform watermark**.

### 7.5 Distribution

- Durable queue with `pending → uploading → processing → published/failed`.
- **Per-account, per-platform rate limits + daily caps.**
- Jittered scheduling (post every 30–45 min, not all at once).
- Retries with exponential backoff + dead-letter.
- **Idempotency keys** so retries never double-post.
- Alerts on token expiry / captcha / repeated failure.
- Store published URL + platform post ID; **verify the post exists** before marking published.

### 7.6 Feedback loop

- Ingest views / watch time / retention / likes / comments / shares per post.
- Join metrics back to clip features.
- Train a small ranking model (LightGBM/XGBoost) on "what worked for this account".
- A/B test hooks, titles, caption styles, durations.
- Start with human review of 10–20 clips/day for ~2 weeks; automate once selection agrees ~80% of the time.

---

## 8. Cross-Posting Rules (same clip, 5 platforms)

Use one clean master per clip:
- 1080×1920, H.264, AAC, 30 fps
- 20–45 seconds
- no TikTok/Instagram watermark
- loudness ~−14 LUFS
- captions in safe area

Per-platform metadata:

| Platform | Metadata |
|---|---|
| YouTube | Title ≤100 chars, description, tags, category, thumbnail, `madeForKids` |
| Instagram | Caption ≤2,200 chars, ≤30 hashtags, cover image |
| Facebook | Description, Page/Reels metadata |
| TikTok | Caption, hashtags, privacy, interaction settings |
| X | ≤280 chars, alt text, short hashtags |

- **Vary the first line and hashtags** per platform; identical spam-like text raises risk.
- Stagger 125 actions across the day.
- Track a **content hash per clip/platform** so you never repost the same clip.

---

## 9. Throughput & Daily Schedule

### 9.1 Daily operating schedule (example)

| Time (UTC) | Job |
|---|---|
| 00:00 | Ingest 4–6 sources; fetch captions/transcripts |
| 00:30 | Generate candidates; local audio/visual scoring |
| 01:00 | LLM-rank top candidates; select 25 |
| 01:30 | Render batch 1 (13 clips) |
| 02:15 | Render batch 2 (12 clips) |
| 03:00 | Upload YouTube batch; start FB/IG |
| 08:00–22:00 | Publish staggered across platforms |
| 09:00–16:00 | TikTok inbox drafts, 15/day |
| Next day | Fetch metrics; update ranking features |

You do **not** need a 24/7 worker if GitHub Actions triggers the pipeline. You **do** need one reliable render target (Oracle / Mac / Actions) and a queue that survives restarts.

### 9.2 Time estimates

| Stage | Daily load | Realistic time |
|---|---|---|
| Ingest | 4–8 hours of source | Network-bound |
| Transcription | captions-first; fallback API | minutes (captions) |
| Candidate analysis | 6 sources × 6–10 candidates | seconds–minutes |
| LLM ranking | ~48 calls | minutes (rate-limited) |
| Rendering | 25 × 30–45s, single pass | ~25–50 min on 2-core |
| Uploads (APIs) | 125 calls | seconds each + async processing |
| TikTok drafts | 15 | minutes |

**Render budget:** 750–1,500 min/month on GitHub Actions private (2,000 min allowance) — fits but tight; prefer Oracle/Mac if possible.

---

## 10. Reliability & Token Plan (what breaks first)

| Platform | Token lifetime | Refresh plan |
|---|---|---|
| YouTube | Access ~1h; refresh long-lived in prod, ~7 days in testing | Refresh hourly; re-auth weekly if testing |
| Instagram/Meta | Long-lived user token ~60 days | Refresh ~day 45; store Page token |
| Facebook | Page token (often long-lived) | Refresh with user token |
| TikTok | Access ~24h; refresh ~365 days | Refresh daily |
| X | Access/refresh per X app rules | Refresh per rules |

Operational rules:
- Store tokens **encrypted** in Neon; client secrets in **Render env vars / GitHub Secrets**.
- Status machine + polling; store published URL/ID.
- Per-account rate limiter + manual "pause account" switch.
- Alert on token expiry, captcha, repeated upload failure.
- Recover stuck `processing` rows on startup (lease/timeout).
- Scheduler runs in **one** place only (never at import; guard against multi-worker).

---

## 11. Phased Rollout (30 days)

### Week 1 — Vertical slice (5–10 clips/day)
- Create Neon schema + R2 bucket.
- Get **YouTube OAuth** working end-to-end.
- Get **Meta app + IG Tester + FB Page** working.
- Render 1 clip → upload to YouTube, IG, FB.
- **Manual approval for every clip.**
- Freeze the old repo as a prototype; do not scale it.

### Week 2 — Batch + queue (15–20 clips/day)
- Add scheduled **GitHub Actions** workflow.
- Add **free LLM fallback chain** + Neon cache.
- Add retries, status tracking, dead-letter.
- Add **TikTok inbox drafts**.
- Test X free tier; include only if available.

### Week 3 — Quality + metadata (20–25 clips/day)
- Automate selection: heuristics + LLM top-N.
- Add **per-platform metadata variants**.
- Add **duplicate detection** (content hash/embeddings).
- Add basic metrics ingestion (views/likes) for feedback.

### Week 4 — Tune + harden (25–30 clips/day)
- Tune ranking on performance data.
- Add account health checks + token-expiry alerts.
- Keep human review for a 10% sample.
- Add monitoring, cost tracking, alerting.

> **Do not jump to full automation by scaling the current script.** You will generate low-quality clips and burn accounts.

---

## 12. Risk Register

| Risk | Severity | Mitigation |
|---|---|---|
| TikTok cannot do 25 public/day at $0 on one account | High | Inbox drafts 15/day + backlog, or 2 accounts |
| X may not be free for new developers | High | Check portal; drop X from auto-launch if pay-per-use |
| Free AI quotas too small | High | Captions-first; top-8 ranking; cache responses |
| Free-tier reliability (Render sleep, Neon autosuspend, Actions minutes, `r2.dev` throttle) | Medium | Split responsibilities; Oracle/Mac worker; custom R2 domain later |
| OAuth token expiry / re-auth | Medium | Refresh jobs + expiry alerts |
| Source supply & rights | High | Prefer owned/licensed/CC content; keep rights record per source |
| Platform spam/"reused content" policy | High | Transformative edits; vary captions; conservative per-account caps; multiple accounts |
| Copyright / reposting third-party video | High | Use owned/licensed sources; document rights |
| Security: hardcoded creds, injected remote script, public bind | High | Remove before deploy; env secrets; `@login_required`; auth |
| Browser-automation bans (if used) | High | Prefer official APIs; avoid for core business |

**Legal/ToS note:** A technically working 25/day pipeline that violates platform rules will not last. Prefer owned/licensed content and transformative edits; disclose AI where required.

---

## 13. Launch Configuration (recommended)

| Item | Value |
|---|---|
| Unique clips/day | 20 → 25 |
| YouTube | 20–25/day, 1 channel (API) |
| Instagram | 20–25/day, 1 professional account (API, dev mode) |
| Facebook | 20–25/day, 1 Page (API, dev mode) |
| X | 20–25/day **only if** free write tier exists |
| TikTok | 15 inbox drafts/day + rolling backlog (or 2 accounts 13/12) |
| Render target | Oracle Always-Free ARM or Mac; GitHub Actions fallback |
| Storage | Cloudflare R2, 5–7 day lifecycle |
| AI | Free APIs; one caption call/clip; top-8 ranking/source |
| DB | Neon Free, metadata only, UTC `timestamptz`, pooled connection |
| Dashboard | Render Free (no processing) |
| Review | 100% manual week 1; 10% sample after |

---

## 14. Immediate Next Steps

1. **Freeze the current repo as a prototype** — do not scale it.
2. **Create the three developer apps now** (approval takes time):
   - Google Cloud project + YouTube Data API v3 + OAuth client
   - Meta app + IG Tester + FB Page + permissions
   - TikTok developer app (for inbox upload path)
3. **Set up Neon** (schema above) and **Cloudflare R2** (bucket + lifecycle).
4. **Build the first vertical slice:** one source → one transcript → 3 candidates → one render → **upload to YouTube only**.
5. **Add Instagram + Facebook** once the Meta app works in dev mode with your own accounts.
6. **Add TikTok inbox drafts** (not direct public posting).
7. **Add X only if the free write tier is still available.**
8. **Then scale to 20–25 clips/day** using GitHub Actions + Oracle/Mac workers.

---

## 15. One-Paragraph Summary

Build a **queue-based, caption-first clip factory** with a **Render Free dashboard**, **Neon metadata**, **GitHub Actions orchestration**, **FFmpeg single-pass rendering on free compute (Oracle ARM or your Mac)**, **Cloudflare R2 media storage**, and **official platform APIs** for YouTube, Instagram, and Facebook. Verify every post, enforce per-account rate limits and idempotency, and feed performance metrics back into selection. Treat **X as conditional** (check the free write tier) and **TikTok as inbox-drafts-only at $0**. Start at 20 clips/day with manual review, prove quality and upload reliability, then scale the same pipeline to 25/day — never by scaling the existing single-video Selenium prototype.
