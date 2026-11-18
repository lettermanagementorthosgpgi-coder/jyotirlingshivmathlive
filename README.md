# Jyotirling Shivmath — YouTube Shorts Creator

यह repository अब MP4 + timestamped transcript से YouTube Shorts बनाने के लिए उपयोग होगी। पुराने Live Scheduler की scheduled workflow इस repository में नहीं चलेगी। Shorts के लिए Cloudflare, OpenAI और Gemini की मौजूदा AI integrations रखी गई हैं। अलग Daily Thumbnail System इस repository/workflow से प्रभावित नहीं होगा।

## रोज़ की प्रक्रिया — GitHub Releases

### 1. इस repository में नया Release बनाइए
1. Repository खोलें: https://github.com/lettermanagementorthosgpgi-coder/jyotirlingshivmathlive
2. **Releases → Draft a new release** चुनें।
3. हर दिन अलग tag दें, उदाहरण: `shorts-2026-11-18`।
4. Release title में तारीख/व्याख्यान लिख सकते हैं।

### 2. दो फाइलें Release में जोड़ें
- एक मूल वीडियो: `source.mp4` (या कोई भी नाम, लेकिन केवल एक MP4)
- एक timestamp वाला transcript: `.sbv`, `.srt` या `.vtt`

दोनों फाइलें **Attach binaries** क्षेत्र में डालें। Transcript में timestamps होने चाहिए। एक Release में ठीक एक MP4 और ठीक एक transcript रखें।

### 3. Release प्रकाशित करें
**Publish release** दबाते ही GitHub Actions अपने-आप Shorts बनाना शुरू कर देगा। GitHub Desktop, Git LFS या repository में बड़ी MP4 commit करने की जरूरत नहीं है।

### 4. तैयार Shorts प्राप्त करें
Repository में **Actions → Jyotirling Shivmath YouTube Shorts Creator** खोलें। सफल run के अंदर `youtube-shorts-<run number>` artifact ZIP मिलेगा। उसमें प्रत्येक Short की MP4, SRT subtitles और `metadata.json` रहेगा।

## दोबारा चलाना
यदि उसी Release से फिर Shorts बनाने हों:
1. **Actions → Jyotirling Shivmath YouTube Shorts Creator → Run workflow** खोलें।
2. Release का tag भरें, जैसे `shorts-2026-11-18`।
3. Shorts की संख्या और अवधि चुनकर workflow चलाएँ।

## AI व्यवस्था
मौजूदा तीन AI providers का fallback क्रम रखा गया है:
1. Cloudflare — `@cf/openai/gpt-oss-120b`
2. OpenAI — `gpt-4o-mini`
3. Gemini — `gemini-2.5-flash`

Repository के Actions secrets में पहले से उपलब्ध `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`, `OPENAI_API_KEY` और `GEMINI_API_KEY` उपयोग होंगे। नई API key जोड़ने की जरूरत नहीं, यदि ये secrets पहले से configured हैं।

## वीडियो और Transcript के नियम
- Release में एक ही MP4 और एक ही timestamped SBV/SRT/VTT रखें।
- अधिकतम 10 Shorts; प्रत्येक 5–60 सेकंड के बीच।
- चुने गए Shorts के subtitles मूल transcript से बनेंगे; transcript के शब्द AI से दोबारा नहीं लिखवाए जाते।
- वीडियो 9:16 format में blurred background के साथ render होगा।
- GitHub Release assets repository की सामान्य Git files/Git LFS से अलग रहते हैं। बड़ी video को source code में commit नहीं किया जाता।

## ध्यान दें
यह workflow केवल Release assets से Shorts बनाएगा। यह YouTube पर वीडियो upload/publish नहीं करेगा और न ही पुराने Live broadcasts या thumbnail workflow को चलाएगा।
