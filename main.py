#!/usr/bin/env python3
"""
# ==============================================================
#           Viral Content Studio - Unified Entry Point         
#                                                              
#  MODE 1 - Viral Clip Generator                               
#    Download -> Transcribe -> Detect -> Cut -> Subtitle -> Upload  
#                                                              
#  MODE 2 - 3D Product Ad Generator                            
#    Image -> BG Remove -> Depth -> Mesh -> Animate -> Video -> Post 
#                                                              
#  MODE 3 - Both (generate clips AND a 3D ad for a product)   
# ==============================================================

Usage:
    # Viral clip from YouTube
    python main.py clip "https://youtube.com/watch?v=VIDEO_ID"

    # 3D product ad from image
    python main.py ad product.jpg --style cinematic --animation rotate_zoom

    # Both -- clip a video AND create a 3D ad, then upload everything
    python main.py both "https://youtube.com/watch?v=VIDEO_ID" --product product.jpg
"""

import os
import sys
import argparse
import json
import shutil
from pathlib import Path
from typing import List, Optional, Dict
from datetime import datetime
import concurrent.futures

from loguru import logger
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.table import Table
from rich.panel import Panel

# Ensure local ffmpeg (downloaded) is discoverable
_ffmpeg_local = Path("tools/ffmpeg_extracted2/ffmpeg-7.1-essentials_build/bin")
if _ffmpeg_local.exists():
    os.environ["PATH"] = str(_ffmpeg_local.resolve()) + os.pathsep + os.environ.get("PATH", "")

# -- path setup ----------------------------------------------------------------
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

# -- Clip Generator modules ----------------------------------------------------
from src.downloaders.video_downloader import VideoDownloader
from src.transcribers.whisper_transcriber import WhisperTranscriber
from src.clippers.clip_detector import ClipDetector
from src.clippers.video_clipper import VideoClipper
from src.subtitles.subtitle_generator import SubtitleGenerator
from src.uploaders.social_media_uploader import SocialMediaUploader

# -- 3D Ad Generator modules ---------------------------------------------------
from src.image_processing.background_remover import BackgroundRemover
from src.image_processing.depth_estimator import DepthEstimator
from src.mesh_generation.mesh_builder import MeshBuilder
from src.animation.animator import Animator
from src.video_generation.video_renderer import VideoRenderer
from src.audio.audio_generator import AudioGenerator
from src.compositor.video_compositor import VideoCompositor

# -- Shared utilities ----------------------------------------------------------
from src.utils.config import Config
from src.utils.file_manager import FileManager

console = Console()


# ==============================================================================
# LOGGING
# ==============================================================================

def setup_logging():
    log_dir = Path("logs")
    log_dir.mkdir(exist_ok=True)
    logger.remove()
    logger.add(
        sys.stderr,
        format="<green>{time:HH:mm:ss}</green> | <level>{level:<8}</level> | "
               "<cyan>{name}</cyan>:<cyan>{line}</cyan> - <level>{message}</level>",
        level="INFO",
    )
    logger.add(
        log_dir / "viral_content_studio_{time}.log",
        rotation="10 MB",
        retention="7 days",
        level="DEBUG",
    )


# ==============================================================
# PROGRESS REPORTING
# ==============================================================

def print_progress(percent: int):
    """Print progress for the web UI to pick up."""
    print(f"[PROGRESS: {percent}%]", flush=True)


# ==============================================================
# ARGUMENT PARSING
# ==============================================================

