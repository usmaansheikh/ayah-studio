# Ayah Studio · Complete Automated Topic-to-Short System ($0/month)

End-to-end production system for **Divine Guidance**:
- **365-Day Verified Topic Curriculum (`topics_queue.json`):** One full year of non-overlapping Quranic passages across 10 themes (*Patience, Hope, Gratitude, Mercy, Prayer, Family, Justice, Ethics, Wisdom, Reflection*).
- **Zero-Hallucination & 1:1 Audio Alignment:** Fetches verbatim Arabic (`quran-simple-enhanced`) and translations (`en.sahih` English default, `ur.jalandhry` Urdu ready) from Al Quran Cloud, stripping prepended *Bismillah* on verse 1 so on-screen text matches recitation 1:1.
- **Content-ID-Safe Audio:** Defaults to institutional verse-by-verse recitations (`Hudhaify_128kbps`, `Muhammad_Ayyoub_128kbps`, `Ayman_Sowaid_64kbps` or custom `.mp3` overrides in `custom_audio/`) paired with fresh `edge-tts` neural spoken translations (`en-GB-RyanNeural` / `ur-PK-AsadNeural`).
- **Web App + Native Android App (`APK` & Play Store `AAB`):** Interactive `9:16` Shorts Studio & 365-Topic Queue hosted on GitHub Pages (`docs/index.html`) and packaged as an Android app (`dist/ayah_studio_android.apk` + Gradle `android-app/`).

## Quick Launch (5 Minutes)

1. Push this repository to GitHub (`main` branch).
2. Enable **Settings → Pages → Deploy from branch (`main`, `/docs`)**.
3. Open **Actions → Daily Quran Topic Short → Run workflow** to render Topic `#001` immediately.
4. Install `dist/ayah_studio_android.apk` on your Android phone (or run **Actions → Build Android APK & Play Store AAB** anytime to generate fresh `.apk` and Play Store `.aab` bundles).

## Optional Zero-Cost Upgrades (Built In, Ready Anytime)

- **Switch or Expand to Urdu:** Pass `lang: ur` when triggering the workflow (or change `--lang ur` in `.github/workflows/daily_short.yml`). `NotoNastaliqUrdu` font and `ur-PK-AsadNeural` voiceover are pre-wired.
- **Telegram Daily Push ($0):** Add `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` under **Settings → Secrets and variables → Actions** to push each morning's MP4 and caption straight to Telegram.
- **Phase 2 Hands-Free YouTube Auto-Upload:** Add `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`, and `YOUTUBE_REFRESH_TOKEN` secrets, then set repository variable `ENABLE_YOUTUBE_AUTOPOST` to `true` (`YOUTUBE_PRIVACY_STATUS` defaults to `unlisted` first for safe testing, or `public`).
