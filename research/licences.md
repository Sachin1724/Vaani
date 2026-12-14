# Commercial-Use Licence Audit

Audit of model weights, code repositories, datasets, lexicons, and transliteration packages referenced in Vaani, verified against official model cards, dataset cards, `LICENSE` files, and package metadata.

## Summary Table

| Name | Licence | Commercial Use Allowed | Attribution Needed | URL | 1-Line Risk Note |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `ai4bharat/indic-conformer-600m-multilingual` | MIT | Yes | Yes (copyright + MIT notice) | https://huggingface.co/ai4bharat/indic-conformer-600m-multilingual | Permissive MIT weights; gated HF repo requires accepting access terms, and training corpora require attribution if redistributed. |
| Odia IndicConformer (`ai4bharat/indicconformer_stt_or_hybrid_ctc_rnnt_large`) | MIT | Yes | Yes (copyright + MIT notice) | https://huggingface.co/ai4bharat/indicconformer_stt_or_hybrid_ctc_rnnt_large | Permissive MIT upstream weights; gated HF repo and requires NeMo / `trust_remote_code` or ONNX export. |
| Odia IndicConformer ONNX / int8 (`sulabhkatiyar/indicconformer-120m-onnx`, `sachinmallick/openflow-odia-asr-int8`) | CC-BY-4.0 | Yes (conditions: attribution) | Yes (credit AI4Bharat, Sulabh Katiyar, Sachin Mallick) | https://huggingface.co/sachinmallick/openflow-odia-asr-int8 | Downstream ONNX/int8 exports re-tag the MIT base model under CC-BY-4.0, so shipping them requires CC-BY-4.0 attribution. |
| AI4Bharat IndicVoices (`ai4bharat/IndicVoices`) | CC-BY-4.0 | Yes (conditions: attribution) | Yes | https://huggingface.co/datasets/ai4bharat/IndicVoices | Permissive for commercial model training/redistribution with CC-BY-4.0 credit; gated HF dataset. |
| AI4Bharat Kathbath (`ai4bharat/Kathbath`) | CC-BY-4.0 (HF card metadata) / CC0-1.0 (packaging & annotations) | Yes (conditions: attribution / raw text disclaimer) | Yes (per HF `cc-by-4.0` tag; CC0 for packaging) | https://huggingface.co/datasets/ai4bharat/Kathbath | Card states AI4Bharat does not own underlying crawled IndicCorp web text; safe for training, verify before redistributing raw text. |
| Google FLEURS Odia (`google/fleurs`) | CC-BY-4.0 | Yes (conditions: attribution) | Yes | https://huggingface.co/datasets/google/fleurs | Commercial use and evaluation allowed with CC-BY-4.0 attribution. |
| OpenAI Whisper (`openai/whisper`, `openai/whisper-small`) | MIT (GitHub) / Apache-2.0 (HF `openai/whisper-small`) | Yes | Yes (copyright + licence notice) | https://github.com/openai/whisper | Both MIT and Apache-2.0 permit unrestricted commercial use; Apache-2.0 adds an explicit patent grant/retaliation clause. |
| `SYSTRAN/faster-whisper` | MIT | Yes | Yes (copyright + MIT notice) | https://github.com/SYSTRAN/faster-whisper | Fully permissive MIT inference wrapper; no commercial blockers. |
| `OpenNMT/CTranslate2` | MIT | Yes | Yes (copyright + MIT notice) | https://github.com/OpenNMT/CTranslate2 | Fully permissive MIT inference engine; check linked BLAS/CUDA/MKL runtime redistributables separately. |
| `"small-in"` Indian English fine-tune (`Sachin1724/Vaani` `whisper-small-in-ct2.zip`) | Vaani repo: MIT; weights have no separate licence file | Conditions / Legal Risk | Yes (MIT for Vaani/Whisper; CC-BY-4.0 for Svarah) | https://github.com/Sachin1724/Vaani | Fine-tuned on CC-BY-4.0 Svarah **plus** downloaded YouTube podcasts (Raj Shamani & Nikhil Kamath) without explicit podcast-owner licences. |
| Silero VAD (`snakers4/silero-vad`) | MIT | Yes | Yes (copyright + MIT notice) | https://github.com/snakers4/silero-vad | Permissive MIT with zero telemetry/keys; note other `snakers4/silero-models` repos differ, so use only `silero-vad`. |
| Chatterbox TTS (`resemble-ai/chatterbox`) | MIT | Yes | Yes (copyright + MIT notice) | https://github.com/resemble-ai/chatterbox | Permissive MIT code and weights, but repo is archived/unsupported and outputs carry Resemble AI's PerTh neural watermark. |
| OmniVoice (`k2-fsa/OmniVoice`) | Code: Apache-2.0 / Pre-trained Weights: **CC-BY-NC** (Non-Commercial) | **No** (for weights); Yes (for code only) | Yes | https://huggingface.co/k2-fsa/OmniVoice | **BLOCKS commercial use** of pre-trained weights due to CC-BY-NC (inherited from Emilia training data); cannot ship weights commercially. |
| AI4Bharat Svarah (`ai4bharat/Svarah`) | CC-BY-4.0 | Yes (conditions: attribution) | Yes | https://huggingface.co/datasets/ai4bharat/Svarah | Commercial use and fine-tuning allowed with CC-BY-4.0 attribution; gated HF dataset. |
| CMUdict (`cmusphinx/cmudict`) | BSD-2-Clause / Simplified BSD | Yes | Yes (retain CMU copyright & disclaimer) | https://github.com/cmusphinx/cmudict | Very low risk; permissive CMU BSD licence allows commercial embedding with copyright notice. |
| `aksharamukha` Python package (`virtualvinodh/aksharamukha-python`) | **GNU AGPL-3.0** (Strong Copyleft / Network Share-Alike) | **Conditions (Share-Alike)** | Yes (copyright, licence, full source disclosure) | https://github.com/virtualvinodh/aksharamukha-python | **AGPL-3.0 copyleft** forces full source disclosure under AGPL-3.0 if distributed or exposed over a network API/SaaS; replace in commercial builds. |

