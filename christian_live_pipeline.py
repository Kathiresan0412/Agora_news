"""
Automated 10+ Minute Vertical (9:16) Dual-Host Live Stream Pipeline for 'Jesus Hears You'.

Generates a copyright-free 9:16 mobile vertical video featuring:
- A warm, uplifting Man & Woman conversation (en-US-ChristopherNeural + en-US-AriaNeural)
  discussing Jesus Christ, scripture promises, real-life encouragement, and prayer.
- Multiple unique copyright-free Pixabay/Wikimedia Jesus background videos cycling smoothly.
- Soft looping devotional piano music with sidechain ducking.
- Simultaneous RTMP live streaming to Facebook Page Live & YouTube Live.
"""

import argparse
import asyncio
import glob
import json
import os
import random
import shutil
import subprocess
import tempfile
import time
import requests

from config import (
    BASE_DIR,
    OUTPUT_DIR,
    GEMINI_API_KEY,
    CHRISTIAN_FB_PAGE_ID,
    CHRISTIAN_FB_ACCESS_TOKEN,
    CHRISTIAN_BG_AUDIO_PATH,
    YOUTUBE_LIVE_STREAM_KEY,
    FB_GRAPH_API_VERSION,
    redact_url_secrets,
)
from pixabay_fetcher import fetch_pixabay_jesus_video

MALE_VOICE = "en-US-ChristopherNeural"
FEMALE_VOICE = "en-US-AriaNeural"
FB_GRAPH_VERSION = FB_GRAPH_API_VERSION

LIVE_THEMES = [
    ("Finding Peace in Jesus During Heavy Seasons", "Matthew 11:28-30"),
    ("How Jesus Turns Waiting Seasons Into Strength", "Isaiah 40:31"),
    ("Walking Without Fear: Jesus Is Always Beside You", "Psalm 23:1-4"),
    ("God's Unfailing Promises When You Feel Alone", "Joshua 1:9"),
    ("Healing, Forgiveness, and New Beginnings in Christ", "2 Corinthians 5:17"),
    ("Trusting Jesus When You Cannot See the Next Step", "Proverbs 3:5-6"),
    ("Evening Prayer & Encouragement: Jesus Hears Every Whisper", "Philippians 4:6-7"),
]

