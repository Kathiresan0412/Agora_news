"""Lightweight analytics feedback loop using YouTube Data API & Meta Graph API."""

import json
import os
import random
import time
import requests
from config import (
    BASE_DIR,
    CHRISTIAN_HISTORY_FILE,
    CHRISTIAN_FB_ACCESS_TOKEN,
    FB_ACCESS_TOKEN,
    FB_GRAPH_API_VERSION,
)

NEWS_HISTORY_FILE = os.path.join(BASE_DIR, "reels_history.json")

ANALYTICS_STATE_FILE = os.path.join(BASE_DIR, "analytics_state.json")
REFRESH_INTERVAL_SEC = 6 * 3600  # Refresh at most once every 6 hours


def _load_analytics() -> dict:
    if os.path.exists(ANALYTICS_STATE_FILE):
        try:
            with open(ANALYTICS_STATE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, dict) else {}
        except Exception:
            pass
    return {}


def _save_analytics(state: dict) -> None:
    try:
        with open(ANALYTICS_STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(state, f, separators=(",", ":"))
    except Exception:
        pass


def _fetch_youtube_stats(video_ids: list[str], channel: str) -> dict[str, int]:
    """Return video_id -> engagement score (views + 5*likes + 10*comments)."""
    if not video_ids:
        return {}
    try:
        from youtube_publisher import is_youtube_configured, get_youtube_access_token
        if not is_youtube_configured(channel):
            return {}
        token = get_youtube_access_token(channel)
        if not token:
            return {}
        resp = requests.get(
            "https://www.googleapis.com/youtube/v3/videos",
            params={"part": "statistics", "id": ",".join(video_ids[:25])},
            headers={"Authorization": f"Bearer {token}"},
            timeout=10,
        )
        if resp.status_code != 200:
            return {}
        scores = {}
        for item in resp.json().get("items", []):
            st = item.get("statistics", {})
            views = int(st.get("viewCount", 0) or 0)
            likes = int(st.get("likeCount", 0) or 0)
            comments = int(st.get("commentCount", 0) or 0)
            scores[item["id"]] = views + (5 * likes) + (10 * comments)
        return scores
    except Exception:
        return {}


def _fetch_fb_score(video_id: str, token: str) -> int:
    if not video_id or not token:
        return 0
    try:
        resp = requests.get(
            f"https://graph.facebook.com/{FB_GRAPH_API_VERSION}/{video_id}",
            params={"fields": "views,likes.summary(true),comments.summary(true)", "access_token": token},
            timeout=8,
        )
        if resp.status_code != 200:
            return 0
        d = resp.json()
        views = int(d.get("views", 0) or 0)
        likes = int((d.get("likes") or {}).get("summary", {}).get("total_count", 0) or 0)
        comments = int((d.get("comments") or {}).get("summary", {}).get("total_count", 0) or 0)
        return views + (5 * likes) + (10 * comments)
    except Exception:
        return 0


def refresh_analytics(force: bool = False) -> dict:
    """Aggregate recent performance scores by category for Christian & News channels."""
    state = _load_analytics()
    now = time.time()
    if not force and (now - state.get("updated_at", 0)) < REFRESH_INTERVAL_SEC:
        return state

    christian_scores: dict[str, list[int]] = {}
    if os.path.exists(CHRISTIAN_HISTORY_FILE):
        try:
            with open(CHRISTIAN_HISTORY_FILE, "r", encoding="utf-8") as f:
                ch_hist = json.load(f)[:20]
            yt_ids = [str(h["youtube_video_id"]) for h in ch_hist if h.get("youtube_video_id")]
            yt_stats = _fetch_youtube_stats(yt_ids, "christian")
            for h in ch_hist:
                cat = h.get("category_id") or "promise"
                score = yt_stats.get(str(h.get("youtube_video_id", "")), 0)
                if h.get("fb_video_id") and CHRISTIAN_FB_ACCESS_TOKEN:
                    score += _fetch_fb_score(str(h["fb_video_id"]), CHRISTIAN_FB_ACCESS_TOKEN)
                if score > 0:
                    christian_scores.setdefault(cat, []).append(score)
        except Exception:
            pass

    news_scores: dict[str, list[int]] = {}
    if os.path.exists(NEWS_HISTORY_FILE):
        try:
            with open(NEWS_HISTORY_FILE, "r", encoding="utf-8") as f:
                n_hist = json.load(f)[:20]
            yt_ids = [str(h["youtube_video_id"]) for h in n_hist if h.get("youtube_video_id")]
            yt_stats = _fetch_youtube_stats(yt_ids, "news")
            for h in n_hist:
                cat = h.get("category") or "breaking"
                score = yt_stats.get(str(h.get("youtube_video_id", "")), 0)
                if h.get("fb_video_id") and FB_ACCESS_TOKEN:
                    score += _fetch_fb_score(str(h["fb_video_id"]), FB_ACCESS_TOKEN)
                if score > 0:
                    news_scores.setdefault(cat, []).append(score)
        except Exception:
            pass

    def _avg(buckets: dict[str, list[int]]) -> dict[str, int]:
        return {k: round(sum(v) / len(v)) for k, v in buckets.items() if v}

    state = {
        "updated_at": int(now),
        "christian_avg": _avg(christian_scores),
        "news_avg": _avg(news_scores),
    }
    _save_analytics(state)
    return state


def get_top_christian_category() -> str | None:
    """Return the highest-performing Christian category ID, if metrics are available."""
    state = refresh_analytics()
    avgs = state.get("christian_avg") or {}
    if not avgs:
        return None
    return max(avgs.items(), key=lambda kv: kv[1])[0]


def pick_weighted_christian_category(default_cat: dict, categories: list[dict]) -> dict:
    """30% of the time, favor the top-performing Christian category while preserving rotation."""
    top_id = get_top_christian_category()
    if top_id and random.random() < 0.30:
        for c in categories:
            if c.get("id") == top_id:
                return c
    return default_cat
