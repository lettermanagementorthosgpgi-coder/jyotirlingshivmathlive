# Jyotirling Shivmath — YouTube Shorts Creator

यह repository MP4 वीडियो और timestamped Shorts manifest से अधिकतम 10 YouTube Shorts बनाती है। YouTube से वीडियो डाउनलोड करने, Cookies, Deno या yt-dlp की जरूरत नहीं है।

## प्रक्रिया — GitHub Releases

### 1. Release में दो फाइलें रखें
Repository खोलें: https://github.com/lettermanagementorthosgpgi-coder/jyotirlingshivmathlive

**Releases → Draft a new release** चुनें। हर वीडियो के लिए अलग tag रखें, उदाहरण: `shorts-2026-11-19`।

Release के **Attach binaries** क्षेत्र में ये दोनों फाइलें जोड़ें:
- `source.mp4` — आपकी पूरी रिकॉर्डिंग
- `shorts_manifest.json` — 10 Shorts के timestamps, title, description और subtitles वाली JSON फाइल

ध्यान दें: `shorts_manifest.json` में `shorts` नाम की list होनी चाहिए। हर entry में `start_seconds`, `end_seconds`, `title`, `description` और clip-relative `subtitles` list होनी चाहिए। Subtitle entries में `start_seconds`, `end_seconds` और `text` आवश्यक हैं।

### 2. Release प्रकाशित करें
**Publish release** दबाएँ। इसके बाद:

1. **Actions → Jyotirling Shivmath YouTube Shorts Creator** खोलें।
2. **Run workflow** दबाएँ।
3. Release tag भरें, जैसे `shorts-2026-11-19`।
4. **Run workflow** दबाएँ।

Workflow उसी Release से `source.mp4` और `shorts_manifest.json` डाउनलोड करेगा। कोई YouTube URL या cookie secret नहीं चाहिए।

### 3. तैयार Shorts प्राप्त करें
सफल run खोलें। **Artifacts** में `youtube-shorts-<run number>` ZIP मिलेगा। इसमें प्रत्येक Short की MP4, SRT subtitles और `metadata.json` होंगे।

## वीडियो नियम
- हर Release में ठीक एक `source.mp4` और एक `shorts_manifest.json) रखें।
- अधिकतम 10 Shorts; हर Short 5–60 सेकंड का हो।
- Video timestamps मूल MP4 के समय के अनुसार हों।
- Subtitle timestamps प्रत्येक clip के शुरू होने से relative (0 से शुरू) हों।
- Hindi subtitles मूल manifest से लिए जाते हैं; processing के दौरान AI उन्हें दोबारा नहीं लिखता।
- FFmpeg vertical 9:16 output बनाता है और blurred background लगाता है।
- GitHub Release assets उपयोग करें; बड़ी MP4 को repository source files में commit न करें।

## महत्वपूर्ण
यह workflow Shorts तैयार करके ZIP artifact देता है। यह Shorts को YouTube पर upload या publish नहीं करता।