# Rich fallback conversation blocks (each ~1.5-2 mins spoken) so the live stream
# ALWAYS reaches 10+ minutes even if Gemini API is unavailable or rate-limited.
FALLBACK_DIALOGUE_BLOCKS = [
    [
        ("male", "Welcome everyone to Jesus Hears You Live. Wherever you are watching from today, take a deep breath and know that you are not here by accident."),
        ("female", "So true. Whether you are at home, commuting, or quietly winding down your day, we are so glad you joined us. Type Amen in the comments if you are ready to receive peace today."),
        ("male", "You know, life moves so fast that we often carry quiet worries in our hearts without telling anyone. Yet scripture reminds us that Jesus sees every single tear and hears every unspoken prayer."),
        ("female", "That brings me so much comfort. In Matthew chapter eleven, verse twenty-eight, Jesus says, Come to me, all you who are weary and burdened, and I will give you rest."),
        ("male", "Notice he does not say fix yourself first, or wait until you have all the answers. He simply says come to me. His arms are open right in the middle of our exhaustion."),
        ("female", "And that is what makes the love of Jesus so different from everything else in this world. People often love us when we are strong, but Jesus draws closest when we feel weak."),
    ],
    [
        ("female", "Let us talk about something so many believers quietly struggle with: waiting on God when prayers seem delayed."),
        ("male", "Waiting is honestly one of the hardest parts of faith. When you have been praying for healing, for a family breakthrough, or for direction, silence can feel heavy."),
        ("female", "Yet when we look through the Bible, God never wasted a single waiting season. Think about Joseph, think about David, and think about the disciples waiting in the upper room."),
        ("male", "In every one of those stories, God was working behind the scenes long before they could see the result. Delay in God's hands is never denial; it is often protection and preparation."),
        ("female", "Isaiah forty, verse thirty-one promises that those who hope in the Lord will renew their strength. They will soar on wings like eagles; they will run and not grow weary."),
        ("male", "If you are in a waiting season right now, let this be your reminder: Jesus has not forgotten your name. Go ahead and drop a comment in the live chat right now — type Jesus I trust you, or tell us what you are praying for today so we can agree with you in prayer."),
    ],
    [
        ("male", "I love how Jesus met ordinary people right in their everyday storms. Remember when the disciples were out on the Sea of Galilee and the wind started raging against their boat?"),
        ("female", "Yes! They were terrified, even though several of them were experienced fishermen. And then, in the darkest watch of the night, Jesus came walking toward them on the very water they feared."),
        ("male", "What a powerful picture. The very thing that was threatening to sink them was under the feet of Jesus. And the first words he spoke were, Take courage, it is I, do not be afraid."),
        ("female", "Sometimes we pray for God to remove the storm immediately, and he can do that with a single word. Other times, he steps into the boat with us so we learn that his presence is stronger than any wave."),
        ("male", "When Peter stepped out onto the water and started to sink because he looked at the wind, Jesus did not lecture him first. He immediately reached out his hand and caught him."),
        ("female", "That is the heart of our Savior. Even when our faith feels small or shaky, his grip on us is steady and unbreakable. If you are watching live right now, message us in the live chat and tell us where you are watching from — we love seeing believers from all around the world gathered together."),
    ],
    [
        ("female", "Let us pause for a moment and speak directly to anyone carrying anxiety or heavy thoughts tonight."),
        ("male", "Philippians chapter four, verses six and seven say, Do not be anxious about anything, but in every situation, by prayer and petition, with thanksgiving, present your requests to God."),
        ("female", "And the promise that follows is so beautiful: And the peace of God, which transcends all understanding, will guard your hearts and your minds in Christ Jesus."),
        ("male", "Notice the word guard. It is like a faithful watchman standing at the door of your mind, refusing to let fear and hopelessness take over your thoughts."),
        ("female", "Whenever worry tries to replay the worst-case scenario in your head, you can answer it with the word of God. You can say, Lord, I place this in your hands, and I choose to trust you."),
        ("male", "And you do not need fancy words to pray. A simple whispered Jesus, help me, reaches the throne of heaven instantly. Right now, if you need peace in your mind or your home, type Peace in Jesus in the live comments — let us fill this live chat with faith together."),
    ],
    [
        ("male", "Another beautiful truth about Jesus is the power of his forgiveness and grace. So many people feel disqualified because of past mistakes."),
        ("female", "Oh, I hear that so often. People think, If only I had made better choices, maybe God would bless me. But the gospel is not about our perfection; it is about his mercy."),
        ("male", "Second Corinthians five, verse seventeen declares that if anyone is in Christ, the new creation has come. The old has gone, the new is here."),
        ("female", "On the cross, Jesus paid the full price for every regret, every failure, and every hidden shame. When he said It is finished, he meant you no longer have to carry that guilt."),
        ("male", "Lamentations reminds us that his mercies are new every single morning. Today is a fresh page written by the grace of God."),
        ("female", "So if you have been hard on yourself lately, receive his forgiveness right now. Let us know in the live chat — type Thank you Jesus, or send your prayer request in the live messages so our whole community can lift you up today."),
    ],
    [
        ("female", "Before we close our time together, let us lift up everyone watching this live stream in prayer."),
        ("male", "Yes, let us pray together. Heavenly Father, we thank you for every single person listening right now. You know every heart, every home, and every unspoken need."),
        ("female", "Lord Jesus, we ask you to pour out your supernatural peace over anyone feeling overwhelmed, lonely, or afraid today. Let them feel your gentle presence right where they are."),
        ("male", "We pray for healing in bodies, restoration in families, wisdom for difficult decisions, and provision for every financial or practical need."),
        ("female", "Thank you, Jesus, that you are the Good Shepherd who leads us beside still waters and restores our souls. We trust you with our tomorrow."),
        ("male", "May the Lord bless you and keep you, make his face shine upon you, and give you peace. In the mighty name of Jesus we pray, Amen."),
        ("female", "Amen. Leave a big Amen in the live chat before you go, and drop any prayer request in the comments so we can keep praying for you. Share this live with someone who needs encouragement today, and God bless you."),
    ],
]


