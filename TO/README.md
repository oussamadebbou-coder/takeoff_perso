# Takeoff Fraud - API – Documentation Mise à Jour

Ce README contient toutes les **dernières modifications** que nous avons intégrées ensemble :  
- Ajout de l’heuristique IA visuelle  
- Intégration OpenAI Vision (optionnelle)  
- Vérification IBAN via OpenIBAN  
- Vérification téléphone / email / immatriculation via heuristiques  
- Extension du `fraud_rules.yaml`  
- Support des campagnes : BEKO, WEBER, NATHAN, VILEDA, SPEEDY  
- Nouveau scoring fraud robuste  
- Ajout des `external_signals` enrichis  

---

## 📌 Architecture Fonctionnelle

Voici une vue d’ensemble du pipeline de détection de fraude :

![Fraud Pipeline](https://i.postimg.cc/VNj1LtYn/a7d14373-cd7a-4209-a7c5-a26807385651.png)

# 🚀 Architecture Générale

```
takeoff/
│
├── app/
│   ├── main.py
│
├── src/
│   ├── fraud/
│   │   ├── detector.py
│   │
│   ├── common/
│   │   ├── iban.py
│   │   ├── ai_heuristic.py
│   │   ├── signals.py
│
├── config/
│   ├── fraud_rules.yaml
│
└── README.md
```

---

# 🔍 Fonctionnalités

## ✔️ Extraction automatique OCR + structuration
- Nom, prénom, adresse, code postal, ville  
- Téléphone  
- Email  
- IBAN  
- Immatriculation  
- Références produits  
- Enseigne & point de vente  

## ✔️ Vérification IBAN (OpenIBAN)
```
GET https://openiban.com/validate/{iban}
```

## ✔️ Vérification IA visuelle
Basée sur :
- niveau de bruit  
- netteté  
- textures artificielles  
- contraste uniforme  
- détection “trop propre pour être vraie”  

## ✔️ Vérification email jetable
Détection :
- tempmail  
- yopmail  
- mailinator  
- guerrillamail  
- etc.  

## ✔️ Vérification téléphone
Validation format français / EU.  

## ✔️ Vérification immatriculation
Formats FR modernes & anciens :
```
AA-123-AA
1234 AB 13
```

---

# 📦 Installation

```
git clone https://github.com/laplateformeio/takeoff.git
cd takeoff
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

---

# 🔧 Configuration (.env)

```
OPENAI_API_KEY=sk-XXXX
OPENAI_VISION_MODEL=gpt-4o-mini
```

---

# ▶️ Lancer l’API

### Sans Docker
```
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### Avec Docker
```
docker build -t takeoff-fraud-api .
docker run --env-file .env -p 8000:8000 takeoff-fraud-api
```

---

# 🧪 Tester l’API

### Endpoint
```
POST /fraud_detection
```

### Champs
- file: UploadFile  
- campagne_id  
- type_document  
- participation_id  

---

# 📊 Exemple de réponse

```json
{
  "fraud_score": 0.8,
  "risk_level": "critical",
  "decision": "REJETER",
  "external_signals": {
    "iban_valid": false,
    "email_raw": "client@tempmail.fr",
    "phone_raw": "0645881233",
    "plate_raw": "FA-501-BC",
    "ai_visual_suspicion": 0.63
  }
}
```

---

# 📘 Règles fraud_rules.yaml

Exemple :

```
campagnes:
  speedy:
    score_base: 0.10
    penalites:
      iban_invalide: 0.40
      email_temporaire: 0.30
      telephone_invalide: 0.20
      immat_absente: 0.25
      suspicion_ia:
        seuil: 0.55
        ajout: 0.30
```

---

# ✨ Auteurs
---
Projet conçu par **La Plateforme_**  

Contact : 

- oussama.debbou@laplateforme.io
---
- joel.gombin@laplateforme.io
---
- hedi.zarrouck@laplateforme.io
---
