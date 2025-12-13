# Guide de test de l'API en local

## Prérequis

1. **Variables d'environnement** :
   ```bash
   export OPENROUTER_API_KEY="votre_clé_api"
   ```

2. **Dépendances Python** :
   - `fastapi`
   - `uvicorn`
   - `requests` (pour les tests)
   - Toutes les dépendances du projet (voir `requirements.txt` si disponible)

## Lancer l'API

### Option 1 : Script Python (recommandé)
```bash
cd /Users/sarah.harouni/Desktop/Labia/takeoff
python app/run_local.py
```

L'API sera accessible sur : `http://localhost:8000`

### Option 2 : Uvicorn directement
```bash
cd /Users/sarah.harouni/Desktop/Labia/takeoff
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

## Tester l'API

### Option 1 : Script de test automatique
```bash
python app/test_api.py [chemin_vers_fichier_test.pdf]
```

Le script teste :
1. ✅ Health check (`/health`)
2. ✅ Création d'opération (`/create_operation`)
3. ✅ Extraction de document (`/create_participation`)

### Option 2 : Tests manuels avec curl

#### 1. Health Check
```bash
curl http://localhost:8000/health
```

#### 2. Créer une opération
```bash
curl -X POST http://localhost:8000/create_operation \
  -H "Content-Type: application/json" \
  -d '{
    "code": "OPTEST",
    "label": "Mon_OP_Test",
    "docs": [
      {
        "doc": "OP_INVOICE",
        "is_original": true,
        "is_cut": false,
        "is_multiple": false,
        "is_mandatory": true,
        "fields": [
          {
            "field": "OP_SERIALNUMBER",
            "type": "string",
            "is_mandatory": true,
            "constraints": [{"regex": "^[A-Z0-9-]+$"}]
          },
          {
            "field": "OP_SHOP",
            "type": "string",
            "is_mandatory": true,
            "constraints": [{"enum": ["Darty", "Boulanger", "Fnac"]}]
          }
        ]
      }
    ]
  }'
```

#### 3. Créer une participation (extraction)
```bash
curl -X POST http://localhost:8000/create_participation \
  -F "uuid_operation=<UUID_DE_L_OPERATION>" \
  -F "uuid_participant=test_participant_123" \
  -F "doc_type=OP_INVOICE" \
  -F "document=@/chemin/vers/votre/fichier.pdf"
```

### Option 3 : Interface Swagger (recommandé pour les tests interactifs)

Une fois l'API lancée, accédez à :
- **Documentation Swagger** : http://localhost:8000/docs
- **Documentation ReDoc** : http://localhost:8000/redoc

Vous pouvez tester directement les endpoints depuis l'interface web.

## Structure de réponse

### Succès
```json
{
  "ExtractedFields": {
    "participation": {
      "operation": {"code": "OPTEST"},
      "participation_link_document": {
        "uuid_document": "...",
        "doc_type": "OP_INVOICE",
        "filename": "document.pdf"
      },
      "extracted": {
        "document_type": "OP_INVOICE",
        "fields": {
          "OP_SERIALNUMBER": "ABC123",
          "OP_SHOP": "Darty",
          ...
        }
      },
      "status": {
        "is_exploitable": true,
        "has_errors": false
      }
    }
  }
}
```

### Erreur (document non exploitable)
```json
{
  "ExtractedFields": {
    "participation": {
      ...
      "status": {
        "is_exploitable": false,
        "has_errors": true
      },
      "errors": {
        "has_errors": true,
        "is_exploitable": false,
        "errors": [
          {
            "code": "DOCUMENT_NOT_EXPLOITABLE",
            "message": "Document non exploitable (échec contrôle qualité)",
            "severity": "error"
          }
        ],
        "red_flags": [...]
      }
    }
  }
}
```

## Dépannage

### Erreur : "Clé API non trouvée"
- Vérifiez que `OPENROUTER_API_KEY` est définie dans votre environnement

### Erreur : "Module not found"
- Assurez-vous d'être dans le répertoire racine du projet
- Vérifiez que tous les modules `src/` sont accessibles

### Erreur : "Config file not found"
- Vérifiez que `config/models_config.yaml` et `config/evaluation_config.yaml` existent

### L'API ne répond pas
- Vérifiez que le port 8000 n'est pas déjà utilisé
- Changez le port dans `run_local.py` si nécessaire

