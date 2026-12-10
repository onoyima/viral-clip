# Viral Content Studio

> **Two powerful tools. One unified platform.**
> Auto-generate viral short clips from any video — AND create stunning 3D animated product ads — all from the command line, fully local, no paid APIs required.

---

## Features

### 🎬 Mode 1 — Viral Clip Generator
- **Multi-platform download**: YouTube, TikTok, Instagram, Facebook (via `yt-dlp`)
- **Local AI transcription**: OpenAI Whisper runs on your machine (no API cost)
- **Smart viral detection**: Rule-based heuristics (keywords, pace, hooks) + optional local LLM scoring via Ollama
- **9:16 vertical formatting**: Auto-crops with blurred background for TikTok/Reels
- **Subtitle burning**: Styled captions (modern / bold / minimal / tiktok) burned into video
- **Auto-posting**: Selenium browser automation for TikTok, Instagram Reels, Facebook Reels

### 📦 Mode 2 — 3D Product Ad Generator
- **AI background removal**: `rembg` (U²Net) isolates the product
- **Depth estimation**: Intel MiDaS generates a depth map for 3D effect
- **3D mesh generation**: Converts image + depth into Wavefront `.obj` geometry
- **6 animation types**: Rotate, zoom, rotate+zoom, pan, orbit, float
- **5 style presets**: Cinematic, minimal, dynamic, elegant, tech
- **Synthetic music**: Royalty-free background tracks generated from numpy
- **Text / logo / watermark** overlays via FFmpeg
- **Vertical 9:16** format — optimised for TikTok/Reels

### 🚀 Mode 3 — Both
Generate viral clips AND a 3D product ad in one run, then upload everything to social media.

---

## Requirements

| Dependency | Purpose |
|---|---|
| Python 3.8+ | Runtime |
| FFmpeg | Video processing (all modes) |
| yt-dlp | Video downloading (clip mode) |
| Chrome/Chromium | Browser automation for uploading |
| 4 GB+ RAM | Minimum (8 GB+ recommended) |
| CUDA GPU | Optional — speeds up Whisper & MiDaS |
| Ollama | Optional — local LLM for better clip scoring |

---

## Quick Start

```bash
# 1. Install Python dependencies
pip install -r requirements.txt

# 2. Copy and configure credentials
cp .env.example .env

# 3. Run
python main.py --help
```

---

## Usage

### Generate viral clips from a video
```bash
python main.py clip "https://youtube.com/watch?v=VIDEO_ID"

# Advanced
python main.py clip "https://youtube.com/watch?v=VIDEO_ID" \
    --whisper-model small \
    --num-clips 5 \
    --clip-duration 30 \
    --caption-style tiktok \
    --platforms tiktok instagram
```

### Generate a 3D product ad from an image
```bash
python main.py ad product.jpg

# Advanced
python main.py ad product.jpg \
    --style cinematic \
    --animation rotate_zoom \
    --duration 15 \
    --add-text "Buy Now — 50% Off!" \
    --music upbeat \
    --bg-color "#1a1a2e" \
    --bg-gradient
```

### Generate BOTH clips and a 3D ad in one run
```bash
python main.py both "https://youtube.com/watch?v=VIDEO_ID" \
    --product shoes.png \
    --style dynamic \
    --animation orbit \
    --add-text "Shop Now!" \
    --music upbeat \
    --num-clips 3 \
    --platforms tiktok instagram facebook
```

### Dry run (no upload)
```bash
python main.py clip "URL" --skip-upload
python main.py ad product.jpg --skip-upload
```

---

## CLI Reference

### Shared options (all modes)
| Option | Description | Default |
|---|---|---|
| `--output-dir` | Output folder | `output` |
| `--temp-dir` | Temp folder | `temp` |
| `--keep-temp` | Keep temp files | False |
| `--device` | `cpu` / `cuda` / `auto` | `auto` |
| `--skip-upload` | Generate only, no posting | False |
| `--dry-run` | Run without uploading | False |
| `--platforms` | Platforms to post to | tiktok instagram facebook |
| `--cookies-from-browser` | Extract cookies from browser | None |

### Clip mode options
| Option | Description | Default |
|---|---|---|
| `url` | Video URL | Required |
| `--whisper-model` | tiny / base / small / medium / large | `base` |
| `--num-clips` | Clips to generate | `5` |
| `--clip-duration` | Target clip duration (s) | `30` |
| `--min-duration` | Minimum duration (s) | `15` |
| `--max-duration` | Maximum duration (s) | `60` |
| `--use-llm` | Enable Ollama scoring | False |
| `--ollama-model` | Ollama model name | `llama3` |
| `--caption-style` | modern / minimal / bold / tiktok | `modern` |
| `--skip-subtitles` | Skip subtitle burning | False |
| `--language` | Transcription language | `auto` |

