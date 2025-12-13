
---

# TakeOff Fraud Detection 

## 📌 Overview
This repository implements a **complete fraud‑detection pipeline** for TakeOff, integrating:

- 📄 **LLM extraction** (Gemini Pro 2.5 via OpenRouter)  
- 🧠 **Fraud heuristic engine**  
- 🔍 **SIRET validation** (external API + normalization)  
- 🔐 **IBAN validation** (OpenIBAN API)  
- 📡 **Phone / Email / Plaque validation**  
- 🧬 **SynthID detection (mock)** for AI‑generated invoices  
- 🔁 **Quasi‑duplicate detection** (in‑memory index)  
- 🧰 **Quality control + metrics**  
- 🧾 **Legacy routes** (create_operation, create_participation, create_feedback)  
- 🔌 **Unified prompt architecture**  
- 🗂️ Full FastAPI application with Docker support  

---

## 🏗️ Architecture

```
takeoff-dev_fraud/
│
├── app/
│   └── main.py                    # FastAPI app + fraud detection route
│
├── src/
│   ├── common/
│   │   ├── utils.py               # YAML loader + helpers
│   │   ├── iban.py                # IBAN validation via OpenIBAN
│   │   ├── contact_checks.py      # Phone/email/plaque validation
│   │   ├── siret.py               # SIRET validator + normalization
│   │   ├── synthid_service.py     # SynthID mock detector
│   │   ├── duplicate_detector.py  # Quasi duplicate engine (in‑memory)
│   │   ├── quality_control.py     # QC module
│   │   ├── evaluation_metrics.py  # Metrics/Confusion matrix
│   │
│   ├── fraud/
│   │   ├── detector.py            # Heuristic rules
│   │   └── schemas.py             # FraudResult Pydantic models
│   │
│   └── models/
│       ├── unified_prompt.py      # Unified prompt builder
│       └── gemini_pro_2_5.py      # LLM extraction module
│
├── config/
│   ├── models_config.yaml         # Models + unified prompt + fields
│   ├── fraud_rules.yaml           # Fraud heuristic weights
│   ├── synthid_config.yaml        # SynthID mock config
│   └── evaluation_config.yaml     # QC & metrics
│
├── uploads/                       # Temporary documents
├── results/                       # QC + extraction logs
├── Dockerfile
├── requirements.txt
└── README.md (this file)
```
## 📌 Architecture Fonctionnelle

Vue d’ensemble du pipeline de détection de fraude :

![Fraud Pipeline](https://i.postimg.cc/VNj1LtYn/a7d14373-cd7a-4209-a7c5-a26807385651.png)


## 🔧 Major Features Added

### 1. ✅ **LLM Extraction Re-enabled**
The function:

```
process_uploaded_document_to_doc_eval()
```

now **actually calls the extractor**:

```python
extraction = extractor.extract_from_single_image(...)
```

This provides:
- extracted fields
- IBAN / SIRET / phone / email validation
- better fraud scoring

---

### 2. 🏛️ **SIRET Validation Added**
Located in:

```
src/common/siret.py
```

Includes:
- format sanity check  
- Luhn checksum  
- normalisation  
- external API verification (INSEE, entreprise.data.gouv.fr)

Fraud route now returns:

```json
"siret_raw": "...",
"siret_present": true,
"siret_valid": true,
"siret_normalized": "..."
```

---

### 3. 🧬 **SynthID Mock Integration**
Since Google SynthID does not exist in open API form,
we created a **pluggable mock**:

```
src/common/synthid_service.py
```

Returns:

```json
"synthid_supported": true,
"synthid_flag": false,
"synthid_score": 0
```

You can later plug a real API.

---

### 4. 🔁 **Quasi‑duplicate Detector**
New module:

```
src/common/duplicate_detector.py
```

On each `/fraud_detection` call we compute:

- **duplicate_score**
- **duplicate_document_id**
- **duplicate_participation_id**
- **duplicate_campaign_id**

Stored **in memory**, will be moved to database later.

---

### 5. 📦 **Improved Unified Prompt System**

Centralized in:

```
src/models/unified_prompt.py
```

It builds a single robust prompt including:

- fields to extract  
- SIRET hints  
- multi‑document support  
- strict JSON output  

---

### 6. 🚀 FastAPI Improvements
Added:

- `/operations` → list all created operations  
- Full fraud route  
- Error handling  
- Logging  

---

## 🐳 Run With Docker

### Build

```bash
docker build -t takeoff-fraud .
```

### Run

```bash
docker run -p 8000:8000 --env-file .env takeoff-fraud-api
```

Docs :  
👉 http://localhost:8000/docs

---

## ▶️ Run Without Docker

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

---

## 🧪 Testing

### Fraud detection

```
POST /fraud_detection
```

Form-data:

- `file`: invoice.jpg
- `type_document`: facture
- `campagne_id`: speedy
- `participation_id`: string

---

## 📝 Changelog Summary

### Added
- SIRET validation + normalization
- SynthID mock
- Duplicate detector
- Unified prompt system
- Full LLM extraction restore
- External signals enrichment
- Logging improvements

### Fixed
- Missing variables (`external_signals`, `saved_path`, etc.)
- Extraction returning `None`
- Pydantic partial objects
- Fraud pipeline consistency

---

---

### ✨ Auteurs
---
Projet conçu par **La Plateforme_**  

Contact : 

- oussama.debbou@laplateforme.io
---
- joel.gombin@laplateforme.io
---
- hedi.zarrouck@laplateforme.io
---
