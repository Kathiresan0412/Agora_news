import os
import json
import time
import requests
from config import (
    FB_PAGE_ID, FB_ACCESS_TOKEN,
    CHRISTIAN_FB_PAGE_ID, CHRISTIAN_FB_ACCESS_TOKEN,
    FB_BLOCK_STATE_FILE, FB_ERROR_368_COOLDOWN_SECONDS,
    FB_GRAPH_API_VERSION, clean_fb_token, clean_fb_pid
)
from ai_rewriter import strip_channel_names

# Persistent HTTP session for connection pooling & lower upload latency
_session = requests.Session()
_session.headers.update({
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "*/*"
})

def load_block_state():
    """
    Loads Facebook upload circuit breaker state from disk.
    Tracks temporary blocks (e.g. Error 368) per page ID.
    """
    if os.path.exists(FB_BLOCK_STATE_FILE):
        try:
            with open(FB_BLOCK_STATE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return data
        except Exception:
            return {"blocked_pages": {}}
    return {"blocked_pages": {}}

def save_block_state(state):
    """
    Saves Facebook upload circuit breaker state to disk.
    """
    try:
        with open(FB_BLOCK_STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"Notice: Failed to save FB block state: {e}")

def is_page_blocked(page_id):
    """
    Checks if a page ID is currently under a temporary block (Error 368).
    Returns: (is_blocked: bool, remaining_seconds: int, block_info: dict)
    """
    if not page_id:
        return False, 0, {}

    state = load_block_state()
    blocked_pages = state.get("blocked_pages", {})
    info = blocked_pages.get(str(page_id))

    if not info:
        return False, 0, {}

    blocked_until = info.get("blocked_until", 0)
    now = time.time()

    if now < blocked_until:
        remaining = int(blocked_until - now)
        return True, remaining, info
    else:
        # Cooldown has expired, auto-clear from state
        blocked_pages.pop(str(page_id), None)
        save_block_state(state)
        return False, 0, {}

def record_page_block(page_id, code=368, message="", cooldown_seconds=None):
    """
    Records a temporary block on a page (e.g. Error 368).
    Prevents further upload attempts until cooldown has passed.
    """
    if not page_id:
        return

    cooldown = cooldown_seconds if cooldown_seconds is not None else FB_ERROR_368_COOLDOWN_SECONDS
    now = time.time()
    blocked_until = now + cooldown

    state = load_block_state()
    if "blocked_pages" not in state:
        state["blocked_pages"] = {}

    until_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(blocked_until))
    state["blocked_pages"][str(page_id)] = {
        "error_code": code,
        "reason": message or "The action attempted has been deemed abusive or is otherwise disallowed.",
        "blocked_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "blocked_until": blocked_until,
        "blocked_until_str": until_str,
        "cooldown_seconds": cooldown
    }
    save_block_state(state)
    mins = int(cooldown / 60)
    print(f"\n🛑 [FB Circuit Breaker] Facebook returned Error {code}!")
    print(f"🛑 Page ID {page_id} is temporarily restricted by Facebook.")
    print(f"🛑 All further upload attempts HALTED for {mins} minutes (until {until_str}).\n")

def clear_page_block(page_id):
    """
    Manually clears a temporary block on a page.
    """
    state = load_block_state()
    if "blocked_pages" in state and str(page_id) in state["blocked_pages"]:
        del state["blocked_pages"][str(page_id)]
        save_block_state(state)
        print(f"✅ Cleared temporary block on Facebook Page {page_id}.")

def is_error_368(status_code, response_text, response_json=None):
    """
    Inspects response to detect Facebook Error 368:
    - Code 368: "The action attempted has been deemed abusive or is otherwise disallowed"
    - Subcode 368
    - Policy/rate-block messages ("going too fast", "temporarily blocked", "misusing this feature")
    """
    if response_json and isinstance(response_json, dict):
        err = response_json.get("error", {})
        if isinstance(err, dict):
            code = err.get("code")
            subcode = err.get("error_subcode")
            msg = (err.get("message") or "").lower()
            title = (err.get("error_user_title") or "").lower()
            user_msg = (err.get("error_user_msg") or "").lower()

            if code == 368 or subcode == 368:
                return True, err.get("message", "Facebook Error 368: Feature temporarily blocked.")
            if any(phrase in msg or phrase in title or phrase in user_msg for phrase in ["going too fast", "temporarily blocked", "misusing this feature", "deemed abusive"]):
                return True, err.get("message", "Facebook temporary block (rate limit / misuse).")

    # Fallback raw text search
    raw_lower = (response_text or "").lower()
    if '"code":368' in raw_lower or '"code": 368' in raw_lower or 'error_subcode":368' in raw_lower or 'error_subcode": 368' in raw_lower:
        return True, "Facebook Error 368 detected in response"
    if "going too fast" in raw_lower or "temporarily blocked from using it" in raw_lower or "deemed abusive" in raw_lower:
        return True, "Facebook temporary block detected in response"

    return False, ""

# Aliases to centralized sanitizer functions in config.py
sanitize_fb_token = clean_fb_token
sanitize_fb_page_id = clean_fb_pid