---

## Non-Commercial & Share-Alike Flags + Verbatim Deciding Licence Lines

### 1. Non-Commercial (Blocks Commercial Use)
* **OmniVoice pre-trained weights (`k2-fsa/OmniVoice`) — `CC-BY-NC` (weights) / `Apache-2.0` (code):**
  * Deciding quote from `https://huggingface.co/k2-fsa/OmniVoice` (`README.md`, `## License`):
    > `"Our code is released under the Apache 2.0 License. The pre-trained model is licensed under the CC-BY-NC due to constraints from its training data (e.g., Emilia)."`
  * Impact: You **cannot** use or ship the pre-trained `k2-fsa/OmniVoice` weights in any commercial product. Only the training/inference codebase (`k2-fsa/OmniVoice/LICENSE`, Apache 2.0) can be used commercially if retrained on commercially clean data.

### 2. Strong Copyleft / Network Share-Alike (Commercial Only If Open-Sourced Under Same Licence)
* **`aksharamukha` (`virtualvinodh/aksharamukha-python`) — `GNU AGPL 3.0`:**
  * Deciding quote from `https://raw.githubusercontent.com/virtualvinodh/aksharamukha-python/master/setup.py` (and PyPI `aksharamukha` 2.3 metadata):
    > `license='GNU AGPL 3.0',`
    > `'License :: OSI Approved :: GNU Affero General Public License v3',`
  * Impact: Under **AGPL-3.0**, distributing an app that links/imports `aksharamukha` OR running it on a server accessed by users over a network requires making the corresponding source code of the combined work available under AGPL-3.0. Replace with an MIT-licensed transliterator (e.g., `odiatranslit` for Odia) or custom rule tables if shipping closed-source commercial software.