def generate_live_dialogue(topic: str, verse_ref: str, target_minutes: int = 10) -> list[tuple[str, str]]:
    """
    Generates a natural Male & Female uplifting conversation about Jesus.
    Uses Gemini if configured, and pads/falls back with curated blocks to guarantee >= target_minutes.
    """
    target_words = max(145, int(target_minutes * 145))  # ~145 spoken words/min
    dialogue: list[tuple[str, str]] = []

    if GEMINI_API_KEY:
        try:
            import google.genai as genai
            client = genai.Client(api_key=GEMINI_API_KEY)
            prompt = (
                f"Write a warm, deeply encouraging, natural podcast-style Christian conversation between two hosts "
                f"(male and female) for a live stream titled '{topic}' centered on {verse_ref}.\n"
                f"Requirements:\n"
                f"- Target length: ~{target_words} words (around {target_minutes} minutes spoken).\n"
                f"- Alternate naturally between 'male' and 'female' speakers (35 to 55 turns total).\n"
                f"- Structure: warm welcome, scripture reflection, real-life encouragement, hope in hard times, "
                f"a brief Bible story illustration, and a heartfelt closing prayer for viewers.\n"
                f"- Live chat engagement: Every 6 to 8 turns, naturally motivate viewers to comment or message in the live chat "
                f"(e.g., typing 'Amen', sharing where they are watching from, dropping their prayer requests in the live comments, "
                f"or typing 'Jesus I trust you').\n"
                f"- Plain spoken English only (no stage directions, no markdown, no emojis).\n"
                f"- Return ONLY a valid JSON array of objects: "
                f'[{{"speaker": "male", "text": "..."}}, {{"speaker": "female", "text": "..."}}]'
            )
            resp = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=prompt,
            )
            raw = (resp.text or "").strip()
            if "```" in raw:
                raw = raw.split("```")[1]
                if raw.startswith("json"):
                    raw = raw[4:]
            parsed = json.loads(raw.strip())
            if isinstance(parsed, list):
                for item in parsed:
                    sp = str(item.get("speaker", "")).lower().strip()
                    txt = str(item.get("text", "")).strip()
                    if sp in ("male", "female") and txt:
                        dialogue.append((sp, txt))
        except Exception as e:
            print(f"Notice: Gemini live script fallback triggered: {e}")

    # Guarantee sufficient length for >= target_minutes by appending curated blocks if needed
    def _word_count(turns):
        return sum(len(t.split()) for _, t in turns)

    block_idx = 0
    while _word_count(dialogue) < target_words:
        dialogue.extend(FALLBACK_DIALOGUE_BLOCKS[block_idx % len(FALLBACK_DIALOGUE_BLOCKS)])
        block_idx += 1

    print(f"📝 Live Dialogue Ready: {len(dialogue)} turns, ~{_word_count(dialogue)} words (target {target_minutes}m)")
    return dialogue


async def _synthesize_turn(text: str, voice: str, out_path: str):
    import edge_tts
    communicate = edge_tts.Communicate(text=text, voice=voice, rate="-4%")
    await communicate.save(out_path)


def _ffprobe_duration(path: str) -> float:
    ffprobe = shutil.which("ffprobe") or "ffprobe"
    try:
        res = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", path],
            capture_output=True, text=True, timeout=15
        )
        return float(res.stdout.strip())
    except Exception:
        return 0.0