def publish_reel_to_facebook(video_path, headline, caption, article_link=None, engagement_question=None, page_id=None, access_token=None):
    """
    Publishes the 9:16 vertical video reel directly to the Facebook Page feed.
    Also auto-posts the first comment without any external news channel names or links.
    Supports custom page_id and access_token (e.g. for Christian page 'Jesus Hears You').
    Automatically detects Facebook Error 368 and halts further uploads temporarily.
    """
    target_page_id = sanitize_fb_page_id(page_id or FB_PAGE_ID)
    target_access_token = sanitize_fb_token(access_token or FB_ACCESS_TOKEN)

    if not target_page_id or not target_access_token:
        print("⚠️ Facebook credentials not set. Reel was not posted.")
        return {
            "success": False,
            "simulated": True,
            "error": "Facebook is not configured. Add your Page ID and Page access token to .env.",
        }

    print(f"🔑 Target FB Page ID: {target_page_id}")

    # 1. Circuit Breaker Check: Is page temporarily blocked due to Error 368?
    is_blocked, remaining_sec, block_info = is_page_blocked(target_page_id)
    if is_blocked:
        mins = max(1, int(remaining_sec / 60))
        until_str = block_info.get("blocked_until_str", "later")
        print(f"🛑 [FB Upload Halted] Page {target_page_id} is temporarily restricted by Facebook (Error 368).")
        print(f"🛑 Next attempt allowed after {until_str} ({mins}m remaining). Skipping upload.")
        return {
            "success": False,
            "error": f"Upload paused: Facebook Error 368 temporary block active until {until_str} (~{mins}m remaining).",
            "error_code": 368,
            "blocked_temporarily": True,
            "remaining_seconds": remaining_sec,
            "blocked_until": block_info.get("blocked_until")
        }

    if not video_path or not os.path.exists(video_path):
        return {"success": False, "error": "Video file not found."}

    # Ensure all text is completely stripped of external news channel names
    clean_caption = strip_channel_names(caption)

    graph_url = f"https://graph.facebook.com/{FB_GRAPH_API_VERSION}/{target_page_id}/video_reels"
    print(f"🚀 Uploading Reel to Facebook Page ({target_page_id}) ({video_path})...")

    try:
        file_size = os.path.getsize(video_path)
        # Meta's Page Reels API uses a start, binary upload, and finish sequence.
        start_resp = _session.post(
            graph_url,
            data={"upload_phase": "start", "access_token": target_access_token},
            timeout=30,
        )
        start_data = start_resp.json()
        if not start_resp.ok or not start_data.get("video_id"):
            resp_json = start_data if isinstance(start_data, dict) else None
            is_368, reason = is_error_368(start_resp.status_code, start_resp.text, resp_json)
            if is_368:
                record_page_block(target_page_id, code=368, message=reason)
                return {"success": False, "error": f"Facebook Error 368: {reason}", "error_code": 368, "blocked_temporarily": True}
            err = (resp_json or {}).get("error", {}).get("message", start_resp.text)
            return {"success": False, "error": f"Facebook Reel upload could not start ({start_resp.status_code}): {err}"}

        video_id = str(start_data["video_id"])
        upload_url = f"https://rupload.facebook.com/video-upload/{FB_GRAPH_API_VERSION}/{video_id}"
        with open(video_path, "rb") as vf:
            upload_resp = _session.post(
                upload_url,
                data=vf,
                headers={
                    "Authorization": f"OAuth {target_access_token}",
                    "offset": "0",
                    "file_size": str(file_size),
                    "Content-Type": "application/octet-stream",
                },
                timeout=180,
            )
        upload_data = upload_resp.json()
        if not upload_resp.ok or not upload_data.get("success"):
            err = (upload_data.get("error") or {}).get("message", upload_resp.text) if isinstance(upload_data, dict) else upload_resp.text
            return {"success": False, "error": f"Facebook Reel file upload failed ({upload_resp.status_code}): {err}", "video_id": video_id}

        finish_resp = _session.post(
            graph_url,
            data={
                "upload_phase": "finish",
                "video_id": video_id,
                "video_state": "PUBLISHED",
                "title": headline or "",
                "description": clean_caption,
                "access_token": target_access_token,
            },
            timeout=60,
        )
        finish_data = finish_resp.json()
        if finish_resp.ok and finish_data.get("success"):
            print(f"🎉 Successfully posted Reel to Facebook! Video ID: {video_id}")
            return {"success": True, "video_id": video_id, "post_id": finish_data.get("post_id")}

        is_368, reason = is_error_368(finish_resp.status_code, finish_resp.text, finish_data)
        if is_368:
            record_page_block(target_page_id, code=368, message=reason)
            cooldown_mins = int(FB_ERROR_368_COOLDOWN_SECONDS / 60)
            return {
                "success": False,
                "error": f"Facebook Error 368: Feature temporarily blocked ({reason}). Pausing uploads for {cooldown_mins} minutes.",
                "error_code": 368,
                "blocked_temporarily": True,
                "retry_after_seconds": FB_ERROR_368_COOLDOWN_SECONDS,
                "video_id": video_id,
            }

        err = (finish_data.get("error") or {}).get("message", finish_resp.text) if isinstance(finish_data, dict) else finish_resp.text
        return {"success": False, "error": f"Facebook Reel publish failed ({finish_resp.status_code}): {err}", "video_id": video_id}
    except Exception as e:
        print(f"❌ Facebook upload exception: {type(e).__name__}: {e}")
        return {"success": False, "error": f"Facebook upload exception: {type(e).__name__}"}

def publish_christian_reel_to_facebook(video_path, headline, caption):
    """
    Publishes a reel specifically to the 'Jesus Hears You' Facebook Page.
    """
    return publish_reel_to_facebook(
        video_path=video_path,
        headline=headline,
        caption=caption,
        page_id=CHRISTIAN_FB_PAGE_ID,
        access_token=CHRISTIAN_FB_ACCESS_TOKEN
    )
