# Documentation Complète - API Pipeline d'Extraction de Documents

## 📋 Table des matières

1. [Vue d'ensemble](#vue-densemble)
2. [Architecture générale](#architecture-générale)
3. [Fichiers et leurs rôles](#fichiers-et-leurs-rôles)
4. [Flux de données détaillé](#flux-de-données-détaillé)
5. [Système de schémas dynamiques](#système-de-schémas-dynamiques)
6. [Gestion des erreurs](#gestion-des-erreurs)
7. [Dépendances et modules externes](#dépendances-et-modules-externes)
8. [Exemples d'utilisation](#exemples-dutilisation)

---

## Vue d'ensemble

Cette API permet d'extraire des données structurées depuis des documents (PDF, images) en utilisant le modèle **Gemini Pro 2.5** via OpenRouter. L'architecture est conçue pour être **flexible** et **dynamique** : les schémas d'extraction sont générés à la volée selon les besoins de chaque opération, sans avoir besoin de modifier le code.

### Caractéristiques principales

- ✅ **Schémas dynamiques** : Génération automatique de schémas Pydantic basés sur les définitions de l'API
- ✅ **Prompt unifié** : Un seul prompt générique, adapté dynamiquement selon les champs à extraire
- ✅ **Contrôle qualité** : Vérification automatique de la qualité des documents avant extraction
- ✅ **Gestion d'erreurs complète** : Conversion des erreurs du modèle en format API standardisé
- ✅ **Pas de dépendance à une campagne** : Le modèle fonctionne avec n'importe quelle structure de champs

---

## Architecture générale

```
┌─────────────────────────────────────────────────────────────┐
│                    CLIENT (Frontend/API)                     │
└───────────────────────┬─────────────────────────────────────┘
                        │
                        │ HTTP POST /create_participation
                        │ (file, uuid_operation, doc_type, ...)
                        ▼
┌─────────────────────────────────────────────────────────────┐
│                    app/main.py                               │
│  - FastAPI Application                                       │
│  - Endpoints: /create_operation, /create_participation      │
│  - Validation des requêtes                                   │
└───────────────────────┬─────────────────────────────────────┘
                        │
                        │ Récupère DocDef depuis storage
                        ▼
┌─────────────────────────────────────────────────────────────┐
│                    app/storage.py                            │
│  - Stockage en mémoire des opérations                       │
│  - Mapping CODE → UUID                                       │
└───────────────────────┬─────────────────────────────────────┘
                        │
                        │ DocDef (définition des champs)
                        ▼
┌─────────────────────────────────────────────────────────────┐
│                    app/extractor_service.py                 │
│  - ExtractorService (singleton)                              │
│  - Orchestration du processus d'extraction                  │
└───────────────────────┬─────────────────────────────────────┘
                        │
        ┌───────────────┼───────────────┐
        │               │               │
        ▼               ▼               ▼
┌──────────────┐ ┌──────────────┐ ┌──────────────┐
│ Quality      │ │ Dynamic      │ │ Unified      │
│ Controller   │ │ Schema       │ │ Prompt       │
│              │ │ Generator    │ │ Builder      │
└──────┬───────┘ └──────┬───────┘ └──────┬───────┘
       │                │                 │
       │                │                 │
       └────────────┬───┴─────────────────┘
                    │
                    ▼
┌─────────────────────────────────────────────────────────────┐
│              src/models/gemini_pro_2_5.py                    │
│  - GeminiPro25Extractor                                      │
│  - Appel au modèle via OpenRouter                            │
│  - Parsing de la réponse JSON                                │
└───────────────────────┬─────────────────────────────────────┘
                        │
                        │ DocumentEvaluation
                        ▼
┌─────────────────────────────────────────────────────────────┐
│              src/models/api_error_converter.py              │
│  - Conversion des erreurs en format API                     │
│  - Formatage de la réponse finale                           │
└───────────────────────┬─────────────────────────────────────┘
                        │
                        │ Réponse JSON formatée
                        ▼
┌─────────────────────────────────────────────────────────────┐
│                    CLIENT (réponse)                          │
│  {                                                           │
│    "ExtractedFields": {                                     │
│      "participation": {                                     │
│        "extracted": {...},                                  │
│        "status": {...},                                     │
│        "errors": {...}                                      │
│      }                                                      │
│    }                                                        │
│  }                                                          │
└─────────────────────────────────────────────────────────────┘
```

---

## Fichiers et leurs rôles

### 1. `app/main.py` - Point d'entrée FastAPI

**Rôle** : Définit les endpoints de l'API et orchestre les appels aux services.

**Fonctions principales** :

#### `create_operation(op: CreateOperationIn)`
- **But** : Créer une nouvelle opération avec sa définition de documents
- **Entrée** : `CreateOperationIn` contenant :
  - `code` : Code unique de l'opération
  - `label` : Libellé de l'opération
  - `docs` : Liste de `DocDef` (définitions de documents)
- **Sortie** : `CreateOperationOut` avec `uuid_operation`
- **Stockage** : Sauvegarde dans `app/storage.py` (mémoire)

#### `create_participation(...)`
- **But** : Extraire les données d'un document uploadé
- **Paramètres** :
  - `uuid_operation` : UUID de l'opération (Form)
  - `uuid_participant` : UUID du participant (Form)
  - `doc_type` : Type de document (ex: "OP_INVOICE") (Form)
  - `document` : Fichier uploadé (PDF, PNG, JPG) (File)
  - `enable_normalization` : Activer la normalisation des champs (bool, défaut: True) (Form)
- **Processus** :
  1. Vérifie que l'opération existe
  2. Récupère le `DocDef` correspondant au `doc_type`
  3. Appelle `ExtractorService.extract_from_upload()`
  4. Formate la réponse avec les informations de l'opération
- **Gestion d'erreurs** : Capture les exceptions et retourne HTTP 500 avec message

**Dépendances** :
- `app.schemas` : Schémas Pydantic
- `app.storage` : Stockage des opérations
- `app.extractor_service` : Service d'extraction

---

### 2. `app/schemas.py` - Schémas Pydantic pour l'API

**Rôle** : Définit les structures de données utilisées par l'API.

**Classes principales** :

#### `FieldDef`
```python
class FieldDef(BaseModel):
    field: str                    # Nom du champ (ex: "OP_SERIALNUMBER")
    type: Literal[...]             # Type: "string", "number", "date", etc.
    is_mandatory: bool = False    # Champ obligatoire ou non
    constraints: Optional[List[Constraint]] = None  # Contraintes (regex, enum)
```

**Types supportés** :
- `string`, `number`, `integer`, `date`, `email`, `name`, `boolean`, `object`, `array`

#### `DocDef`
```python
class DocDef(BaseModel):
    doc: str                       # Type de document (ex: "OP_INVOICE")
    is_original: bool              # Document original ou copie
    is_cut: bool                   # Document découpé
    is_multiple: bool              # Plusieurs documents dans le fichier
    is_mandatory: bool             # Document obligatoire
    fields: List[FieldDef]         # Liste des champs à extraire
```

#### `CreateOperationIn` / `CreateOperationOut`
- Structures pour créer et retourner des opérations

**Utilisation** : Ces schémas sont utilisés pour :
1. Valider les requêtes entrantes (FastAPI)
2. Générer les schémas dynamiques d'extraction
3. Structurer les réponses API

---

### 3. `app/storage.py` - Stockage en mémoire

**Rôle** : Gestion simple du stockage des opérations en mémoire (dictionnaires Python).

**Variables globales** :
- `OPERATIONS: Dict[str, Any]` : `{uuid_operation: {uuid, payload, created_at}}`
- `CODE_TO_UUID: Dict[str, str]` : `{code: uuid_operation}` (index pour recherche rapide)

**Fonction** :
```python
def save_operation(uuid_op: str, payload: dict) -> None:
    """Sauvegarde une opération avec timestamp"""
```

**Note** : Ce stockage est **volatile** (perdu au redémarrage). Pour la production, il faudrait utiliser une base de données (PostgreSQL, MongoDB, etc.).

---

### 4. `app/normalization.py` - Script de normalisation

**Rôle** : Normalise les valeurs extraites pour standardiser les formats (civilités, pays, numéros, etc.).

**Fonctions principales** :

#### `normalize_civilite(value)`
- **But** : Convertit les abréviations de civilité en formes complètes
- **Exemples** :
  - `"M."` → `"Monsieur"`
  - `"Mme"` → `"Madame"`
  - `"Mlle"` → `"Mademoiselle"`

#### `normalize_country(value)`
- **But** : Normalise les noms de pays (anglais → français, codes ISO → noms)
- **Exemples** :
  - `"United Kingdom"` → `"Royaume-Uni"`
  - `"FR"` → `"France"`

#### `normalize_text(text)`
- **But** : Normalise un texte (accents, casse, espaces)
- **Utilisation** : Principalement pour comparaison, pas pour l'extraction finale

#### `normalize_numeric_string(value)`
- **But** : Enlève les zéros de tête des numéros
- **Exemple** : `"00123"` → `"123"`

#### `normalize_extracted_fields(extracted_fields, field_definitions)`
- **But** : Normalise tous les champs extraits selon leur type
- **Paramètres** :
  - `extracted_fields` : Dictionnaire des champs extraits
  - `field_definitions` : Liste optionnelle de définitions de champs (pour connaître les types)
- **Retourne** : Dictionnaire avec les champs normalisés

**Normalisations appliquées** :
- **Civilité** : Abréviations → formes complètes
- **Pays** : Codes/noms anglais → noms français
- **Numéros** : Suppression des zéros de tête
- **Adresses** : Normalisation des abréviations
- **Villes/Enseignes** : Nettoyage (trim) mais conservation de la casse

**Utilisation** : Cette normalisation est optionnelle et peut être activée/désactivée via le paramètre `enable_normalization` dans l'API.

---

### 5. `app/extractor_service.py` - Service d'extraction (CŒUR DU SYSTÈME)

**Rôle** : Orchestre tout le processus d'extraction, du fichier uploadé à la réponse formatée.

#### Classe `ExtractorService`

**Initialisation (`__init__`)** :
```python
def __init__(
    self, 
    config_dir: str = "config", 
    output_dir: str = "app/results",
    enable_normalization: bool = True
):
```

**Paramètres** :
- `enable_normalization` : Si `True`, normalise les champs extraits (civilité, pays, etc.) après extraction

**Processus d'initialisation** :
1. Charge les configurations YAML :
   - `config/models_config.yaml` : Configuration du modèle Gemini
   - `config/evaluation_config.yaml` : Configuration de l'évaluation
2. Initialise `QualityController` :
   - Vérifie la qualité technique des images (résolution, netteté, taille)
   - Désactive le check LLM pour l'API (`use_llm_check=False`)
3. Initialise `MetricsEvaluator` :
   - Sans schéma fixe (`schema_class=None`) car les schémas sont dynamiques
4. Initialise `GeminiPro25Extractor` :
   - Passe les contrôleurs et configurations
   - Prêt à extraire avec n'importe quel schéma

**Méthode principale : `extract_from_upload()`**

C'est la méthode clé qui fait tout le travail. Voici le processus détaillé :

```python
async def extract_from_upload(
    self,
    file: UploadFile,              # Fichier uploadé
    doc_def: DocDef,                # Définition du document (champs à extraire)
    uuid_operation: str,            # UUID de l'opération
    uuid_participant: str,          # UUID du participant
    doc_type: str                   # Type de document
) -> Dict[str, Any]:
```

**Étape 1 : Préparation du fichier**
```python
# Sauvegarde temporaire du fichier
temp_file_path = Path(temp_file.name)

# Encodage en base64
if is_pdf:
    images_b64 = encode_file_to_base64(temp_file_path, is_pdf=True, dpi=300)
else:
    images_b64 = [encode_image_to_base64(temp_file_path)]
```

**Étape 2 : Contrôle qualité**
```python
# Pour chaque image base64
for img_b64 in images_b64:
    check = self.quality_controller.check_image_quality_from_base64(
        img_b64, 
        file.filename
    )
    if check.exploitable:
        exploitable_base64.append(img_b64)
```

**Critères de contrôle qualité** :
- Résolution minimale (200x200 pixels)
- Score de netteté (minimum 21.0)
- Taille de fichier raisonnable
- Format valide

**Si aucune image exploitable** :
```python
doc_eval.exploitable = False
doc_eval.red_flag = True
doc_eval.erreurs.append("Document non exploitable (échec contrôle qualité)")
# Retour immédiat avec erreur formatée
```

**Étape 3 : Création du schéma dynamique**
```python
# Créer un schéma Pydantic dynamique depuis DocDef
schema_class = create_schema_from_doc_def(doc_def)
# Exemple: Si doc_def.doc = "OP_INVOICE" et fields = [OP_SERIALNUMBER, OP_SHOP]
# → Crée une classe "OP_INVOICEExtraction" avec ces champs
```

**Étape 4 : Construction du prompt**
```python
fields_to_extract = [field.field for field in doc_def.fields]
prompt = self.extractor.build_extraction_prompt(
    fields_to_extract=fields_to_extract,
    doc_type=doc_type,
    num_pages=len(exploitable_base64)
)
```

Le prompt est généré par `src/models/unified_prompt.py` qui :
- Utilise un template générique (`config/models_config.yaml`)
- Ajoute dynamiquement les instructions pour les champs à extraire
- Adapte selon le type de document

**Étape 5 : Appel au modèle**
```python
response = self.extractor.call_model(prompt, exploitable_base64)
# Appel à OpenRouter API avec Gemini Pro 2.5
```

**Étape 6 : Parsing de la réponse**
```python
extracted_obj = self.extractor.parse_response(
    response, 
    schema_class=schema_class
)
# Parse le JSON retourné par le modèle
# Valide avec le schéma Pydantic dynamique
# Gère les erreurs de parsing
```

**Étape 7 : Conversion en dict**
```python
extracted_fields = extracted_obj.model_dump(exclude_none=False)
# Convertit l'objet Pydantic en dictionnaire Python
```

**Étape 7b : Normalisation (optionnelle)**
```python
if self.enable_normalization:
    extracted_fields = normalize_extracted_fields(
        extracted_fields,
        field_definitions=field_definitions
    )
# Normalise les champs selon leur type (civilité, pays, numéros, etc.)
```

**Étape 8 : Formatage de la réponse API**
```python
return format_api_response_with_errors(
    extracted_fields=extracted_fields,
    doc_eval=doc_eval,              # Contient les résultats du contrôle qualité
    doc_type=doc_type,
    uuid_document=uuid_document,
    filename=file.filename
)
```

**Singleton** :
```python
_extractor_service: Optional[ExtractorService] = None

def get_extractor_service() -> ExtractorService:
    """Récupère ou crée l'instance (singleton)"""
    global _extractor_service
    if _extractor_service is None:
        _extractor_service = ExtractorService()
    return _extractor_service
```

Cela garantit qu'une seule instance est créée et réutilisée pour toutes les requêtes.

---

### 5. `app/run_local.py` - Script de lancement local

**Rôle** : Lance l'API FastAPI en local avec uvicorn.

**Fonctionnalités** :
- Charge les variables d'environnement depuis `.env`
- Ajoute le répertoire racine au path Python
- Lance uvicorn avec rechargement automatique (`reload=True`)

**Utilisation** :
```bash
python app/run_local.py
```

L'API sera accessible sur :
- URL : `http://localhost:8000`
- Documentation : `http://localhost:8000/docs`

---

### 6. Scripts de test

#### `app/test_api.py`
Tests de base de l'API :
- Création d'opération
- Extraction avec document minimal

#### `app/test_3_cas_reel.py`
Tests complets avec documents réels :
- **Test 1** : Extraction réussie (document valide)
- **Test 2** : Contrôle qualité échoué (document invalide)
- **Test 3** : Vérification humaine requise (document ambigu)

---

## Flux de données détaillé

### Exemple complet : Extraction d'une facture

**1. Client envoie une requête** :
```http
POST /create_participation
Content-Type: multipart/form-data

uuid_operation: "abc123..."
uuid_participant: "participant456"
doc_type: "OP_INVOICE"
document: [fichier PDF]
```

**2. `main.py` reçoit la requête** :
```python
# Validation FastAPI automatique
# Récupération de l'opération depuis storage
operation = OPERATIONS[uuid_operation]["payload"]

# Recherche du DocDef correspondant
for doc in operation["docs"]:
    if doc["doc"] == "OP_INVOICE":
        doc_def = DocDef(**doc)
        break
```

**3. `extractor_service.py` prend le relais** :
```python
# Étape 1: Encodage
images_b64 = encode_file_to_base64("facture.pdf", is_pdf=True)
# → ["data:image/png;base64,iVBORw0KG...", ...]

# Étape 2: Contrôle qualité
for img_b64 in images_b64:
    check = quality_controller.check_image_quality_from_base64(img_b64)
    # → ImageQualityCheck(exploitable=True, resolution=(2480, 3508), ...)

# Étape 3: Schéma dynamique
schema_class = create_schema_from_doc_def(doc_def)
# → Classe "OP_INVOICEExtraction" avec champs: OP_SERIALNUMBER, OP_SHOP, OP_DATE

# Étape 4: Prompt
prompt = build_unified_prompt(
    fields_to_extract=["OP_SERIALNUMBER", "OP_SHOP", "OP_DATE"],
    doc_type="OP_INVOICE",
    num_pages=1
)
# → "Extrais les champs suivants depuis ce document de type facture: ..."

# Étape 5: Appel modèle
response = extractor.call_model(prompt, exploitable_base64)
# → Appel OpenRouter API
# → Retourne JSON: {"OP_SERIALNUMBER": "020050201", "OP_SHOP": "OKAIDI+", ...}

# Étape 6: Parsing
extracted_obj = extractor.parse_response(response, schema_class=schema_class)
# → Objet Pydantic validé

# Étape 7: Conversion
extracted_fields = extracted_obj.model_dump()
# → {"OP_SERIALNUMBER": "020050201", "OP_SHOP": "OKAIDI+", "OP_DATE": "2025-06-17"}
```

**4. Formatage de la réponse** :
```python
# api_error_converter.py formate la réponse
response = {
    "ExtractedFields": {
        "participation": {
            "participation_link_document": {
                "uuid_document": "doc123...",
                "doc_type": "OP_INVOICE",
                "filename": "facture.pdf"
            },
            "extracted": {
                "document_type": "OP_INVOICE",
                "fields": {
                    "OP_SERIALNUMBER": "020050201",
                    "OP_SHOP": "OKAIDI+",
                    "OP_DATE": "2025-06-17"
                }
            },
            "status": {
                "is_exploitable": True,
                "has_errors": False
            }
        }
    }
}
```

**5. Client reçoit la réponse** :
```json
{
  "ExtractedFields": {
    "participation": {
      "operation": {"code": "OPTEST"},
      "extracted": {
        "fields": {
          "OP_SERIALNUMBER": "020050201",
          "OP_SHOP": "OKAIDI+",
          "OP_DATE": "2025-06-17"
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

---

## Système de schémas dynamiques

### Pourquoi des schémas dynamiques ?

**Problème** : Dans l'ancienne version, chaque campagne avait son propre schéma Pydantic fixe (`BekoDocumentExtraction`, `NathanDocumentExtraction`, etc.). Cela nécessitait de modifier le code à chaque nouvelle campagne.

**Solution** : Génération automatique de schémas à partir des `FieldDef` de l'API.

### Fonctionnement

**1. Définition dans l'API** :
```json
{
  "doc": "OP_INVOICE",
  "fields": [
    {"field": "OP_SERIALNUMBER", "type": "string", "is_mandatory": true},
    {"field": "OP_SHOP", "type": "string", "is_mandatory": true},
    {"field": "OP_DATE", "type": "date", "is_mandatory": false}
  ]
}
```

**2. Conversion en schéma Pydantic** (`src/models/dynamic_schema.py`) :
```python
def create_dynamic_schema(fields: List[FieldDef], schema_name: str):
    field_definitions = {}
    
    for field_def in fields:
        # Mapping type API → type Python
        if field_def.type == "string":
            python_type = Optional[str]
        elif field_def.type == "number":
            python_type = Optional[float]
        # ...
        
        field_definitions[field_def.field] = (
            python_type,
            Field(default=None, description=f"Champ {field_def.field}")
        )
    
    # Création dynamique de la classe
    DynamicModel = create_model(schema_name, __base__=BaseModel, **field_definitions)
    return DynamicModel
```

**3. Utilisation** :
```python
# Schéma créé dynamiquement
schema_class = create_schema_from_doc_def(doc_def)
# → Classe "OP_INVOICEExtraction" avec 3 champs

# Utilisation normale
extracted_obj = schema_class(**json_data)
# Validation Pydantic automatique
```

### Avantages

- ✅ **Flexibilité** : Pas besoin de modifier le code pour de nouveaux champs
- ✅ **Cohérence** : Les schémas correspondent exactement aux définitions de l'API
- ✅ **Validation** : Validation Pydantic automatique des types
- ✅ **Documentation** : Les schémas sont auto-documentés

---

## Gestion des erreurs

### Types d'erreurs gérées

#### 1. Contrôle qualité échoué

**Détection** : `QualityController.check_image_quality_from_base64()`

**Critères de rejet** :
- Résolution < 200x200 pixels
- Score de netteté < 21.0
- Taille de fichier trop petite/grande
- Format invalide

**Format de l'erreur** :
```json
{
  "ExtractedFields": {
    "participation": {
      "status": {
        "is_exploitable": false,
        "has_errors": true
      },
      "errors": {
        "red_flags": [
          {
            "category": "qualite_technique",
            "message": "Résolution insuffisante: 1x1 < (200, 200), Image floue: score netteté 0.0 < 21.0",
            "severity": "error"
          }
        ],
        "errors": [
          {
            "code": "DOCUMENT_NOT_EXPLOITABLE",
            "message": "Contrôle qualité échoué: ...",
            "severity": "error"
          }
        ],
        "quality_check": {
          "passed": false,
          "red_flag": true,
          "categorie": "qualite_technique",
          "commentaire": "..."
        }
      }
    }
  }
}
```

#### 2. Erreur d'extraction

**Causes possibles** :
- Erreur de l'API OpenRouter
- Timeout
- Réponse invalide du modèle
- Erreur de parsing JSON

**Format** :
```json
{
  "errors": [
    {
      "code": "EXTRACTION_ERROR",
      "message": "Erreur lors de l'extraction: ...",
      "severity": "error"
    }
  ]
}
```

#### 3. Vérification humaine requise

**Détection** : Via `champs_evalues` dans `DocumentEvaluation` (si évaluation disponible)

**Cas typiques** :
- Champ ambigu (similarité entre 60% et 80%)
- Document partiel
- Valeurs manquantes suspectes

**Format** :
```json
{
  "warnings": [
    {
      "code": "HUMAN_REVIEW_REQUIRED",
      "message": "Champ 'references' nécessite une vérification humaine",
      "severity": "warning",
      "field": "references",
      "extracted_value": "...",
      "expected_value": "..."
    }
  ]
}
```

### Conversion des erreurs (`src/models/api_error_converter.py`)

**Fonction principale** :
```python
def convert_model_errors_to_api_format(
    doc_eval: DocumentEvaluation,
    include_details: bool = True
) -> Dict[str, Any]:
```

**Processus** :
1. Vérifie `doc_eval.exploitable` → Si `False`, ajoute erreur `DOCUMENT_NOT_EXPLOITABLE`
2. Vérifie `doc_eval.qualite_check.red_flag` → Ajoute red flag avec catégorie et message
3. Parcourt `doc_eval.champs_evalues` → Détecte `needs_human_review` → Ajoute warning
4. Parcourt `doc_eval.erreurs` → Catégorise (validation, red flag, warning)
5. Formate tout en structure API standardisée

---

## Dépendances et modules externes

### Modules du projet utilisés

#### `src/models/gemini_pro_2_5.py`
- **Classe** : `GeminiPro25Extractor`
- **Rôle** : Appel au modèle Gemini Pro 2.5 via OpenRouter
- **Méthodes utilisées** :
  - `call_model(prompt, images_b64)` : Appel API
  - `parse_response(response, schema_class)` : Parsing JSON
  - `build_extraction_prompt(...)` : Construction du prompt

#### `src/common/quality_control.py`
- **Classe** : `QualityController`
- **Rôle** : Vérification de la qualité technique des images
- **Méthode utilisée** :
  - `check_image_quality_from_base64(img_b64, filename)`

#### `src/models/dynamic_schema.py`
- **Fonction** : `create_schema_from_doc_def(doc_def)`
- **Rôle** : Génération de schémas Pydantic dynamiques

#### `src/models/unified_prompt.py`
- **Fonction** : `build_unified_prompt(fields_to_extract, doc_type, num_pages)`
- **Rôle** : Construction du prompt unifié

#### `src/models/api_error_converter.py`
- **Fonction** : `format_api_response_with_errors(...)`
- **Rôle** : Formatage de la réponse API avec gestion d'erreurs

#### `src/common/utils.py`
- **Fonctions** :
  - `encode_file_to_base64(file_path, is_pdf, dpi)` : Encodage PDF → images base64
  - `encode_image_to_base64(image_path)` : Encodage image → base64
  - `load_yaml_config(path)` : Chargement des configs YAML

### Fichiers de configuration

#### `config/models_config.yaml`
```yaml
gemini_pro_2_5:
  model_id: "google/gemini-pro-2.0"
  api_key_env: "GEMINI_API_KEY"
  prompt_unified: "..."  # Template du prompt unifié
```

#### `config/evaluation_config.yaml`
```yaml
quality_control:
  min_resolution: [200, 200]
  min_sharpness_score: 21.0
  # ...
```

### Variables d'environnement

#### `.env` (à la racine du projet)
```env
GEMINI_API_KEY=votre_clé_api_openrouter
```

---

## Exemples d'utilisation

### Exemple 1 : Créer une opération

```python
import requests

# Créer une opération
response = requests.post(
    "http://localhost:8000/create_operation",
    json={
        "code": "OPTEST",
        "label": "Test Extraction",
        "docs": [
            {
                "doc": "OP_INVOICE",
                "is_original": True,
                "is_cut": False,
                "is_multiple": False,
                "is_mandatory": True,
                "fields": [
                    {
                        "field": "OP_SERIALNUMBER",
                        "type": "string",
                        "is_mandatory": True
                    },
                    {
                        "field": "OP_SHOP",
                        "type": "string",
                        "is_mandatory": True
                    },
                    {
                        "field": "OP_DATE",
                        "type": "date",
                        "is_mandatory": False
                    }
                ]
            }
        ]
    }
)

uuid_operation = response.json()["uuid_operation"]
print(f"Opération créée: {uuid_operation}")
```

### Exemple 2 : Extraire des données

```python
import requests

# Extraire depuis un document (avec normalisation activée par défaut)
with open("facture.pdf", "rb") as f:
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

result = response.json()
print(result["ExtractedFields"]["participation"]["extracted"]["fields"])
# → {"OP_SERIALNUMBER": "020050201", "OP_SHOP": "OKAIDI+", "OP_DATE": "2025-06-17"}
```

### Exemple 2b : Extraire sans normalisation

```python
# Si vous voulez les valeurs brutes sans normalisation
with open("facture.pdf", "rb") as f:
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

### Exemple 3 : Gérer les erreurs

```python
result = response.json()
status = result["ExtractedFields"]["participation"]["status"]

if not status["is_exploitable"]:
    errors = result["ExtractedFields"]["participation"]["errors"]
    
    # Vérifier les red flags
    if errors.get("red_flags"):
        for red_flag in errors["red_flags"]:
            print(f"❌ {red_flag['category']}: {red_flag['message']}")
    
    # Vérifier les warnings (vérification humaine)
    if errors.get("warnings"):
        for warning in errors["warnings"]:
            if warning["code"] == "HUMAN_REVIEW_REQUIRED":
                print(f"⚠️  {warning['field']}: {warning['message']}")
```

---

## Points importants à retenir

### ✅ Ce qui fonctionne bien

1. **Flexibilité** : Les schémas sont générés dynamiquement, pas besoin de modifier le code
2. **Contrôle qualité** : Rejet automatique des documents de mauvaise qualité
3. **Gestion d'erreurs** : Messages clairs et structurés pour tous les cas
4. **Pas de dépendance campagne** : Le modèle fonctionne avec n'importe quelle structure

### ⚠️ Points d'attention

1. **Stockage volatile** : `app/storage.py` stocke en mémoire → Perdu au redémarrage
   - **Solution production** : Utiliser une base de données (PostgreSQL, MongoDB)

2. **Pas d'évaluation en production** : `champs_evalues` est vide car pas de `ground_truth`
   - Les warnings de vérification humaine ne sont détectés que si évaluation disponible

3. **Coûts API** : Chaque appel à OpenRouter coûte de l'argent
   - Surveiller les quotas et coûts

4. **Performance** : Le contrôle qualité et l'extraction peuvent prendre 10-15 secondes
   - Pour production, envisager un système asynchrone (tâches en arrière-plan)

### 🔧 Améliorations possibles

1. **Cache des schémas** : Mettre en cache les schémas générés pour éviter de les recréer
2. **Batch processing** : Traiter plusieurs documents en parallèle
3. **Webhooks** : Notifier le client quand l'extraction est terminée (pour traitement asynchrone)
4. **Métriques** : Ajouter des métriques de performance (temps, coûts, taux de succès)

---

## Conclusion

Cette architecture permet d'extraire des données structurées depuis des documents de manière **flexible** et **dynamique**, sans avoir besoin de modifier le code pour chaque nouvelle campagne ou structure de champs. Le système gère automatiquement le contrôle qualité, la génération de schémas, et la conversion des erreurs en format API standardisé.

Pour toute question ou clarification, se référer aux commentaires dans le code ou à cette documentation.