def build_dual_voice_audio(dialogue: list[tuple[str, str]], work_dir: str, min_seconds: float = 600.0) -> tuple[str, float]:
    """
    Synthesizes alternating Male/Female turns via Edge-TTS, inserts natural 0.45s pauses,
    concatenates into a single track, and mixes with looping devotional piano music.
    """
    ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
    silence_mp3 = os.path.join(work_dir, "pause.mp3")
    subprocess.run(
        [ffmpeg, "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
         "-t", "0.45", "-c:a", "libmp3lame", "-b:a", "128k", silence_mp3],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )

    concat_list = os.path.join(work_dir, "audio_concat.txt")
    turn_files = []
    total_dur = 0.0

    for idx, (speaker, text) in enumerate(dialogue):
        voice = MALE_VOICE if speaker == "male" else FEMALE_VOICE
        turn_path = os.path.join(work_dir, f"turn_{idx:03d}_{speaker}.mp3")
        try:
            asyncio.run(_synthesize_turn(text, voice, turn_path))
            if os.path.exists(turn_path) and os.path.getsize(turn_path) > 1000:
                dur = _ffprobe_duration(turn_path)
                total_dur += dur + 0.45
                turn_files.append(turn_path)
        except Exception as e:
            print(f"Notice: TTS turn {idx} skipped: {e}")

    if not turn_files:
        raise RuntimeError("Failed to synthesize any voiceover turns for live stream.")

    # If still slightly under min_seconds, loop from the beginning to guarantee >= 10 mins
    with open(concat_list, "w", encoding="utf-8") as f:
        cur_dur = 0.0
        pass_num = 0
        while cur_dur < min_seconds and pass_num < 3:
            for tp in turn_files:
                f.write(f"file '{tp}'\n")
                f.write(f"file '{silence_mp3}'\n")
                cur_dur += _ffprobe_duration(tp) + 0.45
            pass_num += 1

    voice_merged = os.path.join(work_dir, "voice_merged.mp3")
    subprocess.run(
        [ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", concat_list,
         "-c:a", "libmp3lame", "-b:a", "128k", "-ar", "44100", "-ac", "2", voice_merged],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )

    final_dur = _ffprobe_duration(voice_merged)

    # Mix with soft looping devotional piano track (skip Git LFS pointer stubs < 50KB)
    audio_dir = os.path.join(BASE_DIR, "assets", "audio")
    bg_tracks = [p for p in sorted(glob.glob(os.path.join(audio_dir, "christian_bg*.mp3"))) if os.path.getsize(p) > 50000]
    bg_music = random.choice(bg_tracks) if bg_tracks else (
        CHRISTIAN_BG_AUDIO_PATH if (os.path.exists(CHRISTIAN_BG_AUDIO_PATH) and os.path.getsize(CHRISTIAN_BG_AUDIO_PATH) > 50000) else None
    )

    if bg_music and os.path.exists(bg_music):
        mixed_audio = os.path.join(work_dir, "live_audio_mixed.m4a")
        audio_filter = (
            "[0:a]volume=1.0,asplit=2[av1][av2];"
            "[1:a]volume=0.09[abg];"
            "[abg][av1]sidechaincompress=threshold=0.035:ratio=4.0:attack=80:release=400[ducked];"
            "[av2][ducked]amix=inputs=2:duration=first:dropout_transition=2:normalize=0[aout]"
        )
        try:
            subprocess.run(
                [ffmpeg, "-y", "-i", voice_merged, "-stream_loop", "-1", "-i", bg_music,
                 "-filter_complex", audio_filter, "-map", "[aout]",
                 "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
                 "-t", f"{final_dur:.2f}", mixed_audio],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
            return mixed_audio, final_dur
        except Exception as e:
            print(f"Notice: Background piano mix skipped ({e}); continuing with voice audio.")

    return voice_merged, final_dur


def fetch_live_background_videos(count: int = 6, topic: str = "jesus christ") -> list[str]:
    """Fetches multiple unique copyright-free Jesus videos for the 9:16 live stream."""
    clips = []
    seen_names = set()
    queries = [topic, "jesus christ", "holy cross", "jesus prayer", "resurrection jesus", "christ savior"]
    for i in range(count):
        q = queries[i % len(queries)]
        clip = fetch_pixabay_jesus_video(query=q, headline=topic)
        if clip and os.path.exists(clip) and os.path.basename(clip) not in seen_names:
            clips.append(clip)
            seen_names.add(os.path.basename(clip))
    return clips


def _create_live_overlay_png(topic: str, verse_ref: str, out_png: str) -> str | None:
    """Renders a clean 1080x1920 transparent PNG with a top LIVE badge & bottom chat CTA."""
    try:
        from PIL import Image, ImageDraw, ImageFont
        w, h = 1080, 1920
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)

        def _font(size):
            for fp in (
                "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
                "/System/Library/Fonts/Helvetica.ttc",
            ):
                if os.path.exists(fp):
                    try:
                        return ImageFont.truetype(fp, size)
                    except Exception:
                        pass
            return ImageFont.load_default()

        f_badge = _font(34)
        f_topic = _font(40)
        f_cta = _font(36)

        # Top translucent header bar
        draw.rounded_rectangle([(48, 70), (w - 48, 255)], radius=24, fill=(10, 14, 28, 175), outline=(235, 195, 95, 220), width=3)
        draw.text((84, 92), "LIVE  •  JESUS HEARS YOU", font=f_badge, fill=(255, 215, 110, 255))
        short_topic = (topic[:42] + "...") if len(topic) > 45 else topic
        draw.text((84, 145), short_topic, font=f_topic, fill=(255, 255, 255, 255))
        draw.text((84, 200), f"Scripture: {verse_ref}", font=f_badge, fill=(220, 230, 255, 235))

        # Bottom translucent live-chat CTA bar (positioned safely above mobile chat/controls)
        draw.rounded_rectangle([(48, h - 360), (w - 48, h - 245)], radius=24, fill=(10, 14, 28, 185), outline=(235, 195, 95, 220), width=3)
        draw.text((84, h - 325), "Type AMEN or your Prayer Request in Live Chat!", font=f_cta, fill=(255, 225, 130, 255))

        img.save(out_png, "PNG")
        return out_png
    except Exception as e:
        print(f"Notice: Live overlay PNG skipped: {e}")
        return None