### 3. Training-Data Provenance Condition (`small-in`)
* **`"small-in"` (`Sachin1724/Vaani` — `train_whisper_in.py` / `harvest_indian_conversations.py`):**
  * Creator: **Sachidananda Mallick** (`Sachin1724/Vaani`, release `v1.6.0/whisper-small-in-ct2.zip`), fine-tuned locally from `openai/whisper-small` with PEFT LoRA.
  * Repo licence (`vaani/LICENSE`):
    > `"MIT License / Copyright (c) 2026 Sachidananda Mallick / Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction..."`
  * Data provenance (`harvest_indian_conversations.py` docstring):
    > `"1. ai4bharat/Svarah (19 Indian states, speaker-disjoint 80/10/10 train/val/eval splits). 2. Indian podcast conversations (Raj Shamani's 'Figuring Out' & Nikhil Kamath 'WTF / People by WTF')..."`
  * Impact: The code and base model are MIT/Apache-2.0 and Svarah is CC-BY-4.0, but commercial distribution of weights fine-tuned on YouTube podcast audio without podcast-owner permission carries copyright/ToS uncertainty; retraining solely on `Svarah` + `IndicVoices` (both CC-BY-4.0) removes that risk.

### 4. Attribution-Required & Permissive Deciding Licence Lines
* **`ai4bharat/indic-conformer-600m-multilingual`** (`https://huggingface.co/ai4bharat/indic-conformer-600m-multilingual`):
  > `"IndicConformer is released under the MIT license."` (`license: mit`)
* **`ai4bharat/indicconformer_stt_or_hybrid_ctc_rnnt_large`** (`https://huggingface.co/ai4bharat/indicconformer_stt_or_hybrid_ctc_rnnt_large`):
  > HF card metadata: `License: mit`
* **`sulabhkatiyar/indicconformer-120m-onnx` & `sachinmallick/openflow-odia-asr-int8`** (`README.md` YAML frontmatter):
  > `license: cc-by-4.0`
* **`ai4bharat/IndicVoices`** (`https://huggingface.co/datasets/ai4bharat/IndicVoices`):
  > `"This dataset is released under the CC BY 4.0 ."`
* **`ai4bharat/Kathbath`** (`https://huggingface.co/datasets/ai4bharat/Kathbath`):
  > HF metadata: `License: cc-by-4.0`; card text: `"We do not own any of the raw text used in creating this dataset. The text data comes from the IndicCorp dataset which is a crawl of publicly available websites. ... We license the actual packaging of all this data under the Creative Commons CC0 license (“no rights reserved”)."`
* **`google/fleurs`** (`https://huggingface.co/datasets/google/fleurs/raw/main/README.md`):
  > `license: - cc-by-4.0` and `"All datasets are licensed under the [Creative Commons license (CC-BY)](https://creativecommons.org/licenses/)."`
* **`ai4bharat/Svarah`** (`https://huggingface.co/datasets/ai4bharat/Svarah`):
  > `"This dataset is released under the CC BY 4.0 ."`
* **`openai/whisper`** (`https://raw.githubusercontent.com/openai/whisper/main/LICENSE`) & **`openai/whisper-small`** (`https://huggingface.co/openai/whisper-small/raw/main/README.md`):
  > MIT `LICENSE`: `"Permission is hereby granted, free of charge, ... to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software"` (HF `whisper-small` YAML: `license: apache-2.0`)
* **`SYSTRAN/faster-whisper`** & **`OpenNMT/CTranslate2`** (`LICENSE` in each GitHub repo):
  > `"MIT License"` — `"to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software"`
* **`snakers4/silero-vad`** (`https://raw.githubusercontent.com/snakers4/silero-vad/master/LICENSE`):
  > `"MIT License / Copyright (c) 2020-present Silero Team"` — unrestricted commercial use with notice retention.
* **`resemble-ai/chatterbox`** (`https://raw.githubusercontent.com/resemble-ai/chatterbox/master/LICENSE` & `README.md`):
  > `"MIT License / Copyright (c) 2025 Resemble AI"` and `"The code stays public as an archive under the MIT license"` (HF YAML: `license: mit`).
* **`cmusphinx/cmudict`** (`https://raw.githubusercontent.com/cmusphinx/cmudict/master/LICENSE`):
  > `"Copyright (C) 1993-2015 Carnegie Mellon University. All rights reserved. Redistribution and use in source and binary forms, with or without modification, are permitted provided that the following conditions are met..."`