def parse_args():
    parser = argparse.ArgumentParser(
        description="Viral Content Studio -- Clip Generator + 3D Ad Generator",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python main.py clip "https://youtube.com/watch?v=..."
  python main.py ad product.jpg --style cinematic --animation rotate_zoom --music upbeat
  python main.py both "https://youtube.com/watch?v=..." --product shoes.png --add-text "Shop Now!"
        """,
    )

    subparsers = parser.add_subparsers(dest="mode", required=True)

    # --- shared args helper ------------------------------------------------
    def add_shared_args(p):
        p.add_argument("--output-dir", default="output", help="Output directory (default: output)")
        p.add_argument("--temp-dir",   default="temp",   help="Temp directory (default: temp)")
        p.add_argument("--keep-temp",  action="store_true", help="Keep temporary files")
        p.add_argument("--device",     default="auto", choices=["auto", "cpu", "cuda"], help="Compute device")
        p.add_argument("--resolution", default="1080x1920", help="Output resolution (e.g. 1080x1920)")

    def add_upload_args(p):
        p.add_argument("--platforms",  nargs="+", default=["tiktok", "instagram", "facebook"],
                       choices=["tiktok", "instagram", "facebook", "youtube"])
        p.add_argument("--skip-upload",    action="store_true", help="Skip uploading to social media")
        p.add_argument("--dry-run",        action="store_true", help="Generate but do not upload")
        p.add_argument("--cookies-from-browser", default=None,
                       help="Extract cookies from browser (chrome, firefox...)")

    def add_clip_args(p):
        p.add_argument("url",              help="Video URL (YouTube, TikTok, Instagram, Facebook)")
        p.add_argument("--whisper-model",  default="base",
                       choices=["tiny", "base", "small", "medium", "large", "large-v2", "large-v3"])
        p.add_argument("--num-clips",      type=int, default=5)
        p.add_argument("--clip-duration",  type=int, default=30)
        p.add_argument("--min-duration",   type=int, default=15)
        p.add_argument("--max-duration",   type=int, default=60)
        p.add_argument("--use-llm",        action="store_true")
        p.add_argument("--ollama-model",   default="llama3")
        p.add_argument("--skip-subtitles", action="store_true")
        p.add_argument("--caption-style",  default="modern",
                       choices=["modern", "minimal", "bold", "tiktok"])
        p.add_argument("--language",       default="auto")

    def add_ad_args(p):
        p.add_argument("--style",          default="cinematic",
                       choices=["cinematic", "minimal", "dynamic", "elegant", "tech"])
        p.add_argument("--duration",       type=int, default=10)
        p.add_argument("--fps",            type=int, default=30)
        p.add_argument("--animation",      default="rotate_zoom",
                       choices=["rotate", "zoom", "rotate_zoom", "pan", "orbit", "float"])
        p.add_argument("--bg-color",       default="#1a1a1a")
        p.add_argument("--bg-gradient",    action="store_true")
        p.add_argument("--add-text",       default=None)
        p.add_argument("--text-position",  default="bottom", choices=["top", "center", "bottom"])
        p.add_argument("--music",          default=None,
                       choices=["upbeat", "calm", "epic", "corporate", "none"])
        p.add_argument("--music-file",     default=None)
        p.add_argument("--logo",           default=None)
        p.add_argument("--watermark",      default=None)
        p.add_argument("--no-3d",          action="store_true")
        p.add_argument("--mesh-quality",   default="medium", choices=["low", "medium", "high"])
        p.add_argument("--seed",           type=int, default=None)

    # --- CLIP sub-command --------------------------------------------------
    clip_p = subparsers.add_parser("clip", help="Generate viral clips from a video URL")
    add_clip_args(clip_p)
    add_upload_args(clip_p)
    add_shared_args(clip_p)

    # --- AD sub-command ----------------------------------------------------
    ad_p = subparsers.add_parser("ad", help="Generate a 3D product ad from an image")
    ad_p.add_argument("image", help="Path to product image")
    ad_p.add_argument("--output", "-o", default=None, help="Output video path")
    add_ad_args(ad_p)
    add_upload_args(ad_p)
    add_shared_args(ad_p)

    # --- BOTH sub-command --------------------------------------------------
    both_p = subparsers.add_parser("both",
                                   help="Generate viral clips AND a 3D product ad, then upload both")
    both_p.add_argument("url",       help="Video URL for clip generation")
    both_p.add_argument("--product", required=True, help="Product image for 3D ad generation")
    add_clip_args(both_p)
    add_ad_args(both_p)
    add_upload_args(both_p)
    add_shared_args(both_p)

    return parser.parse_args()


# ==============================================================================
# DISPLAY HELPERS
# ==============================================================================

def display_clips(clips: List[Dict]):
    if not clips:
        return
    table = Table(title="? Generated Viral Clips")
    table.add_column("#", style="cyan", justify="center")
    table.add_column("File", style="green")
    table.add_column("Duration", style="yellow")
    table.add_column("Score", style="magenta")
    table.add_column("Title", style="white")

    for i, clip in enumerate(clips, 1):
        table.add_row(
            str(i),
            Path(clip["path"]).name,
            f"{clip['duration']:.1f}s",
            f"{clip['score']:.2f}",
            clip.get("title", "N/A")[:45],
        )
    console.print(table)


def display_ad(result: Dict):
    table = Table(title="? Generated 3D Ad")
    table.add_column("Property", style="cyan")
    table.add_column("Value",    style="green")
    for k, v in result.items():
        table.add_row(str(k), str(v))
    console.print(table)


def display_uploads(uploads: List[Dict]):
    if not uploads:
        return
    table = Table(title="? Upload Results")
    table.add_column("Platform", style="cyan")
    table.add_column("Status",   style="green")
    table.add_column("URL",      style="blue")
    for u in uploads:
        status = "OK Success" if u.get("success") else "? Failed"
        table.add_row(u.get("platform", "?"), status, u.get("url", u.get("error", "N/A"))[:60])
    console.print(table)


# ==============================================================================
# BUILD CONFIG FROM ARGS
# ==============================================================================

def build_config(args) -> Config:
    w, h = (1080, 1920)
    if hasattr(args, "resolution") and args.resolution:
        w, h = map(int, args.resolution.split("x"))

    return Config(
        mode=args.mode,
        # whisper
        whisper_model=getattr(args, "whisper_model", "base"),
        device=getattr(args, "device", "auto"),
        language=getattr(args, "language", "auto"),
        # clip detection
        num_clips=getattr(args, "num_clips", 5),
        clip_duration=getattr(args, "clip_duration", 30),
        min_duration=getattr(args, "min_duration", 15),
        max_duration=getattr(args, "max_duration", 60),
        use_llm=getattr(args, "use_llm", False),
        ollama_model=getattr(args, "ollama_model", "llama3"),
        # clip output
        skip_upload=getattr(args, "skip_upload", False),
        skip_subtitles=getattr(args, "skip_subtitles", False),
        caption_style=getattr(args, "caption_style", "modern"),
        platforms=getattr(args, "platforms", ["tiktok", "instagram", "facebook"]),
        dry_run=getattr(args, "dry_run", False),
        cookies_from_browser=getattr(args, "cookies_from_browser", None),
        # 3d ad
        style=getattr(args, "style", "cinematic"),
        duration=getattr(args, "duration", 10),
        fps=getattr(args, "fps", 30),
        width=w,
        height=h,
        animation_type=getattr(args, "animation", "rotate_zoom"),
        bg_color=getattr(args, "bg_color", "#1a1a1a"),
        bg_gradient=getattr(args, "bg_gradient", False),
        add_text=getattr(args, "add_text", None),
        text_position=getattr(args, "text_position", "bottom"),
        music=getattr(args, "music", None),
        music_file=getattr(args, "music_file", None),
        logo=getattr(args, "logo", None),
        watermark=getattr(args, "watermark", None),
        no_3d=getattr(args, "no_3d", False),
        mesh_quality=getattr(args, "mesh_quality", "medium"),
        seed=getattr(args, "seed", None),
        # shared
        output_dir=getattr(args, "output_dir", "output"),
        temp_dir=getattr(args, "temp_dir", "temp"),
        keep_temp=getattr(args, "keep_temp", False),
    )


# ==============================================================================
# PIPELINE -- VIRAL CLIP GENERATION
# ==============================================================================

def run_clip_pipeline(url: str, config: Config, file_manager: FileManager,
                      progress: Progress) -> List[Dict]:
    """Full clip generation pipeline. Returns list of clip result dicts."""

    clips_out = []

    # 1. Download
    print_progress(5)
    task = progress.add_task("[cyan]Downloading video...", total=None)
    downloader = VideoDownloader(config)
    video_info = downloader.download(url, file_manager)
    progress.update(task, description=f"[green]DONE: Downloaded: {video_info['title'][:50]}")

    # 2. Transcribe
    print_progress(15)
    task = progress.add_task("[cyan]Transcribing with Whisper...", total=None)
    transcriber = WhisperTranscriber(config)
    transcription = transcriber.transcribe(video_info["audio_path"])
    progress.update(task,
                    description=f"[green]DONE: Transcribed: {len(transcription['segments'])} segments")

    # 3. Detect viral clips
    print_progress(40)
    task = progress.add_task("[cyan]Detecting viral moments...", total=None)
    detector = ClipDetector(config)
    clips = detector.detect_clips(transcription, video_info)
    progress.update(task, description=f"[green]DONE: Found {len(clips)} viral clips")

    # 4. Generate clips + subtitles (Parallel)
    print_progress(50)
    task = progress.add_task("[cyan]Cutting & subtitling clips...", total=len(clips))
    clipper = VideoClipper(config)
    subtitle_gen = SubtitleGenerator(config)

    def process_single_clip(i, clip_info):
        try:
            clip_path = clipper.cut_clip(
                video_info["video_path"],
                clip_info["start"],
                clip_info["end"],
                file_manager.get_clip_path(i),
            )

            if not config.skip_subtitles:
                clip_transcription = transcriber.extract_segment(
                    transcription, clip_info["start"], clip_info["end"]
                )
                srt_path = subtitle_gen.generate_srt(
                    clip_transcription, str(file_manager.get_srt_path(i))
                )
                final_path = subtitle_gen.burn_subtitles(
                    clip_path, srt_path, file_manager.get_final_clip_path(i)
                )
            else:
                clip_transcription = transcriber.extract_segment(
                    transcription, clip_info["start"], clip_info["end"]
                )
                final_path = clip_path

            title, caption, hashtags = subtitle_gen.generate_metadata(
                clip_transcription, video_info
            )

            clip_dict = {
                "path": final_path,
                "duration": clip_info["end"] - clip_info["start"],
                "score": clip_info["score"],
                "start": clip_info["start"],
                "end": clip_info["end"],
                "title": title,
                "caption": caption,
                "hashtags": hashtags,
            }
            
            # Save metadata next to the output file
            meta_path = Path(final_path).with_suffix('.json')
            with open(meta_path, 'w', encoding='utf-8') as f:
                json.dump(clip_dict, f, indent=2)
                
            clip_dict["transcription"] = clip_transcription
            return clip_dict
        except Exception as e:
            logger.error(f"Error processing clip {i}: {e}")
            return None

    # Use ThreadPoolExecutor for parallel processing (faster!)
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(len(clips), 4)) as executor:
        futures = [executor.submit(process_single_clip, i, c) for i, c in enumerate(clips)]
        for f in concurrent.futures.as_completed(futures):
            res = f.result()
            if res:
                clips_out.append(res)
            progress.update(task, advance=1)
            # Increment progress from 50% to 90%
            current_pct = 50 + int((len(clips_out) / len(clips)) * 40)
            print_progress(current_pct)

    print_progress(95)
    progress.update(task, description=f"[green]DONE: Generated {len(clips_out)} clips")
    return clips_out


# ==============================================================================
# PIPELINE -- 3D AD GENERATION
# ==============================================================================

def run_ad_pipeline(image_path: str, config: Config, file_manager: FileManager,
                    progress: Progress, output_path: Optional[Path] = None) -> Dict:
    """Full 3D ad generation pipeline. Returns result dict."""

    if output_path is None:
        output_path = file_manager.get_ad_output_path()

    output_path.parent.mkdir(parents=True, exist_ok=True)

    # 1. Remove background
    print_progress(10)
    task = progress.add_task("[cyan]Removing background...", total=None)
    print("INFO: Starting background removal (may download AI model on first run ~170MB)...", flush=True)
    bg_remover = BackgroundRemover(config)
    transparent_path = file_manager.get_transparent_path()
    bg_remover.remove_background(image_path, transparent_path)
    print("INFO: Background removal complete.", flush=True)
    progress.update(task, description="[green]DONE: Background removed")

    if not config.no_3d:
        # 2. Estimate depth
        print_progress(30)
        task = progress.add_task("[cyan]Estimating depth...", total=None)
        depth_estimator = DepthEstimator(config)
        depth_path = file_manager.get_depth_path()
        depth_estimator.estimate_depth(str(transparent_path), depth_path)
        progress.update(task, description="[green]DONE: Depth map generated")

        # 3. Build 3D mesh
        print_progress(50)
        task = progress.add_task("[cyan]Building 3D mesh...", total=None)
        mesh_builder = MeshBuilder(config)
        mesh_path = file_manager.get_mesh_path()
        mesh_builder.build_mesh(str(transparent_path), str(depth_path), mesh_path)
        progress.update(task, description="[green]DONE: 3D mesh created")

        # 4. Animate 3D
        print_progress(70)
        task = progress.add_task("[cyan]Animating 3D scene...", total=None)
        animator = Animator(config)
        frames_dir = file_manager.get_frames_dir()
        animator.animate(str(mesh_path), str(transparent_path), frames_dir)
        progress.update(task, description="[green]DONE: Animation frames rendered")
    else:
        # 2D fallback
        task = progress.add_task("[cyan]Creating 2D animation...", total=None)
        animator = Animator(config)
        frames_dir = file_manager.get_frames_dir()
        animator.animate_2d(str(transparent_path), frames_dir)
        progress.update(task, description="[green]DONE: 2D animation created")

    # 5. Render frames -> video
    print_progress(85)
    task = progress.add_task("[cyan]Rendering video...", total=None)
    video_renderer = VideoRenderer(config)
    raw_video_path = file_manager.get_raw_video_path()
    video_renderer.render(frames_dir, raw_video_path)
    progress.update(task, description="[green]DONE: Video rendered")

    # 6. Generate audio
    audio_path = None
    if config.music and config.music != "none":
        task = progress.add_task("[cyan]Generating audio...", total=None)
        audio_gen = AudioGenerator(config)
        audio_path = file_manager.get_ad_audio_path()
        audio_gen.generate(audio_path)
        progress.update(task, description="[green]DONE: Audio generated")

    # 7. Composite final video
    print_progress(95)
    task = progress.add_task("[cyan]Compositing final ad...", total=None)
    compositor = VideoCompositor(config)
    compositor.compose(
        video_path=str(raw_video_path),
        audio_path=str(audio_path) if audio_path else None,
        output_path=output_path,
        text=config.add_text,
        logo=config.logo,
        watermark=config.watermark,
    )
    progress.update(task, description="[green]DONE: Final ad created")

    # Probe metadata
    result = {"input_image": image_path, "output_video": str(output_path), "status": "success"}
    try:
        import subprocess
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration,size",
             "-of", "json", str(output_path)],
            capture_output=True, text=True, check=True,
        )
        info = json.loads(probe.stdout)
        result["duration"] = f"{float(info['format']['duration']):.1f}s"
        result["file_size"] = f"{int(info['format']['size']) / 1024 / 1024:.1f} MB"
    except Exception:
        pass

    return result


# ==============================================================================
# UPLOAD PIPELINE (shared)
# ==============================================================================

def run_upload_pipeline(videos: List[Dict], config: Config,
                        progress: Progress) -> List[Dict]:
    """Upload a list of {path, title, caption, hashtags} dicts to social platforms."""

    if config.skip_upload or config.dry_run:
        console.print("[dim]WARNING: Upload skipped (--skip-upload / --dry-run)[/dim]")
        return []

    uploads = []
    task = progress.add_task(
        "[cyan]Uploading to social media...", total=len(config.platforms) * len(videos)
    )
    uploader = SocialMediaUploader(config)

    for platform in config.platforms:
        for video in videos:
            try:
                result = uploader.upload(
                    platform=platform,
                    video_path=video["path"],
                    title=video.get("title", "Viral Content"),
                    caption=video.get("caption", ""),
                    hashtags=video.get("hashtags", []),
                )
                uploads.append(result)
            except Exception as e:
                logger.error(f"Upload to {platform} failed: {e}")
                uploads.append({"platform": platform, "success": False, "error": str(e)})
            progress.update(task, advance=1)

    progress.update(task, description="[green]DONE: Upload complete")
    return uploads


# ==============================================================
# MAIN
# ==============================================================

def main():
    setup_logging()
    args = parse_args()

    console.print(Panel(
        "Viral Content Studio\n"
        "Viral Clip Generator - 3D Product Ad Generator",
        expand=False,
    ))

    config = build_config(args)
    file_manager = FileManager(config.temp_dir, config.output_dir)

    all_results = {"mode": args.mode, "clips": [], "ad": {}, "uploads": []}

    try:
        # Use simple Progress without complex spinners to avoid Windows encoding issues
        with Progress(TextColumn("[progress.description]{task.description}"),
                      console=console) as progress:

            # -- CLIP mode --------------------------------------------------
            if args.mode in ("clip", "both"):
                url = args.url
                console.print(f"\n[bold]START: Clip Pipeline[/bold] - [dim]{url}[/dim]")
                clips = run_clip_pipeline(url, config, file_manager, progress)
                all_results["clips"] = clips

            # -- AD mode ----------------------------------------------------
            if args.mode in ("ad", "both"):
                image_path = args.image if args.mode == "ad" else args.product
                console.print(f"\n[bold]START: 3D Ad Pipeline[/bold] - [dim]{image_path}[/dim]")

                out = Path(args.output) if (args.mode == "ad" and getattr(args, "output", None)) \
                      else file_manager.get_ad_output_path()

                ad_result = run_ad_pipeline(image_path, config, file_manager, progress, out)
                all_results["ad"] = ad_result

            # -- UPLOAD -----------------------------------------------------
            # Gather everything to upload
            to_upload: List[Dict] = []

            for clip in all_results["clips"]:
                to_upload.append({
                    "path":     clip["path"],
                    "title":    clip.get("title", "Viral Clip"),
                    "caption":  clip.get("caption", ""),
                    "hashtags": clip.get("hashtags", []),
                })

            if all_results["ad"].get("output_video"):
                to_upload.append({
                    "path":     all_results["ad"]["output_video"],
                    "title":    config.add_text or "Product Ad",
                    "caption":  "Check out this product! #ad #product #viral",
                    "hashtags": ["#ad", "#product", "#viral", "#fyp", "#trending"],
                })

            if to_upload:
                uploads = run_upload_pipeline(to_upload, config, progress)
                all_results["uploads"] = uploads

            # -- CLEANUP ----------------------------------------------------
            if not config.keep_temp:
                t = progress.add_task("[cyan]Cleaning up...", total=None)
                file_manager.cleanup()
                progress.update(t, description="[green]DONE: Cleanup complete")

        # -- Display results ------------------------------------------------
        console.print("\n")
        console.print(Panel("[bold green]DONE: All pipelines complete![/bold green]", expand=False))

        display_clips(all_results["clips"])
        if all_results["ad"]:
            display_ad(all_results["ad"])
        display_uploads(all_results["uploads"])

        # Save JSON report
        report_path = Path(config.output_dir) / \
                      f"report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        with open(report_path, "w") as f:
            json.dump(all_results, f, indent=2, default=str)
        console.print(f"\n[dim]Report saved -> {report_path}[/dim]")

        return 0

    except Exception as e:
        logger.exception("Fatal error")
        console.print(f"\n[bold red]Error: {e}[/bold red]")
        return 1


if __name__ == "__main__":
    sys.exit(main())
