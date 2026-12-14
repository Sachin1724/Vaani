# Romanized Hindi (Hinglish) & Roman Odia Usage Research

This document accompanies [roman_spellings.tsv](roman_spellings.tsv) and summarizes how speakers actually type Hindi (Hinglish) and Odia in Roman letters across WhatsApp/chat, social forums, and YouTube subtitles/comments, along with source URLs by group and key points where sources disagree.

---

## 1. Sources by Group

### A. Hindi (Hinglish) — Academic Corpora, Lexicons & Normalization Benchmarks
* **Google Dakshina Dataset** (Wikipedia-derived native-script vocabulary + multi-annotator Romanization lexicons & full-sentence parallel data):
  * GitHub repository: https://github.com/google-research-datasets/dakshina
  * LREC 2020 paper: https://aclanthology.org/2020.lrec-1.294/ (arXiv: https://arxiv.org/abs/2007.01176)
* **AI4Bharat Aksharantar & IndicXlit** (26M transliteration pairs across 21 Indic languages including Hindi `hin` and Odia `ori`, mined from Wikipedia/Samanantar + human annotations):
  * GitHub repository: https://github.com/AI4Bharat/IndicXlit
  * EMNLP 2023 Findings paper: https://aclanthology.org/2023.findings-emnlp.4/ (arXiv: https://arxiv.org/abs/2205.03018)
* **hinglishNorm** (Hindi-English code-mixed text normalization corpus mapping raw noisy chat/social media spellings like `kese`, `bohot`, `nhi` to normalized targets):
  * GitHub repository: https://github.com/piyushmakhija5/hinglishNorm
  * Paper: https://arxiv.org/abs/2010.08974
* **PHINC & LinCE** (Social-media Hinglish code-mixed MT / LID / NER corpora documenting vowel stretching, shorthand, and orthographic ambiguity):
  * PHINC (ACL Anthology): https://aclanthology.org/2020.wnut-1.36/ (search/indexed via ACL Anthology)
  * LinCE benchmark paper: https://arxiv.org/abs/2005.04322

### B. Hindi (Hinglish) — Chat, Stopword & YouTube Subtitle Usage
* **HinglishNLP (`stop_hinglish` lexicon)** (Attested social/chat variant clusters: `accha`/`acha`/`achcha`, `ap`/`aap`, `bahut`/`bht`/`bohot`, `chahiye`/`chaiye`/`chhaiye`, `kyu`/`kyuki`/`kyun`/`kyunki`, `rha`/`raha`, `mjhe`/`mujhe`, `nhi`/`nahi`/`nahin`/`nai`):
  * GitHub repository: https://github.com/TrigonaMinima/HinglishNLP
  * Raw stopword/variant asset: https://raw.githubusercontent.com/TrigonaMinima/HinglishNLP/master/data/assets/stop_hinglish
* **Hinglish-Text-Normalizer & Word-Frequency / Phrase Lists** (Common conversational verbs, pronouns, postpositions, fillers, and YouTube caption styling):
  * GitHub normalizer: https://github.com/Tihsrah/Hinglish-Text-Normalizer
  * Common Hinglish chat & subtitle guides: https://www.hinglish-vinglish.com/ , https://www.indilingo.ai/ , https://www.1000mostcommonwords.com/

### C. Odia (Roman Odia) — Chat, Forums, YouTube Comments & Transliteration Tools
* **AI4Bharat Aksharantar / IndicXlit (`ori` / Odia)** (Roman-to-Odia & Odia-to-Roman transliteration pairs):
  * GitHub repository: https://github.com/AI4Bharat/IndicXlit
* **`odiatranslit`** (Formal Odia Romanization schemes: ISO 15919, Hunterian, ITRANS, PRAHARAJA — baseline contrast against informal chat typing):
  * GitHub repository: https://github.com/srinibashsamal/odiatranslit
  * PyPI package: https://pypi.org/project/odiatranslit/
* **OdiaLingua** (Conversational Odia AI/chat project):
  * GitHub repository: https://github.com/HimanshuMohanty-Git24/OdiaLingua
* **Colloquial Roman Odia Chat, YouTube Comments/Lyrics & Community Discussions**:
  * Reddit r/Odisha conversational threads (`mu`/`mun`, `tame`/`tume`, `kemiti achha`, `kan`, `bhala`): https://www.reddit.com/r/Odisha/
  * Indilingo Odia core vocabulary & cognates: https://www.indilingo.ai/
  * EasyNepaliTyping / SpeakFluentli / Smule Odia Romanized song & phrase usage (`mote`/`mate`, `janichi`, `achhi`, `bhala`): https://www.indilingo.ai/ , https://www.youtube.com/

---

## 2. Where Sources Disagree

### 1. Formal / Wikipedia Transliteration vs. Real Chat & YouTube Typing
* **Dakshina** (sampled from Wikipedia) and formal rule-based transliterators (**ITRANS**, **ISO 15919**, **PRAHARAJA** in `odiatranslit`) preserve etymological vowels, aspirates, and schwas: e.g., `bahut`, `kyonki` / `kyunki`, `kaise`, `nahin`, `kaṇa` (`କଣ`), `keũṭhi` (`କେଉଁଠି`), `āśibā`.
* Real chat (**HinglishNLP**, **hinglishNorm**, **r/Odisha**) and **YouTube Shorts/auto-captions** aggressively compress vowels and drop silent/weak consonants: `kese`, `bohot` / `bht`, `nhi` / `nai`, `kyuki`, `h` (for `hai`), `k` (for `kya` or `ke`), `kan` / `kn` (for `କଣ`), `kemti` / `kmti` (for `କେମିତି`), `kouthi` / `kothi` (for `କେଉଁଠି`), `khila` (for `କହିଲା`).

