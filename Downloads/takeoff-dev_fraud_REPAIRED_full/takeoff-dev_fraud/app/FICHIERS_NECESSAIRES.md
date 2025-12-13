# Fichiers nécessaires dans `app/`

## Fichiers essentiels (requis pour l'API)

1. **`__init__.py`** - Package Python
2. **`main.py`** - API FastAPI principale avec les endpoints
3. **`schemas.py`** - Schémas Pydantic pour les opérations et documents
4. **`storage.py`** - Gestion du stockage en mémoire des opérations
5. **`extractor_service.py`** - Service d'extraction qui encapsule le modèle Gemini Pro 2.5
6. **`normalization.py`** - Script de normalisation des champs extraits (civilité, pays, numéros, etc.)
7. **`models_config.yaml`** - Configuration du modèle Gemini Pro 2.5
8. **`evaluation_config.yaml`** - Configuration de l'évaluation et du contrôle qualité

## Documentation

10. **`README.md`** - Documentation principale
11. **`README_TEST.md`** - Documentation des tests
12. **`DOCUMENTATION_COMPLETE.md`** - Documentation complète et détaillée
13. **`.gitignore`** - Ignore les fichiers temporaires (results/, __pycache__/, etc.)

## Fichiers ignorés par git

- `app/results/` - Résultats de l'extraction
- `app/__pycache__/` - Cache Python
- Fichiers de test temporaires (`test_document_*.pdf`, etc.)

## Dépendances externes

Le service utilise les modules suivants du projet (doivent être présents à la racine du projet) :

- `src/models/gemini_pro_2_5.py`
- `src/common/quality_control.py`
- `src/common/evaluation_metrics.py`
- `src/models/dynamic_schema.py`
- `src/models/unified_prompt.py`
- `src/models/api_error_converter.py`
- `src/common/utils.py`
