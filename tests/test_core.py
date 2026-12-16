"""Offline unit tests for core deduplication, security redaction, clip filtering, and scheduling."""

from datetime import datetime
import os
import tempfile
import unittest
from unittest.mock import patch


class TestCoreGuards(unittest.TestCase):
    def test_redact_url_secrets_masks_pixabay_and_fb_tokens(self):
        from config import redact_url_secrets
        raw = "Error fetching https://pixabay.com/api/?key=58754336-secret123&q=jesus with EAAbCdEfGhIjKlMnOpQrStUv"
        cleaned = redact_url_secrets(raw)
        self.assertNotIn("58754336-secret123", cleaned)
        self.assertNotIn("EAAbCdEfGhIjKlMnOpQrStUv", cleaned)
        self.assertIn("key=[REDACTED]", cleaned)
        self.assertIn("[REDACTED_FB_TOKEN]", cleaned)

    def test_is_genuine_jesus_clip_christmas_gating(self):
        from pixabay_fetcher import is_genuine_jesus_clip
        nativity_hit = {"id": 9999999, "duration": 12, "tags": "nativity manger bethlehem"}
        church_hit = {"id": 9999998, "duration": 12, "tags": "cathedral church prayer"}
        mountain_hit = {"id": 9999997, "duration": 12, "tags": "mountain sky clouds nature"}
        self.assertFalse(is_genuine_jesus_clip(nativity_hit, allow_christmas=False))
        self.assertTrue(is_genuine_jesus_clip(nativity_hit, allow_christmas=True))
        self.assertTrue(is_genuine_jesus_clip(church_hit, allow_christmas=False))
        self.assertFalse(is_genuine_jesus_clip(mountain_hit, allow_christmas=True))

    def test_long_form_scheduler_ist_window(self):
        import long_form_scheduler as lfs
        with tempfile.TemporaryDirectory() as td:
            state_path = os.path.join(td, "lf_state.json")
            with patch.object(lfs, "STATE_FILE", state_path):
                # Inside window (12:00 IST) after target (10:00) -> True
                lfs.save_long_form_state({"christian": {"target_date": "2026-12-09", "target_time": "10:00"}})
                fake_noon = datetime(2026, 12, 9, 12, 0, tzinfo=lfs.IST)
                with patch.object(lfs, "_now_ist", return_value=fake_noon):
                    self.assertTrue(lfs.should_post_long_form_now("christian"))
                # Outside window (18:00 IST) -> False
                fake_evening = datetime(2026, 12, 9, 18, 0, tzinfo=lfs.IST)
                with patch.object(lfs, "_now_ist", return_value=fake_evening):
                    self.assertFalse(lfs.should_post_long_form_now("christian"))
                # Already posted today -> False
                with patch.object(lfs, "_now_ist", return_value=fake_noon):
                    lfs.mark_long_form_posted("/tmp/v.mp4", channel="christian", yt_url="https://youtu.be/abc")
                    self.assertFalse(lfs.should_post_long_form_now("christian"))
                    self.assertEqual(lfs.get_latest_long_form_url("christian", "youtube"), "https://youtu.be/abc")

    def test_upload_retry_queue_enqueue_and_protect(self):
        import upload_retry as ur
        with tempfile.TemporaryDirectory() as td:
            q_path = os.path.join(td, "pending.json")
            vid_path = os.path.join(td, "clip_123.mp4")
            with open(vid_path, "wb") as f:
                f.write(b"fake_mp4")
            with patch.object(ur, "QUEUE_FILE", q_path):
                ur.enqueue_failed_upload("christian", "facebook", vid_path, {"headline": "Test"})
                self.assertIn("clip_123.mp4", ur.get_protected_video_files())
                with patch("fb_publisher.is_page_blocked", return_value=(True, 600, {})):
                    self.assertEqual(ur.process_pending_uploads("christian"), 0)

    def test_fb_comment_bot_null_from_and_studio_trigger_no_ct(self):
        import fb_comment_bot as fcb
        import app as studio_app
        with patch.object(fcb, "CHRISTIAN_FB_PAGE_ID", "123"), \
             patch.object(fcb, "CHRISTIAN_FB_ACCESS_TOKEN", "tok"), \
             patch.object(fcb, "fetch_recent_christian_video_ids", return_value=["v1"]), \
             patch.object(fcb, "fetch_comments_for_video", return_value=[{"id": "c1", "message": "Amen", "from": None}]), \
             patch.object(fcb, "is_comment_already_replied", return_value=True):
            res = fcb.run_christian_comment_reply_cycle()
            self.assertTrue(res["success"])

        client = studio_app.app.test_client()
        with patch("long_form_pipeline.run_daily_christian_long_form_cycle", return_value={"success": True}):
            r = client.post("/api/long-form/trigger")
            self.assertEqual(r.status_code, 200)

    def test_long_form_thumbnail_and_xfade_render(self):
        from PIL import Image
        from long_form_composer import create_long_form_thumbnail, compose_long_form_video
        thumb = create_long_form_thumbnail("assets/jesus_visuals/jesus_prayer.jpg", "Peace Be Still Today", "JESUS HEARS YOU")
        self.assertIsNotNone(thumb)
        with Image.open(thumb) as im:
            self.assertEqual(im.size, (1280, 720))
        os.remove(thumb)

        vid = compose_long_form_video(
            visual_paths=["assets/jesus_visuals/jesus_prayer.jpg", "assets/jesus_visuals/jesus_blessing.jpg"],
            voice_audio_path="assets/audio/christian_bg_2.mp3",
            total_duration=5.0,
            bg_music_path="assets/audio/christian_bg_3.mp3",
            subtitles=[{"text": "God", "start": 0.2, "end": 1.0}, {"text": "blesses", "start": 1.0, "end": 2.0}, {"text": "you.", "start": 2.0, "end": 3.5}],
        )
        self.assertIsNotNone(vid)
        self.assertTrue(os.path.exists(vid))
        os.remove(vid)

    def test_run_news_comment_reply_cycle_single_list_unpack(self):
        import fb_comment_bot as fcb
        class FakeResp:
            status_code = 200
            def json(self):
                return {"data": [{"id": "v1"}]}
        with patch.object(fcb, "FB_PAGE_ID", "123"), \
             patch.object(fcb, "FB_ACCESS_TOKEN", "tok"), \
             patch.object(fcb._session, "get", return_value=FakeResp()), \
             patch.object(fcb, "fetch_comments_for_video", return_value=[{"id": "c1", "message": "Super!", "from": {"id": "u1", "name": "Ravi"}}]), \
             patch.object(fcb, "is_comment_already_replied", return_value=True):
            res = fcb.run_news_comment_reply_cycle(max_posts=1)
            self.assertTrue(res["success"])

    def test_youtube_comment_bot_skips_own_channel_comments(self):
        import youtube_comment_bot as ycb
        own_thread = {
            "id": "th_own",
            "snippet": {
                "channelId": "UC_MY_CHANNEL",
                "topLevelComment": {
                    "id": "c_own",
                    "snippet": {
                        "textDisplay": "🙏 (Psalm 4:8) Type AMEN!",
                        "authorDisplayName": "@jesushearsyou2026",
                        "authorChannelId": {"value": "UC_MY_CHANNEL"},
                    },
                },
            },
        }
        with patch.object(ycb, "is_youtube_configured", return_value=True), \
             patch.object(ycb, "get_youtube_access_token", return_value="tok"), \
             patch.object(ycb, "fetch_recent_youtube_video_ids", return_value=["vid1"]), \
             patch.object(ycb, "fetch_comments_for_youtube_video", return_value=([own_thread], None)), \
             patch.object(ycb, "is_comment_already_replied", return_value=False), \
             patch.object(ycb, "post_youtube_comment_reply") as mock_post:
            res = ycb.run_youtube_comment_reply_cycle(channel="christian")
            self.assertTrue(res["success"])
            self.assertEqual(res["replied_count"], 0)
            mock_post.assert_not_called()

    def test_christian_daily_post_count_exceeds_history_cap(self):
        import datetime
        import christian_pipeline as cp
        import christian_content_engine as cce
        today_str = datetime.date.today().strftime("%Y-%m-%d")
        with patch.object(cp, "load_christian_history", return_value=[]), \
             patch.object(cce, "load_christian_state", return_value={"daily_counts": {today_str: 45}}):
            self.assertEqual(cp.get_today_christian_post_count(), 45)

    def test_youtube_daily_quota_split_and_long_form_reserve(self):
        import youtube_publisher as yp
        with tempfile.TemporaryDirectory() as tmp:
            qfile = os.path.join(tmp, "youtube_quota_state.json")
            with patch.object(yp, "YOUTUBE_QUOTA_STATE_FILE", qfile), \
                 patch.object(yp, "YOUTUBE_DAILY_UPLOAD_CAP_CHRISTIAN", 3), \
                 patch.object(yp, "YOUTUBE_DAILY_UPLOAD_CAP_NEWS", 3), \
                 patch("long_form_scheduler.load_long_form_state", return_value={}):
                # First 2 shorts allowed
                self.assertTrue(yp.can_upload_to_youtube("christian", is_short=True)[0])
                yp.record_youtube_upload("christian")
                self.assertTrue(yp.can_upload_to_youtube("christian", is_short=True)[0])
                yp.record_youtube_upload("christian")
                # 3rd slot reserved for daily 16:9 long-form video
                self.assertFalse(yp.can_upload_to_youtube("christian", is_short=True)[0])
                self.assertTrue(yp.can_upload_to_youtube("christian", is_short=False)[0])
                yp.record_youtube_upload("christian")
                # At cap (3/3): Christian blocked, News still allowed
                self.assertFalse(yp.can_upload_to_youtube("christian", is_short=False)[0])
                self.assertTrue(yp.can_upload_to_youtube("news", is_short=True)[0])
                # 403 quotaExceeded pauses both channels until midnight PT
                yp.mark_youtube_quota_exhausted()
                self.assertTrue(yp.is_youtube_quota_exhausted())
                self.assertFalse(yp.can_upload_to_youtube("news", is_short=True)[0])

    def test_pixabay_video_dedup_hash_and_lru_rotation(self):
        import pixabay_fetcher as pf

        class _FakeResp:
            def __init__(self, status_code=200, payload=None, content=b""):
                self.status_code = status_code
                self._payload = payload or {}
                self._content = content

            def json(self):
                return self._payload

            def iter_content(self, chunk_size=1024):
                yield self._content

        with tempfile.TemporaryDirectory() as tmp:
            seen_file = os.path.join(tmp, "pixabay_seen.json")
            same_bytes = b"0" * 25000
            with patch.object(pf, "OUTPUT_DIR", tmp), \
                 patch.object(pf, "SEEN_PIXABAY_FILE", seen_file), \
                 patch.object(pf._session, "get", return_value=_FakeResp(200, content=same_bytes)):
                hit1 = {"id": 111, "duration": 10, "tags": "jesus christ", "videos": {"medium": {"url": "https://example.com/a.mp4"}}}
                hit2 = {"id": 222, "duration": 10, "tags": "jesus christ", "videos": {"medium": {"url": "https://example.com/b.mp4"}}}
                out1 = pf._download_pixabay_video_candidate(hit1, set())
                self.assertIsNotNone(out1)
                seen_after_1 = set(pf._load_seen_ids())
                # Second hit has different Pixabay ID but identical video bytes -> must be rejected
                out2 = pf._download_pixabay_video_candidate(hit2, seen_after_1)
                self.assertIsNone(out2)


if __name__ == "__main__":
    unittest.main()
