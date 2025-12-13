# API Pipeline - Extraction de Documents

Ce dossier contient la pipeline API pour l'extraction de documents avec Gemini Pro 2.5.

> 📚 **Pour une documentation complète et détaillée**, voir [`DOCUMENTATION_COMPLETE.md`](./DOCUMENTATION_COMPLETE.md)

## Structure

### Fichiers essentiels

- **`__init__.py`** : Package Python
- **`main.py`** : Point d'entrée FastAPI avec les endpoints
- **`schemas.py`** : Schémas Pydantic pour les opérations et documents
- **`storage.py`** : Stockage en mémoire des opérations
- **`extractor_service.py`** : Service d'extraction qui encapsule le modèle Gemini Pro 2.5
- **`normalization.py`** : Script de normalisation des champs extraits (civilité, pays, numéros, etc.)

## Installation

```bash
# Installer les dépendances
pip install fastapi uvicorn python-dotenv pydantic
```

## Configuration

1. Créer un fichier `.env` à la racine du projet avec :
```env
GEMINI_API_KEY=votre_clé_api
```

2. S'assurer que les fichiers de configuration sont présents :
- `config/models_config.yaml`
- `config/evaluation_config.yaml`

## Utilisation

### Lancer l'API localement

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

L'API sera accessible sur `http://localhost:8000`

### Endpoints

- `GET /health` : Vérification de santé
- `POST /create_operation` : Créer une nouvelle opération
- `POST /create_participation` : Extraire les données d'un document

### Normalisation des champs

La normalisation est **activée par défaut** et peut être contrôlée via le paramètre `enable_normalization` :

```python
# Avec normalisation (par défaut)
response = requests.post(
    "http://localhost:8000/create_participation",
    files={"document": f},
    data={
        "uuid_operation": uuid_operation,
        "uuid_participant": "participant123",
        "doc_type": "OP_INVOICE",
        "enable_normalization": True  # Optionnel, True par défaut
    }
)

# Sans normalisation (valeurs brutes)
response = requests.post(
    "http://localhost:8000/create_participation",
    files={"document": f},
    data={
        "uuid_operation": uuid_operation,
        "uuid_participant": "participant123",
        "doc_type": "OP_INVOICE",
        "enable_normalization": False  # Désactiver la normalisation
    }
)
```

**Normalisations appliquées** :
- ✅ **Civilité** : `"M."` → `"Monsieur"`, `"Mme"` → `"Madame"`
- ✅ **Pays** : `"United Kingdom"` → `"Royaume-Uni"`, `"FR"` → `"France"`
- ✅ **Numéros** : Suppression des zéros de tête (`"00123"` → `"123"`)
- ✅ **Adresses** : Normalisation des abréviations
- ✅ **Villes/Enseignes** : Nettoyage (trim) mais conservation de la casse

### Tests

Les scripts de test peuvent être créés selon les besoins. Voir `README_TEST.md` pour des exemples.

## Dépendances du projet

Le service utilise les modules suivants :

- `src.models.gemini_pro_2_5` : Extracteur Gemini Pro 2.5
- `src.common.quality_control` : Contrôleur de qualité
- `src.common.evaluation_metrics` : Évaluateur de métriques
- `src.models.dynamic_schema` : Génération de schémas dynamiques
- `src.models.unified_prompt` : Prompt unifié
- `src.models.api_error_converter` : Conversion des erreurs en format API
- `src.common.utils` : Utilitaires (encodage images, etc.)

## Gestion des erreurs

Le service gère automatiquement :

- ✅ **Contrôle qualité échoué** : Messages détaillés avec catégorie et raison
- ✅ **Vérification humaine requise** : Warnings avec champ concerné et raison
- ✅ **Erreurs d'extraction** : Conversion en format API approprié
- ✅ **Erreurs de validation** : Messages d'erreur clairs

## Format de réponse

La réponse API suit le format :

```json
{
  "ExtractedFields": {
    "participation": {
      "participation_link_document": {
        "uuid_document": "...",
        "doc_type": "...",
        "filename": "..."
      },
      "extracted": {
        "document_type": "...",
        "fields": {...}
      },
      "status": {
        "is_exploitable": true,
        "has_errors": false
      },
      "errors": {
        "is_exploitable": true,
        "has_errors": false,
        "errors": [],
        "warnings": [],
        "red_flags": [],
        "quality_check": {...}
      }
    }
  }
}
```

## Notes

- Les fichiers temporaires et résultats sont ignorés par git (voir `.gitignore`)
- Le service utilise un singleton pour l'instance d'extraction
- Les schémas sont générés dynamiquement à partir des `FieldDef` de l'opération
- La normalisation est optionnelle et peut être activée/désactivée par requête