def render_vertical_live_video(clips: list[str], audio_path: str, duration: float, out_video: str,
                               topic: str = "Jesus Hears You Live", verse_ref: str = "Psalm 23") -> str:
    """
    Renders a 9:16 mobile vertical (1080x1920, 30fps, 2s keyframe interval) H.264/AAC MP4
    with an on-screen LIVE header & chat CTA banner, ready for Facebook Live & YouTube Live.
    """
    ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
    if not clips:
        raise RuntimeError("No copyright-free background clips available for live video.")

    # Cycle clips every ~30 seconds across the full 10+ min duration
    clip_seg_dur = 30.0
    n_clips = len(clips)
    work_dir = os.path.dirname(out_video)
    overlay_png = _create_live_overlay_png(topic, verse_ref, os.path.join(work_dir, "live_overlay.png"))
    norm_clips = []

    # Pre-normalize each unique clip once (fast!) to 1080x1920 30fps, 30s each + overlay
    for i, c in enumerate(clips):
        norm_p = os.path.join(work_dir, f"norm_clip_{i}.mp4")
        if overlay_png and os.path.exists(overlay_png):
            cmd = [
                ffmpeg, "-y", "-stream_loop", "-1", "-t", f"{clip_seg_dur:.2f}", "-i", c,
                "-i", overlay_png,
                "-filter_complex",
                "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,setsar=1,"
                "fade=t=in:st=0:d=0.5,fade=t=out:st=29.5:d=0.5[bg];[bg][1:v]overlay=0:0[vout]",
                "-map", "[vout]", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                "-g", "60", "-keyint_min", "60", "-pix_fmt", "yuv420p", norm_p
            ]
        else:
            cmd = [
                ffmpeg, "-y", "-stream_loop", "-1", "-t", f"{clip_seg_dur:.2f}", "-i", c,
                "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,setsar=1,fade=t=in:st=0:d=0.5,fade=t=out:st=29.5:d=0.5",
                "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                "-g", "60", "-keyint_min", "60", "-pix_fmt", "yuv420p", norm_p
            ]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        norm_clips.append(norm_p)

    # Concatenate normalized clips repeatedly to cover full audio duration (stream copy = instant!)
    v_concat = os.path.join(work_dir, "video_concat.txt")
    total_segs = int(duration // clip_seg_dur) + 2
    with open(v_concat, "w", encoding="utf-8") as f:
        for s in range(total_segs):
            f.write(f"file '{norm_clips[s % n_clips]}'\n")

    subprocess.run(
        [ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", v_concat, "-i", audio_path,
         "-map", "0:v:0", "-map", "1:a:0",
         "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
         "-t", f"{duration:.2f}", "-movflags", "+faststart", out_video],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    print(f"🎬 Rendered 9:16 Live Video ({duration/60:.1f} min): {out_video}")
    return out_video


def create_facebook_live_stream(title: str, description: str) -> tuple[str | None, str | None]:
    """Creates a LIVE_NOW broadcast on the Jesus Hears You Facebook Page and returns (rtmps_url, live_video_id)."""
    if not CHRISTIAN_FB_PAGE_ID or not CHRISTIAN_FB_ACCESS_TOKEN:
        print("Notice: Facebook credentials not configured; skipping Facebook Live.")
        return None, None
    url = f"https://graph.facebook.com/{FB_GRAPH_VERSION}/{CHRISTIAN_FB_PAGE_ID}/live_videos"
    payload = {
        "status": "LIVE_NOW",
        "title": title[:255],
        "description": description[:5000],
        "access_token": CHRISTIAN_FB_ACCESS_TOKEN,
    }
    try:
        resp = requests.post(url, data=payload, timeout=20)
        data = resp.json()
        if resp.status_code == 200 and data.get("secure_stream_url"):
            print(f"🔴 Facebook Live Broadcast Created! ID: {data.get('id')}")
            return data["secure_stream_url"], data.get("id")
        print(f"⚠️ Facebook Live creation failed: {redact_url_secrets(str(data))}")
    except Exception as e:
        print(f"⚠️ Facebook Live API error: {redact_url_secrets(e)}")
    return None, None


def stream_video_live(video_path: str, fb_rtmps: str | None = None, yt_stream_key: str | None = None) -> bool:
    """
    Streams the pre-generated 9:16 MP4 live in real time (-re) to Facebook Live and/or YouTube Live
    simultaneously using FFmpeg's tee muxer.
    """
    ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
    targets = []
    if fb_rtmps:
        targets.append(f"[f=flv:onfail=ignore]{fb_rtmps}")
    if yt_stream_key:
        targets.append(f"[f=flv:onfail=ignore]rtmps://a.rtmps.youtube.com/live2/{yt_stream_key}")

    if not targets:
        print("⚠️ No live RTMP destinations configured (neither Facebook nor YouTube Live).")
        return False

    print(f"📡 Going LIVE to {len(targets)} platform(s) in real time...")
    if len(targets) == 1:
        dest = fb_rtmps if fb_rtmps else f"rtmps://a.rtmps.youtube.com/live2/{yt_stream_key}"
        cmd = [
            ffmpeg, "-re", "-i", video_path,
            "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-ar", "44100",
            "-f", "flv", dest
        ]
    else:
        cmd = [
            ffmpeg, "-re", "-i", video_path,
            "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-ar", "44100",
            "-f", "tee", "-map", "0:v", "-map", "0:a", "|".join(targets)
        ]

    res = subprocess.run(cmd)
    if res.returncode == 0:
        print("✅ Live stream completed cleanly!")
        return True
    print(f"⚠️ FFmpeg live stream exited with code {res.returncode}")
    return False


def run_christian_live_cycle(duration_minutes: int = 10, topic: str | None = None,
                             dry_run: bool = False, fb_only: bool = False, yt_only: bool = False) -> dict:
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    chosen_topic, verse_ref = (topic, "Psalm 23") if topic else random.choice(LIVE_THEMES)
    title = f"✝️ LIVE: {chosen_topic} | Jesus Hears You"
    description = (
        f"Join us live for {duration_minutes}+ minutes of uplifting conversation about Jesus, "
        f"scripture encouragement ({verse_ref}), and prayer. Type 'Amen' or your prayer request in the comments! 🙏✝️"
    )

    print(f"\n🔴 ========================================================")
    print(f"🔴 Jesus Hears You 9:16 Live Stream: {chosen_topic} ({duration_minutes}m)")
    print(f"🔴 ========================================================\n")

    with tempfile.TemporaryDirectory(prefix="christian_live_") as work_dir:
        dialogue = generate_live_dialogue(chosen_topic, verse_ref, target_minutes=duration_minutes)
        audio_path, actual_dur = build_dual_voice_audio(dialogue, work_dir, min_seconds=duration_minutes * 60.0)
        clips = fetch_live_background_videos(count=4, topic=chosen_topic)
        out_video = os.path.join(work_dir, f"jesus_live_{int(time.time())}.mp4")
        render_vertical_live_video(clips, audio_path, actual_dur, out_video, topic=chosen_topic, verse_ref=verse_ref)

        if dry_run:
            saved = os.path.join(OUTPUT_DIR, os.path.basename(out_video))
            shutil.copyfile(out_video, saved)
            print(f"🧪 Dry-run complete! Saved live video to: {saved}")
            return {"success": True, "dry_run": True, "video_path": saved, "duration": actual_dur}

        fb_rtmps = None
        fb_live_id = None
        if not yt_only:
            fb_rtmps, fb_live_id = create_facebook_live_stream(title, description)

        yt_key = None if fb_only else (YOUTUBE_LIVE_STREAM_KEY or None)
        ok = stream_video_live(out_video, fb_rtmps=fb_rtmps, yt_stream_key=yt_key)
        return {
            "success": ok,
            "fb_live_id": fb_live_id,
            "youtube_live": bool(yt_key),
            "duration": actual_dur,
            "title": title,
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Jesus Hears You Automated 10-Min 9:16 Live Streamer")
    parser.add_argument("--duration-minutes", type=int, default=10, help="Minimum live duration in minutes (default: 10)")
    parser.add_argument("--topic", type=str, default=None, help="Optional custom live stream topic")
    parser.add_argument("--dry-run", action="store_true", help="Generate the 9:16 video without streaming live")
    parser.add_argument("--fb-only", action="store_true", help="Stream to Facebook Live only")
    parser.add_argument("--yt-only", action="store_true", help="Stream to YouTube Live only")
    args = parser.parse_args()

    result = run_christian_live_cycle(
        duration_minutes=args.duration_minutes,
        topic=args.topic,
        dry_run=args.dry_run,
        fb_only=args.fb_only,
        yt_only=args.yt_only,
    )
    if not result.get("success"):
        raise SystemExit(1)