### Ad mode options
| Option | Description | Default |
|---|---|---|
| `image` | Product image path | Required |
| `--output` | Output video path | Auto-generated |
| `--style` | cinematic / minimal / dynamic / elegant / tech | `cinematic` |
| `--duration` | Video length (s) | `10` |
| `--fps` | Frames per second | `30` |
| `--resolution` | WIDTHxHEIGHT | `1080x1920` |
| `--animation` | rotate / zoom / rotate_zoom / pan / orbit / float | `rotate_zoom` |
| `--bg-color` | Background hex colour | `#1a1a1a` |
| `--bg-gradient` | Use gradient background | False |
| `--add-text` | Text overlay | None |
| `--text-position` | top / center / bottom | `bottom` |
| `--music` | upbeat / calm / epic / corporate / none | None |
| `--music-file` | Custom audio file path | None |
| `--logo` | Logo image to overlay | None |
| `--watermark` | Watermark text | None |
| `--no-3d` | Use 2D animation only | False |
| `--mesh-quality` | low / medium / high | `medium` |

---

## Project Structure

```
viral_clip_generator/           ← Root (unified project)
├── main.py                     ← Unified entry point (clip / ad / both)
├── requirements.txt            ← Merged dependencies
├── .env.example                ← Credentials template
├── src/
│   ├── utils/
│   │   ├── config.py           ← Unified Config dataclass
│   │   └── file_manager.py     ← Unified file path manager
│   │
│   ├── downloaders/
│   │   └── video_downloader.py ← yt-dlp wrapper
│   ├── transcribers/
│   │   └── whisper_transcriber.py ← Local Whisper
│   ├── clippers/
│   │   ├── clip_detector.py    ← Viral scoring (rule + LLM)
│   │   └── video_clipper.py    ← FFmpeg 9:16 cutter
│   ├── subtitles/
│   │   └── subtitle_generator.py ← SRT/ASS + metadata
│   ├── uploaders/
│   │   └── social_media_uploader.py ← Selenium automation
│   ├── llm/
│   │   └── ollama_client.py    ← Local LLM client
│   │
│   ├── image_processing/
│   │   ├── background_remover.py ← rembg / U²Net
│   │   └── depth_estimator.py    ← Intel MiDaS
│   ├── mesh_generation/
│   │   └── mesh_builder.py     ← OBJ mesh from image+depth
│   ├── animation/
│   │   └── animator.py         ← 3D/2D software renderer
│   ├── video_generation/
│   │   └── video_renderer.py   ← FFmpeg frame assembly
│   ├── audio/
│   │   └── audio_generator.py  ← Synthetic music (numpy)
│   └── compositor/
│       └── video_compositor.py ← Final video compositing
│
├── output/                     ← Generated videos saved here
├── temp/                       ← Working files (auto-deleted)
├── cookies/                    ← Cookie files for yt-dlp
└── product_3d_ad_generator/    ← Original standalone 3D tool (kept for reference)
```

---

## Auto-Upload Setup

### Method 1 — Environment variables
```bash
# Copy template and fill in credentials
cp .env.example .env
```

### Method 2 — Manual first login (recommended)
1. Run with `--skip-upload` to generate clips first
2. Run normally — browser opens for first login
3. Complete login & 2FA manually
4. Session saved in `temp/chrome_profile_*`
5. Future runs use the saved session automatically

### Method 3 — Cookie files
Export cookies from your browser (Netscape format) and save as `cookies/cookies.txt`.

---

## Whisper Model Guide

| Model | Size | VRAM | Speed |
|---|---|---|---|
| `tiny` | 39M | ~1 GB | Fastest |
| `base` | 74M | ~1 GB | Fast (**recommended start**) |
| `small` | 244M | ~2 GB | Good |
| `medium` | 769M | ~5 GB | Better |
| `large-v3` | 1550M | ~10 GB | Best quality |

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `yt-dlp not found` | `pip install -U yt-dlp` |
| `FFmpeg not found` | Install FFmpeg and add to PATH |
| `rembg not found` | `pip install rembg[gpu]` |
| `CUDA out of memory` | Add `--device cpu` or use smaller Whisper model |
| `Upload failed` | Use `--skip-upload`, upload manually; check logs/ |
| `Login failed` | Complete 2FA in the opened browser; session will be saved |
| Text not showing in ad | Install DejaVu fonts or use `--watermark` alternative |

---

## License

MIT — Free for personal and commercial use.

## Disclaimer

Respect each platform's Terms of Service and copyright laws. The authors are not responsible for misuse.
