import os
import json
import time
import threading
import re
from config import (
    CHRISTIAN_PAGE_NAME,
    CHRISTIAN_HISTORY_FILE,
    ENABLE_YOUTUBE_CHRISTIAN_PUBLISH
)
from christian_content_engine import (
    CHRISTIAN_CATEGORIES,
    get_scheduled_christian_category,
    generate_christian_story,
    fetch_christian_visuals,
    format_christian_caption,
    record_used_christian_content
)
from christian_composer import compose_christian_reel
from voice_generator import generate_english_voiceover
from fb_publisher import publish_christian_reel_to_facebook
from youtube_publisher import publish_to_youtube_shorts, is_youtube_configured
from pipeline import prune_stale_media

_CHRISTIAN_REEL_LOCK = threading.Lock()

def load_christian_history():
    """
    Loads recent posted/generated 'Jesus Hears You' devotional reels from disk (up to 150).
    """
    if os.path.exists(CHRISTIAN_HISTORY_FILE):
        try:
            with open(CHRISTIAN_HISTORY_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data[:150] if isinstance(data, list) else []
        except Exception as e:
            print(f"Notice: Failed to load christian history: {e}")
            return []
    return []

def get_today_christian_post_count():
    """
    Returns the number of devotional reels successfully published today.
    Combines persistent daily counter in christian_state.json (survives the 10-item history trim)
    with christian_history.json so CHRISTIAN_DAILY_TARGET is enforced accurately.
    """
    import datetime
    today_str = datetime.date.today().strftime("%Y-%m-%d")
    hist = load_christian_history()
    hist_count = sum(
        1 for h in hist
        if str(h.get("timestamp", "")).startswith(today_str)
        and (h.get("status") == "Published to Facebook" or h.get("fb_video_id") or h.get("youtube_video_id"))
    )
    state_count = 0
    try:
        from christian_content_engine import load_christian_state
        state = load_christian_state()
        state_count = int((state.get("daily_counts") or {}).get(today_str, 0))
    except Exception:
        pass
    return max(hist_count, state_count)


def _increment_today_christian_post_count():
    """Increments today's devotional post count in christian_state.json and prunes old days."""
    import datetime
    today_str = datetime.date.today().strftime("%Y-%m-%d")
    try:
        from christian_content_engine import load_christian_state, save_christian_state
        state = load_christian_state()
        counts = state.get("daily_counts")
        if not isinstance(counts, dict):
            counts = {}
        counts[today_str] = max(int(counts.get(today_str, 0)), get_today_christian_post_count()) + 1
        # Keep only the last 7 days so christian_state.json stays compact
        recent_keys = sorted(counts.keys())[-7:]
        state["daily_counts"] = {k: counts[k] for k in recent_keys}
        save_christian_state(state)
    except Exception as e:
        print(f"Notice: Failed to update daily devotional counter: {e}")

def save_christian_history(item):
    """
    Saves a reel to christian_history.json, keeping the last 10 entries.
    """
    history = load_christian_history()
    # Check if entry already exists (by ID) and update it
    for i, h in enumerate(history):
        if h.get("id") == item.get("id"):
            history[i] = item
            try:
                with open(CHRISTIAN_HISTORY_FILE, "w", encoding="utf-8") as f:
                    json.dump(history[:10], f, ensure_ascii=False, separators=(",", ":"))
            except Exception:
                pass
            return

    history.insert(0, item)
    history = history[:10]
    try:
        with open(CHRISTIAN_HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(history, f, ensure_ascii=False, separators=(",", ":"))
    except Exception as e:
        print(f"Notice: Failed to save christian history: {e}")

def create_christian_reel(category_id=None, auto_publish=False, custom_story=None, publish_to_youtube=None):
    """
    Executes the full devotional reel creation pipeline for 'Jesus Hears You':
    1. Selects category (by ID or current time slot).
    2. Generates devotional script, verse reference & headline (or accepts custom_story).
    3. Synthesizes gentle Edge-TTS voiceover with word timings.
    4. Downloads/renders 9:16 vertical divine imagery.
    5. Composes 9:16 vertical video with White & Gold UI, word-by-word subtitles & soft acoustic piano.
    6. Publishes directly to the 'Jesus Hears You' Facebook page and/or YouTube Shorts.
    7. Saves entry into christian_history.json.
    """
    if not _CHRISTIAN_REEL_LOCK.acquire(blocking=False):
        return {"success": False, "error": "A Jesus page reel is already being generated or published."}
    try:
        return _create_christian_reel_locked(category_id, auto_publish, custom_story, publish_to_youtube)
    finally:
        _CHRISTIAN_REEL_LOCK.release()


def _create_christian_reel_locked(category_id=None, auto_publish=False, custom_story=None, publish_to_youtube=None):
    prune_stale_media()
    if auto_publish:
        try:
            from upload_retry import process_pending_uploads
            process_pending_uploads("christian", max_retries=1)
        except Exception:
            pass
    should_yt = ENABLE_YOUTUBE_CHRISTIAN_PUBLISH if publish_to_youtube is None else bool(publish_to_youtube)
    # 1. Resolve Category
    cat = None
    if category_id and category_id != "auto":
        for c in CHRISTIAN_CATEGORIES:
            if c["id"].lower() == category_id.lower():
                cat = c
                break
    if not cat:
        cat = get_scheduled_christian_category()

    print("\n✝️ ========================================================")
    print(f"✝️ Jesus Hears You Devotional Pipeline: {cat['badge_tag']} ({cat['time_slot']})")
    print("✝️ ========================================================\n")

    # 2. Content Generation
    if custom_story and (custom_story.get("script") or custom_story.get("voiceover_script")):
        story = custom_story
        if not story.get("visual_prompts"):
            story["visual_prompts"] = [
                "Peaceful serene Christian morning light, cross on hill, warm sunrise, cinematic 9:16 vertical 8k",
                "Hands praying with open Holy Bible, soft golden candlelight, sacred hope, cinematic 9:16 vertical 8k"
            ]
    else:
        story = generate_christian_story(cat["id"])
    script_text = (story.get("voiceover_script") or story.get("english_script") or story.get("script") or "").strip() if story else ""
    if not story or not script_text:
        return {"success": False, "error": "Failed to generate devotional content."}

    headline = story.get("headline", "")
    verse_ref = story.get("verse_reference", "")
    # 7-Day Prayer Series numbering for prayer category (rotates Day 1..7 by day of year)
    if cat["id"].lower() == "prayer" and "day " not in headline.lower():
        import datetime as _dt
        series_day = (_dt.date.today().timetuple().tm_yday % 7) + 1
        headline = f"Day {series_day} of 7: {headline}"
    caption = (story.get("caption") or format_christian_caption(story, cat)).strip()
    if cat["id"].lower() == "promise" and "pause" not in caption.lower():
        caption = f"✨ Pause & claim this promise today! Type AMEN below 🙏\n\n{caption}"
    visual_prompts = story.get("visual_prompts", [])

    print(f"📖 Verse: {verse_ref}")
    print(f"✨ Title: {headline}")
    print(f"📜 Script snippet: {script_text[:90]}...\n")
    print(f"📝 Facebook Reel Caption:\n{caption}\n")

    # 3. Voice Synthesis (Category-matched Neural English voice with precise word boundary timestamps)
    category_voices = {
        "prayer": "en-US-AriaNeural",
        "parable": "en-US-AriaNeural",
        "promise": "en-US-ChristopherNeural",
        "wisdom": "en-US-ChristopherNeural",
        "mystery": "en-US-ChristopherNeural",
    }
    selected_voice = category_voices.get(cat["id"].lower(), "en-US-ChristopherNeural")
    print(f"🎙️ Generating inspirational English voiceover ({selected_voice}) for: {cat['name']}...")
    voice_path, duration, word_timings = generate_english_voiceover(
        script_text, voice=selected_voice, return_timings=True
    )
    if not voice_path or duration <= 0:
        return {"success": False, "error": "Voice synthesis failed."}

    # 4. Visual Imagery (Thematic Jesus Christ Visual matching reel topic, no rapid transitions)
    print("🎨 Selecting Thematic Jesus Christ 9:16 visual...")
    if custom_story and custom_story.get("visual_paths"):
        visual_paths = custom_story["visual_paths"]
        if isinstance(visual_paths, str):
            visual_paths = [visual_paths]
    else:
        visual_paths = fetch_christian_visuals(
            visual_prompts=visual_prompts,
            category_id=cat["id"],
            headline=headline,
            verse_reference=verse_ref,
            script_text=script_text
        )
    if not visual_paths:
        return {"success": False, "error": "Failed to retrieve devotional visuals."}

    # 5. Video Composition (White & Gold UI, Word-by-Word Subtitles, Soft Piano Ducking)
    reel_video_path = compose_christian_reel(
        visual_path=visual_paths,
        voice_audio_path=voice_path,
        voice_duration=duration,
        headline=headline,
        verse_reference=verse_ref,
        category=cat["id"],
        subtitles=word_timings
    )

    if not reel_video_path or not os.path.exists(reel_video_path):
        return {"success": False, "error": "Video rendering failed."}

    item_id = f"christian_{cat['id']}_{int(time.time())}"
    item = {
        "id": item_id,
        "page_name": CHRISTIAN_PAGE_NAME,
        "category_id": cat["id"],
        "category_name": cat["name"],
        "badge_tag": cat["badge_tag"],
        "time_slot": cat["time_slot"],
        "headline": headline,
        "verse_reference": verse_ref,
        "script": script_text,
        "caption": caption,
        "video_file": os.path.basename(reel_video_path),
        "video_path": reel_video_path,
        "voice_file": os.path.basename(voice_path),
        "visual_files": [os.path.basename(p) for p in visual_paths],
        "visual_asset_ids": [
            int(match.group(1))
            for path in visual_paths
            if (match := re.search(r"pixabay_jesus_(?:video_)?(\d+)", os.path.basename(path)))
        ],
        "duration": duration,
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "status": "Generated"
    }

    # 6. Auto-Publish to Facebook Page & YouTube Shorts
    fb_res = None
    yt_res = None

    if auto_publish:
        print(f"🚀 Auto-publishing to '{CHRISTIAN_PAGE_NAME}' Facebook Page...")
        fb_res = publish_christian_reel_to_facebook(
            video_path=reel_video_path,
            headline=headline,
            caption=caption
        )
        if fb_res.get("success"):
            item["status"] = "Published to Facebook"
            item["fb_video_id"] = fb_res.get("video_id")
            item["fb_reel_url"] = f"https://www.facebook.com/reel/{fb_res.get('video_id')}/"
            print(f"🎉 Devotional Reel successfully published to Facebook! Video ID: {fb_res.get('video_id')}")

            # Post immediate viral seed prayer comment to trigger comment velocity & algorithmic distribution
            try:
                from fb_comment_bot import post_seed_prayer_comment
                post_seed_prayer_comment(
                    video_id=fb_res.get("video_id"),
                    category_id=cat["id"],
                    headline=headline,
                    verse_reference=verse_ref,
                    engagement_question=story.get("engagement_question"),
                )
            except Exception as s_err:
                print(f"Notice: Seed prayer comment notice: {s_err}")
        else:
            try:
                from upload_retry import enqueue_failed_upload
                enqueue_failed_upload("christian", "facebook", reel_video_path, {"headline": headline, "caption": caption})
            except Exception:
                pass
            if fb_res.get("error_code") == 368 or fb_res.get("blocked_temporarily"):
                item["status"] = "FB Error 368: Temporary Block (Uploads Paused)"
                print("🛑 'Jesus Hears You' Facebook Error 368 active. Pausing further attempts.")
            else:
                item["status"] = f"FB Error: {fb_res.get('error', 'Failed')}"

    # 6B. Auto-Publish to YouTube Shorts
    if should_yt:
        if is_youtube_configured():
            print("📺 Publishing devotional Reel to YouTube Shorts...")
            yt_res = publish_to_youtube_shorts(
                video_path=reel_video_path,
                headline=headline,
                script=script_text,
                verse_reference=verse_ref
            )
            if yt_res.get("success"):
                item["youtube_video_id"] = yt_res.get("video_id")
                item["youtube_url"] = yt_res.get("url")
                if item["status"] == "Published to Facebook":
                    item["status"] = "Published to Facebook & YouTube Shorts"
                else:
                    item["status"] = "Published to YouTube Shorts"
                print(f"🎉 Devotional Reel published to YouTube Shorts: {yt_res.get('url')}")

                # Post immediate viral seed prayer comment to boost YouTube Shorts engagement
                try:
                    from youtube_comment_bot import post_youtube_seed_comment
                    post_youtube_seed_comment(
                        video_id=yt_res.get("video_id"),
                        channel="christian",
                        category_id=cat["id"],
                        headline=headline,
                        verse_reference=verse_ref,
                        engagement_question=story.get("engagement_question"),
                    )
                except Exception as y_err:
                    print(f"Notice: YouTube seed prayer comment notice: {y_err}")
            else:
                item["youtube_error"] = yt_res.get("error")
                print(f"⚠️ YouTube Shorts upload notice: {yt_res.get('error')}")
                if not (yt_res.get("skipped_quota") or yt_res.get("quota_exceeded")):
                    try:
                        from upload_retry import enqueue_failed_upload
                        enqueue_failed_upload("christian", "youtube", reel_video_path, {
                            "headline": headline, "script": script_text, "verse_reference": verse_ref, "is_short": True
                        })
                    except Exception:
                        pass
        else:
            print("Notice: YouTube publishing requested, but YouTube credentials not yet configured in .env")

    # 7. Deduplication & Cleanup
    if (fb_res and fb_res.get("success")) or (yt_res and yt_res.get("success")):
        _increment_today_christian_post_count()
        try:
            record_used_christian_content(
                verse_ref=verse_ref,
                headline=headline,
                topic_id=story.get("topic_id"),
                category=cat["id"],
                fb_video_id=fb_res.get("video_id") if fb_res else None
            )
        except Exception as d_err:
            print(f"Notice: Failed to record deduplication video ID: {d_err}")

        # Clean up temporary media files to preserve disk space (preserve any queued retry video)
        protected_files = set()
        try:
            from upload_retry import get_protected_video_files
            protected_files = get_protected_video_files()
        except Exception:
            pass
        cleanup_files = [reel_video_path, voice_path] + visual_paths
        for p in cleanup_files:
            if p and os.path.exists(p) and os.path.basename(p) not in protected_files:
                try:
                    os.remove(p)
                    print(f"🗑️ Cleaned temporary file: {os.path.basename(p)}")
                except Exception:
                    pass

    # 8. Save to History
    save_christian_history(item)

    # 9. Trigger Automated AI Comment Bot (reply to all new comments to boost engagement)
    if auto_publish:
        try:
            import threading
            from fb_comment_bot import run_christian_comment_reply_cycle
            threading.Thread(target=run_christian_comment_reply_cycle, kwargs={"send_private_dms": False}, daemon=True).start()
            print("💬 Facebook AI Comment Bot scan triggered in background.")
        except Exception as c_err:
            print(f"Notice: Comment reply sync notice: {c_err}")

        if should_yt:
            try:
                import threading
                from youtube_comment_bot import run_youtube_comment_reply_cycle
                threading.Thread(target=run_youtube_comment_reply_cycle, kwargs={"channel": "christian"}, daemon=True).start()
                print("💬 YouTube AI Comment Bot scan triggered in background.")
            except Exception as yc_err:
                print(f"Notice: YouTube comment reply sync notice: {yc_err}")

    if auto_publish and fb_res and not fb_res.get("success") and not (yt_res and yt_res.get("success")):
        return {"success": False, "error": item["status"], "reel": item}
    return {"success": True, "reel": item}

def run_automated_christian_cycle(category_id=None, auto_publish=True, publish_to_youtube=None):
    """
    Triggered by GitHub Actions or local scheduler to execute one scheduled posting cycle.
    """
    return create_christian_reel(category_id=category_id, auto_publish=auto_publish, publish_to_youtube=publish_to_youtube)
