import os
import json
import time
import re
import requests
from config import (
    BASE_DIR,
    GEMINI_API_KEY,
    CHRISTIAN_FB_PAGE_ID,
    CHRISTIAN_FB_ACCESS_TOKEN,
    FB_PAGE_ID,
    FB_ACCESS_TOKEN,
    FB_GRAPH_API_VERSION,
    CHRISTIAN_HISTORY_FILE,
    redact_url_secrets
)

REPLIED_COMMENTS_FILE = os.path.join(BASE_DIR, "replied_comments.json")

_session = requests.Session()
_session.headers.update({
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "*/*"
})

def load_replied_comments():
    """
    Loads registry of all comments already answered by the AI bot.
    Never replies twice to the same comment.
    """
    if os.path.exists(REPLIED_COMMENTS_FILE):
        try:
            with open(REPLIED_COMMENTS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return data
        except Exception as e:
            print(f"Notice: Failed to load replied comments: {e}")
    return {"replied_comment_ids": [], "replies": []}

def save_replied_comments(data):
    """
    Persists registry of answered comments to disk.
    """
    try:
        with open(REPLIED_COMMENTS_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    except Exception as e:
        print(f"Notice: Failed to save replied comments: {e}")

def record_replied_comment(comment_id, original_text, reply_text, commenter_name=None, post_id=None, reply_type="public"):
    """
    Logs an answered comment to prevent duplicate responses.
    """
    data = load_replied_comments()
    cid_str = str(comment_id).strip()
    if cid_str not in data.get("replied_comment_ids", []):
        data.setdefault("replied_comment_ids", []).append(cid_str)

    data.setdefault("replies", []).insert(0, {
        "comment_id": cid_str,
        "post_id": str(post_id or ""),
        "commenter_name": commenter_name or "Viewer",
        "comment_text": original_text,
        "reply_text": reply_text,
        "reply_type": reply_type,
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S")
    })

    if len(data["replied_comment_ids"]) > 1000:
        data["replied_comment_ids"] = data["replied_comment_ids"][-1000:]

    if len(data["replies"]) > 300:
        data["replies"] = data["replies"][:300]

    save_replied_comments(data)

def is_comment_already_replied(comment_id):
    data = load_replied_comments()
    return str(comment_id).strip() in data.get("replied_comment_ids", [])

def generate_pastoral_ai_reply(comment_text, commenter_name=None, reel_context=None):
    """
    Uses Google Gemini to craft a warm, empathetic, compassionate Christian pastoral reply:
    - If user says 'Amen', 'Praise God', or 'Hallelujah': responds with a warm, personal blessing.
    - If user shares a prayer request (sickness, pain, sorrow, job, exams): writes a gentle, specific prayer lifting them up to Jesus.
    - If user asks about the Bible or verse: provides encouraging Biblical wisdom.
    - Short & heartfelt (1-3 sentences max).
    - NEVER mentions 'AI', 'bot', or robotic greetings.
    """
    if not comment_text or not comment_text.strip():
        return None

    clean_text = comment_text.strip()
    name_str = f" from {commenter_name}" if commenter_name else ""

    # Quick smart fallback rules if Gemini key is offline
    prompt = f"""
You are the warm, compassionate pastoral voice for the Christian Facebook page "Jesus Hears You".
A viewer{name_str} just left this comment on our devotional Reel:
"{clean_text}"

Reel context: {reel_context or 'Daily scripture promise & Christian prayer'}

Write a personal, faith-filled, and comforting reply in natural English:
1. If they said "Amen", "Praise the Lord", or similar: Send a warm, joyful blessing for their home and day.
2. If they asked for prayer (sickness, family, sadness, loneliness, exams): Write a heartfelt, specific 2-sentence prayer in Jesus' name lifting up their need.
3. If they asked a question about God or scripture: Offer gentle, encouraging Biblical reassurance.
4. Keep it short (25 to 45 words, 1-3 sentences).
5. Use warm faith emojis (🙏, ✨, 🕊️, 💖).
6. STRICT: NEVER say you are an AI or bot! Speak naturally with pastoral love.

Return ONLY the reply text, no quotes, no extra formatting.
"""
    if GEMINI_API_KEY:
        models = ["gemini-flash-lite-latest", "gemini-flash-latest"]
        for model in models:
            try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
                payload = {
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"temperature": 0.8, "maxOutputTokens": 120}
                }
                resp = _session.post(url, json=payload, headers={"x-goog-api-key": GEMINI_API_KEY}, timeout=12)
                if resp.status_code == 200:
                    data = resp.json()
                    ans = data["candidates"][0]["content"]["parts"][0]["text"].strip()
                    # Clean up quotes if present
                    ans = re.sub(r'^["\']|["\']$', '', ans).strip()
                    if ans:
                        return ans
            except Exception as e:
                print(f"Notice: Gemini comment reply notice ({model}): {e}")

    # Fallback pastoral templates if Gemini is unavailable
    lower = clean_text.lower()
    if any(w in lower for w in ["amen", "praise", "hallelujah", "thank you", "thanks"]):
        blessings = [
            "God bless you richly! May His divine peace, love, and favor fill your home and heart today! 🙏✨",
            "Amen and Amen! Stand firm on His promises today—the Lord is fighting your battles! 🕊️💖",
            "Blessings to you! May the grace of our Lord Jesus Christ surround your family with unshakeable peace! 🌟🙏"
        ]
        import random
        return random.choice(blessings)
    elif any(w in lower for w in ["pray", "sick", "heal", "help", "pain", "sad", "mother", "father", "son", "daughter"]):
        return "Lord Jesus, we lift this precious need to You. Touch them with Your divine healing and comfort, replace every worry with peace, and make a way where there seems to be no way. In Jesus' mighty name, Amen. We are praying with you! 🙏🕊️"
    else:
        return "Thank you for watching and sharing your heart with us! May the Lord bless you, protect your steps, and fill your day with His everlasting joy! ✝️🕊️"

def fetch_recent_christian_video_ids(max_videos=6):
    """
    Retrieves video IDs of recently posted devotional reels:
    1. Queries Facebook Graph API for active published reels directly from Page.
    2. Supplements with recent records from christian_history.json.
    """
    video_ids = []

    # 1. Live published reels directly from Facebook Graph API
    if CHRISTIAN_FB_PAGE_ID and CHRISTIAN_FB_ACCESS_TOKEN:
        try:
            url = f"https://graph.facebook.com/{FB_GRAPH_API_VERSION}/{CHRISTIAN_FB_PAGE_ID}/videos?fields=id,title&limit={max_videos}&access_token={CHRISTIAN_FB_ACCESS_TOKEN}"
            resp = _session.get(url, timeout=12)
            if resp.status_code == 200:
                data = resp.json().get("data", [])
                for v in data:
                    vid = str(v.get("id"))
                    if vid and vid not in video_ids:
                        video_ids.append(vid)
        except Exception as e:
            print(f"Notice: Failed to fetch videos from FB API: {e}")

    # 2. Supplement from local history
    if len(video_ids) < max_videos and os.path.exists(CHRISTIAN_HISTORY_FILE):
        try:
            with open(CHRISTIAN_HISTORY_FILE, "r", encoding="utf-8") as f:
                hist = json.load(f)
                if isinstance(hist, list):
                    for h in hist:
                        vid = h.get("fb_video_id")
                        if vid and str(vid) not in video_ids:
                            video_ids.append(str(vid))
        except Exception:
            pass

    return video_ids[:max_videos]

def fetch_comments_for_video(video_id, access_token):
    """
    Fetches comments on a Facebook video/reel via Graph API.
    """
    url = f"https://graph.facebook.com/{FB_GRAPH_API_VERSION}/{video_id}/comments"
    try:
        resp = _session.get(
            url,
            params={"fields": "id,message,from,created_time", "limit": 25, "access_token": access_token},
            timeout=12,
        )
        if resp.status_code == 200:
            return resp.json().get("data", [])
    except Exception as e:
        print(f"Notice: Exception fetching comments for {video_id}: {redact_url_secrets(e)}")
    return []

def post_public_comment_reply(comment_id, reply_text, access_token):
    """
    Posts a public reply directly underneath the viewer's comment.
    API: POST https://graph.facebook.com/{FB_GRAPH_API_VERSION}/{comment_id}/comments
    """
    url = f"https://graph.facebook.com/{FB_GRAPH_API_VERSION}/{comment_id}/comments"
    payload = {
        "message": reply_text,
        "access_token": access_token
    }
    try:
        resp = _session.post(url, data=payload, timeout=15)
        if resp.status_code in (200, 201):
            return {"success": True, "reply_id": resp.json().get("id")}
        else:
            return {"success": False, "error": resp.text, "status_code": resp.status_code}
    except Exception as e:
        return {"success": False, "error": str(e)}

def post_private_messenger_reply(comment_id, reply_text, access_token):
    """
    Sends a DIRECT private Messenger message to the person who commented!
    Meta-approved feature: Allows Pages to send one direct private message
    in response to any post/reel comment.
    API: POST https://graph.facebook.com/{FB_GRAPH_API_VERSION}/{comment_id}/private_replies
    """
    url = f"https://graph.facebook.com/{FB_GRAPH_API_VERSION}/{comment_id}/private_replies"
    payload = {
        "message": reply_text,
        "access_token": access_token
    }
    try:
        resp = _session.post(url, data=payload, timeout=15)
        if resp.status_code in (200, 201):
            return {"success": True, "result": resp.json()}
        else:
            return {"success": False, "error": resp.text, "status_code": resp.status_code}
    except Exception as e:
        return {"success": False, "error": str(e)}

def run_christian_comment_reply_cycle(send_private_dms=False, max_replies_per_cycle=10):
    """
    Scans recent 'Jesus Hears You' reels for new viewer comments,
    generates personalized pastoral replies with Gemini,
    and publishes replies automatically!
    """
    if not CHRISTIAN_FB_PAGE_ID or not CHRISTIAN_FB_ACCESS_TOKEN:
        return {
            "success": False,
            "error": "Facebook Page credentials not configured for Jesus Hears You."
        }

    print("\n✝️ ========================================================")
    print("✝️ Jesus Hears You AI Comment Responder: Scanning for new comments...")
    print("✝️ ========================================================\n")

    video_ids = fetch_recent_christian_video_ids(max_videos=6)
    if not video_ids:
        print("Notice: No published video IDs found in history or Facebook API.")
        return {"success": True, "replied_count": 0, "message": "No active videos found to scan."}

    replied_count = 0
    results = []

    for vid in video_ids:
        if replied_count >= max_replies_per_cycle:
            break

        comments = fetch_comments_for_video(vid, CHRISTIAN_FB_ACCESS_TOKEN)
        for comm in comments:
            cid = comm.get("id")
            text = (comm.get("message") or "").strip()
            sender = comm.get("from") or {}
            sender_id = sender.get("id")
            sender_name = sender.get("name") or "Friend"

            # 1. Skip if missing id or already replied
            if not cid or is_comment_already_replied(cid):
                continue

            # 2. Skip if comment was made by the Page itself
            if sender_id and str(sender_id) == str(CHRISTIAN_FB_PAGE_ID):
                continue

            # 3. Skip empty comments
            if not text:
                continue

            print(f"💬 Found new comment on Video {vid} from {sender_name}: '{text[:60]}'...")

            # 4. Generate AI pastoral reply with Gemini
            ai_reply = generate_pastoral_ai_reply(text, commenter_name=sender_name)
            if not ai_reply:
                continue

            print(f"🤖 Generated AI Reply: '{ai_reply}'")

            # 5. Post Public Reply
            pub_res = post_public_comment_reply(cid, ai_reply, CHRISTIAN_FB_ACCESS_TOKEN)
            
            # 6. Optionally Send Private Messenger DM (if enabled)
            if send_private_dms:
                private_msg = f"God bless you {sender_name}! Thank you for watching 'Jesus Hears You'. Here is our prayer for you: {ai_reply}"
                post_private_messenger_reply(cid, private_msg, CHRISTIAN_FB_ACCESS_TOKEN)

            if pub_res.get("success"):
                record_replied_comment(
                    comment_id=cid,
                    original_text=text,
                    reply_text=ai_reply,
                    commenter_name=sender_name,
                    post_id=vid,
                    reply_type="public"
                )
                replied_count += 1
                results.append({
                    "comment_id": cid,
                    "sender": sender_name,
                    "comment": text,
                    "reply": ai_reply,
                    "status": "Replied Successfully"
                })
                print(f"✅ Successfully replied to {sender_name}!")
            else:
                err_msg = pub_res.get("error", "")
                results.append({
                    "comment_id": cid,
                    "sender": sender_name,
                    "comment": text,
                    "reply": ai_reply,
                    "status": f"Failed: {err_msg[:80]}"
                })
                print(f"⚠️ Could not post reply: {err_msg}")

            time.sleep(1.5)  # Safe rate-limiting pause between comments

    print(f"\n🎉 Comment reply cycle complete! Replied to {replied_count} comments.\n")
    return {
        "success": True,
        "replied_count": replied_count,
        "results": results
    }


SEED_PRAYER_COMMENTS = [
    "🙏 Heavenly Father, I pray for everyone reading this right now. If you need a breakthrough in your health, finances, or family this week, write AMEN and your prayer request below. Jesus hears you! ❤️",
    "🕊️ Jesus said: 'Come to Me, all you who are weary, and I will give you rest.' Whatever burden you carried into today, leave it here in the comments. Type AMEN to surrender it! 🙏✨",
    "✨ May God open doors for you this week that no man can shut. If you receive this divine favor over your household, declare AMEN and tag someone you love! ❤️",
    "🛡️ Praying Psalm 91 protection over every single person watching this right now. No weapon formed against your family shall prosper. Type AMEN in Jesus' mighty name! 🙏",
    "💖 God sees your silent tears and hears your quiet prayers. Healing, unexpected peace, and restoration are coming to your life. Type AMEN to claim it! ✝️"
]

def post_seed_prayer_comment(video_id, category_id=None, headline=None, verse_reference=None, engagement_question=None):
    """
    Posts an immediate story-specific seed prayer comment from the Page
    right after a Reel is published on Facebook to trigger early comment velocity.
    """
    if not video_id or not CHRISTIAN_FB_PAGE_ID or not CHRISTIAN_FB_ACCESS_TOKEN:
        print("Notice: Missing video ID or Facebook Page credentials for seed prayer comment.")
        return {"success": False, "error": "Missing video ID or Page credentials."}

    import random
    if engagement_question and (verse_reference or headline):
        ref_part = f"({verse_reference}) " if verse_reference else ""
        seed_msg = f"🙏 {ref_part}{engagement_question.strip()} — Drop your prayer or type AMEN below! ✝️"
    elif engagement_question:
        seed_msg = f"🙏 {engagement_question.strip()}"
    else:
        seed_msg = random.choice(SEED_PRAYER_COMMENTS)
    try:
        from long_form_scheduler import get_latest_long_form_url
        lf_url = get_latest_long_form_url("christian", "facebook")
        if lf_url:
            seed_msg += f"\n\n📺 Watch today's full prayer & scripture reflection: {lf_url}"
    except Exception:
        pass
    url = f"https://graph.facebook.com/{FB_GRAPH_API_VERSION}/{video_id}/comments"
    payload = {
        "message": seed_msg,
        "access_token": CHRISTIAN_FB_ACCESS_TOKEN
    }

    try:
        resp = _session.post(url, data=payload, timeout=15)
        if resp.status_code == 200:
            comm_data = resp.json()
            comm_id = comm_data.get("id")
            print(f"🎉 Seed Prayer Comment posted on Reel {video_id}: ID {comm_id}")
            record_replied_comment(
                comment_id=comm_id,
                original_text="Seed Prayer Booster",
                reply_text=seed_msg,
                commenter_name="Jesus Hears You",
                post_id=video_id,
                reply_type="seed_comment"
            )
            return {"success": True, "comment_id": comm_id}
        else:
            print(f"Notice: Failed to post seed prayer comment: {resp.text}")
            return {"success": False, "error": resp.text, "status_code": resp.status_code}
    except Exception as e:
        print(f"Notice: Seed comment notice: {e}")
        return {"success": False, "error": str(e)}


def post_news_seed_comment(video_id, engagement_question=None, headline=None):
    """Post a story-specific Tamil discussion question as the first FB comment on a News Reel."""
    if not video_id or not FB_PAGE_ID or not FB_ACCESS_TOKEN:
        return {"success": False, "error": "Missing News FB credentials or video_id."}
    debate_defaults = [
        "நீங்கள் இதை ஆதரிக்கிறீர்களா? YES / NO என்று கமெண்ட் செய்யுங்கள் 👇",
        "இது சரியான முடிவா, தவறான முடிவா? உங்கள் கருத்தை கீழே பதிவிடுங்கள் 👇",
        "இதற்கு உங்கள் மதிப்பெண் என்ன? 1 முதல் 10 வரை கமெண்ட் செய்யுங்கள் 👇",
        "இந்த விஷயத்தில் யார் பக்கம் நியாயம்? உங்கள் கருத்தை பகிருங்கள் 👇",
    ]
    q = (engagement_question or "").strip() or random.choice(debate_defaults)
    if headline and len(headline.strip()) < 90:
        msg = f"💬 {headline.strip()}\n\n{q}"
    else:
        msg = f"💬 {q}"
    try:
        from long_form_scheduler import get_latest_long_form_url
        lf_url = get_latest_long_form_url("news", "facebook")
        if lf_url:
            msg += f"\n\n📺 இன்றைய முழு செய்தித் தொகுப்பு: {lf_url}"
    except Exception:
        pass
    try:
        resp = _session.post(
            f"https://graph.facebook.com/{FB_GRAPH_API_VERSION}/{video_id}/comments",
            data={"message": msg, "access_token": FB_ACCESS_TOKEN},
            timeout=15,
        )
        if resp.status_code == 200:
            cid = resp.json().get("id")
            record_replied_comment(cid, "News Seed Booster", msg, "செய்தி மையம்", video_id, "news_seed_comment")
            print(f"🎉 News FB Seed Comment posted on Reel {video_id}: ID {cid}")
            return {"success": True, "comment_id": cid}
        return {"success": False, "error": resp.text, "status_code": resp.status_code}
    except Exception as e:
        return {"success": False, "error": str(e)}


def run_news_comment_reply_cycle(max_posts=6):
    """Scan recent Tamil News FB Reels and reply to unanswered viewer comments with Gemini."""
    if not FB_PAGE_ID or not FB_ACCESS_TOKEN:
        return {"success": False, "error": "News FB credentials not configured."}
    try:
        from youtube_comment_bot import generate_news_ai_reply
    except Exception:
        generate_news_ai_reply = None

    replied_count = 0
    try:
        v_resp = _session.get(
            f"https://graph.facebook.com/{FB_GRAPH_API_VERSION}/{FB_PAGE_ID}/videos",
            params={"fields": "id,description", "limit": max_posts, "access_token": FB_ACCESS_TOKEN},
            timeout=12,
        )
        if v_resp.status_code != 200:
            return {"success": False, "error": v_resp.text}
        videos = v_resp.json().get("data", [])
    except Exception as e:
        return {"success": False, "error": str(e)}

    for v in videos:
        vid = v.get("id")
        if not vid:
            continue
        comments = fetch_comments_for_video(vid, FB_ACCESS_TOKEN)
        for c in comments:
            cid = c.get("id")
            from_obj = c.get("from") or {}
            if not cid or str(from_obj.get("id", "")) == str(FB_PAGE_ID) or is_comment_already_replied(cid):
                continue
            text = (c.get("message") or "").strip()
            if not text:
                continue
            sender = from_obj.get("name") or "நண்பரே"
            reply = generate_news_ai_reply(text, commenter_name=sender) if generate_news_ai_reply else "உங்கள் கருத்துக்கு நன்றி! தொடர்ந்து செய்திகளுடன் இணைந்திருங்கள்."
            if not reply:
                continue
            pub_res = post_public_comment_reply(cid, reply, FB_ACCESS_TOKEN)
            if pub_res.get("success"):
                record_replied_comment(cid, text, reply, sender, vid, "news_fb_public")
                replied_count += 1
                time.sleep(1.2)
    return {"success": True, "replied_count": replied_count}


if __name__ == "__main__":
    import sys
    mode = (sys.argv[1] if len(sys.argv) > 1 else "christian").strip().lower()
    if mode == "news":
        print("📰 Running AI Comment Bot on Tamil News Facebook page...")
        print("Result:", run_news_comment_reply_cycle())
    else:
        print("✝️ Running AI Comment Bot on Jesus Hears You Facebook page...")
        print("Result:", run_christian_comment_reply_cycle(send_private_dms=False))