### 2. Hindi Homograph & Phonetic Collisions (`main`/`mein`, `hai`/`hain`, `aur`/`or`, `toh`/`to`)
* **मैं (*I*) vs. में (*in*):** Aksharantar and grammar-conscious guides keep `main` (*I*) vs. `mein` (*in*). In real chat and YouTube captions, both collapse heavily into `main`, `mein`, or `me` (colliding with English `"me"` and `"main"`).
* **है (*is*) vs. हैं (*are*):** Standard guides distinguish `hai` vs. `hain`, whereas YouTube auto-captions and casual texters routinely write `hai` (or `he` / `h`) for both singular and plural.
* **बहुत (*very*):** Formal sources write `bahut`; spoken North/West Indian chat overwhelmingly writes `bohot` or `bhot` / `bht` (reflecting casual schwa rounding).
* **कैसे (*how*) & क्योंकि (*because*):** Formal/lexicon sources prefer `kaise` and `kyunki` / `kyonki`; fast chat/YouTube subtitles frequently shift diphthong *ai* -> `e` (`kese`, `jese`, `ese`, `wese`) and drop the medial nasal (`kyuki`, `kyoki`).
* **और (*and*) & तो (*so/then*):** Chat/captions often shorten `aur` -> `or` and `toh` -> `to` or `tho`, creating direct homograph collisions with English `"or"`, `"to"`, and slang `"tho"`.
* **वह (*that/he/she*) & फ़/ज़/ड़:** Sources split between `w` and `v` (`woh`/`wo` vs. `voh`/`vo`), `z` vs. `j` (`zyada` vs. `jyada`, `zaroor` vs. `jaroor`), `ph` vs. `f` (`phir` vs. `fir`), and `d` vs. `r` (`bada` vs. `bara`, `thoda` vs. `thora`).

### 3. Odia Aspiration, Sibilant & Inherent-Schwa Disagreements
* **`ch` (`ଚ`) vs. `chh` (`ଛ`):** Formal transliteration and careful typists strictly separate `ch` vs. `chh` (`ଅଛି` = `achhi`, `ହେଇଛି` = `heichhi`, `କିଛି` = `kichhi`). Casual chatters and YouTube commenters frequently drop the second `h` to save keystrokes (`achi`, `heichi`, `kichi`, `karuchi`, `jaichi`, `asichi`), even though `ch` vs. `chh` is phonemic in Odia.
* **Word-final inherent `a` (`ଅ`):** Odia preserves word-final short `a` in formal speech/orthography (`କଣ` = `kana`, `ଭଲ` = `bhala`, `ସତ` = `sata`, `କଥା` = `katha`, `ଘର` = `ghara`, `ଦିନ` = `dina`). In fast Roman chat, speakers frequently drop the final `-a` (`kan`, `bhal`, `kharab`/`kharap`, `ghr`, `mor`), matching Hindi-style schwa deletion or SMS brevity.
* **Labial `b` (`ବ`) / `bh` (`ଭ`) vs. `v`:** Formal Odia and native chatters almost always write `b` for `ବ` and `bh` for `ଭ` (`bapa`, `bhala`, `bhabuchi`), avoiding `v` (unlike Hindi/North Indian transliteration where `v` and `w` alternate). However, some informal chatters influenced by Hindi/English write `vala` for `bhala` or `vabuchi` for `bhabuchi`.
* **Sibilants (`ଶ`/`ଷ`/`ସ`):** Standard ITRANS/ISO distinguishes `ś`, `ṣ`, `s`, whereas spoken Odia merges them toward `s` (though chat writers sometimes write `sh` for `ଶ`/`ଷ` under Hindi/English influence: `khusi` vs. `khushi`, `suna` vs. `shuna`, `soiba` vs. `shoiba`, `odisa` vs. `odisha`).

### 4. Regional & Cross-Linguistic Variation in Odia Chat
* **Coastal/Standard Odia vs. Bengali-influenced `o` rounding:** Standard Odia is `bhala` (`ଭଲ`), `bada` (`ବଡ଼`), `sata` (`ସତ`), `nija` (`ନିଜ`). Border/coastal speakers exposed to Bengali media occasionally type `bhalo`, `bado`, `achho`, `bosiba`, which purist Odia forums explicitly reject as non-standard.
* **Formal `tume` (`ତୁମେ`) vs. Colloquial `tame` (`ତମେ`):** Textbooks and formal guides list `tume` as the standard second-person pronoun; Reddit (`r/Odisha`) and casual chat threads heavily favor `tame` (and SMS `tme`).
* **Objective `mote` (`ମୋତେ`) vs. `mate` (`ମତେ`) and Western Odia forms:** Standard prose uses `mote` / `tote`, while spoken/lyric/YouTube usage strongly prefers `mate` / `tate`. Similarly, standard `gote` (`ଗୋଟେ`, one) competes with Western/Sambalpuri `guta` / `gute`, and `mu` (`ମୁଁ`) alternates with nasalized `mun` / `muin`.

### 5. YouTube Auto-Captions vs. Manual Creator Subtitles
* **Auto-captions (ASR/YouTube/CapCut)** often mis-segment or Anglicize high-frequency particles (`hai` -> `hi`, `ki` -> `key`, `aur` -> `or`, `mein` -> `main`), whereas **manual Shorts/Reels captions** intentionally abbreviate to fit mobile frames (`nhi`, `bht`, `h`, `k`, `mtlb`, `kmti`, `kn`).
