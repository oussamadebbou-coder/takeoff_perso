# Conditions pour la Vérification Humaine

Le modèle renvoie un message `HUMAN_REVIEW_REQUIRED` dans les cas suivants :

## 📋 Mode Production (sans ground truth)

En production, les règles de détection sont basées uniquement sur les valeurs extraites, sans comparaison avec un ground truth.

---

## 1. Taux de complétion insuffisant

**Condition** : Le taux de complétion des champs obligatoires est inférieur au seuil requis pour le type de document.

**Calcul** : 
- Seulement les champs marqués `required=True` dans le schéma sont comptés
- Taux = (nombre de champs obligatoires extraits) / (nombre total de champs obligatoires)

**Seuils par type de document** :

| Type de document | Seuil minimum | Champs critiques |
|-----------------|---------------|-------------------|
| **Code-barres** | 100% (1.0) | `gencode` obligatoire |
| **Facture** | 60% (0.6) | Champs obligatoires du schéma |
| **Ticket de caisse** | 60% (0.6) | Champs obligatoires du schéma |
| **Carte grise** | 70% (0.7) | `date_naissance`, `prenom`, `nom` |
| **Document IBAN** | 100% (1.0) | `iban` obligatoire |
| **Numéro de série** | 100% (1.0) | `numero_serie` obligatoire |
| **Autres** | 70% (0.7) | Champs obligatoires du schéma |

**Cas spéciaux** :
- **Codes-barres** : Si `gencode` est obligatoire et vide/null → vérification humaine immédiate
- **Factures** : Seulement les champs `required=True` comptent (ignore les champs optionnels)

**Message** :
```
"Taux de complétion insuffisant: {completion_rate}% < {min_completion}% (champs obligatoires manquants)"
```

**Exemple** :
```json
{
  "code": "HUMAN_REVIEW_REQUIRED",
  "message": "Taux de complétion insuffisant: 40% < 60% (champs obligatoires manquants)",
  "severity": "warning",
  "field": "completion_rate",
  "completion_rate": 0.40,
  "required_fields_count": 10,
  "extracted_required_count": 4,
  "missing_required_fields": ["date_achat", "montant_total", "numero_facture", "enseigne", "references", "gencode"]
}
```

---

## 2. Champs critiques manquants

**Condition** : Des champs critiques sont absents alors qu'ils sont présents dans le schéma.

**Champs critiques universels** (si présents dans le schéma) :
- `date_achat` → warning si manquant
- `montant_total` → warning si manquant
- `numero_facture` → warning si manquant (selon type de document)
- `enseigne` → warning si manquant (selon type de document)

**Message** :
```
"Champ critique manquant: {field_name}"
```

---

## 3. Incohérences logiques entre champs

**Conditions** :
- **Date dans le futur** → warning
- **Date trop ancienne** (> 5 ans) → warning
- **Montant total = 0 ou négatif** → warning
- **Montant total très élevé** (> seuil configurable, ex: 10000€) → warning optionnel
- **Code postal invalide** (format attendu non respecté) → warning
- **Téléphone invalide** (format attendu non respecté) → warning
- **Email invalide** (format) → warning

**Message** :
```
"Incohérence détectée: {description} - vérification humaine requise"
```

---

## 4. Champs de liste suspects

**Conditions** :
- **Liste vide** alors que le document semble contenir des éléments → warning
- **Liste très longue** (> seuil configurable, ex: 50 items) → warning optionnel
- **Duplications suspectes** (même valeur répétée > seuil, ex: 10 fois) → warning
- **Valeurs très courtes** (< 3 caractères) dans champs texte → warning
- **Valeurs très longues** (> 200 caractères) dans champs texte → warning

**Champs concernés** : `references`, `gencode`, et autres champs de type liste

**Message** :
```
"Champ '{field_name}' suspect: {description} - vérification humaine requise"
```

---

## 5. Format suspect pour codes-barres (gencode)

**Conditions** :
- **Longueur incorrecte** (pas dans les formats standards : 8, 12, 13, 14 chiffres) → warning
- **Contient des lettres** alors qu'attendu numérique → warning
- **Contient des caractères spéciaux** → warning
- **Format non conforme EAN/UPC** → warning

**Message** :
```
"Format de code-barres suspect: {description}"
```

---

## 6. Caractères suspects

**Conditions** :
- **Caractères non-ASCII** dans champs normalement ASCII → warning optionnel
- **Trop d'espaces consécutifs** (> 3) → warning
- **Caractères de contrôle invisibles** → warning
- **Valeurs contenant uniquement des caractères spéciaux** → warning

**Message** :
```
"Caractères suspects détectés dans '{field_name}'"
```

---

## 7. Patterns suspects

**Conditions** :
- **Valeurs identiques** pour plusieurs champs différents (ex: nom = prénom = enseigne) → warning
- **Valeurs génériques/par défaut** (ex: "TEST", "EXAMPLE", "NULL", "N/A") → warning
- **Valeurs vides mais présentes** (chaînes vides vs null) → warning
- **Valeurs qui ressemblent à des métadonnées** (ex: contient "filename", "path") → warning

**Message** :
```
"Pattern suspect détecté: {description}"
```

---

## 8. Règles spécifiques par type de champ

### `references` (produits)
- **Contient des codes-barres purs** (13 chiffres consécutifs) au lieu de noms → warning
- **Contient uniquement des chiffres** sans lettres → warning optionnel
- **Format suspect** (ex: "PRODUIT x2" mal formaté) → warning optionnel

### `gencode` (codes-barres)
- **Plusieurs codes identiques répétés** (> seuil) → warning optionnel
- **Codes avec checksum invalide** (si validation EAN possible) → warning

### `date_achat`
- **Format invalide** (pas YYYY-MM-DD) → warning
- **Date incohérente** avec le contexte (ex: facture très ancienne) → warning

### `montant_total`
- **Format invalide** (pas numérique) → warning
- **Montant avec trop de décimales** (> 2) → warning optionnel

---

## 9. Règles basées sur le type de document

- **Facture sans numéro de facture** → warning (si champ requis)
- **Facture sans date** → warning
- **Code-barres sans gencode extrait** → warning optionnel
- **Carte grise sans date_naissance** → warning (si champ requis)

---

## 10. Règles basées sur la confiance du modèle ⚠️ (Non implémenté actuellement)

**État actuel** : Cette fonctionnalité n'est **pas encore disponible** car l'API Gemini via OpenRouter ne retourne pas de scores de confiance dans la réponse.

**Concept** : Si le modèle fournissait un score de confiance pour chaque champ extrait (probabilité que l'extraction soit correcte), on pourrait utiliser ces scores pour déclencher une vérification humaine :

- **Seuil faible** : < 0.7 → vérification humaine
- **Seuil moyen** : 0.7-0.85 → warning optionnel
- **Seuil élevé** : > 0.85 → pas de vérification

**Message théorique** :
```
"Score de confiance faible: {confidence} < {threshold}"
```

**Alternatives possibles** :
1. **Heuristiques de confiance** : Calculer un score de confiance basé sur des heuristiques (longueur du champ, format, cohérence avec d'autres champs)
2. **API avec logprobs** : Certaines APIs (comme OpenAI) fournissent des `logprobs` qui peuvent être convertis en scores de confiance
3. **Modèles spécialisés** : Utiliser des modèles qui fournissent explicitement des scores de confiance

**Note** : Pour l'instant, cette règle est documentée pour référence future mais n'est pas active dans le code.

---

## 📊 Mode Évaluation (avec ground truth)

Ces règles sont utilisées uniquement lors de l'évaluation avec ground truth disponible.

### 1. Champ `references` - Campagne Vileda

**Condition** : Similarité textuelle entre **60% et 80%** entre la valeur extraite et la valeur attendue.

**Raison** : Les tickets de caisse Vileda ont souvent des noms de produits **tronqués**, ce qui peut créer une ambiguïté :
- Soit c'est le même produit avec un nom tronqué (ex: "EPONGE VILEDA" vs "EPONGE VILEDA CLASSIC")
- Soit c'est un produit différent mais avec un nom similaire

**Code** : `src/common/evaluation_metrics.py` lignes 603-661

**Message** : 
```
"Cas ambigu détecté pour references Vileda (similarité entre 60% et 80%) - possible troncature ou produit différent, vérification humaine requise"
```

---

### 2. Champs numériques (gencode, codes-barres, etc.)

**Condition** : Similarité LCS (Longest Common Subsequence) entre **40% et 80%** entre la valeur extraite et la valeur attendue.

**Raison** : Pour les codes numériques, une similarité moyenne peut indiquer :
- Une erreur de saisie dans le CSV
- Un code partiellement visible ou mal scanné
- Un code similaire mais différent

**Code** : `src/common/evaluation_metrics.py` lignes 940-962

**Message** :
```
"Cas ambigu détecté (similarité LCS entre 40% et 80%) - vérification humaine requise"
```

**Exemple** :
- Extrait : `"00020002481992"`
- Attendu : `"77924890093"`
- Similarité LCS : ~50% → Nécessite vérification humaine

---

### 3. Cas général : `correct = None`

**Condition** : Quand le champ `correct` est défini à `None` dans le résultat d'évaluation.

**Raison** : Indique qu'il est impossible de déterminer automatiquement si l'extraction est correcte ou non.

**Code** : `src/common/evaluation_metrics.py` lignes 1147-1151

---

## Format de la réponse API

Quand une vérification humaine est requise, le champ est ajouté dans `warnings` avec le code `HUMAN_REVIEW_REQUIRED` :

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

**Source** : `src/models/api_error_converter.py` lignes 65-77

---

## Notes importantes

1. **Pas d'erreur bloquante** : Les warnings de vérification humaine n'empêchent pas l'extraction de continuer. Le document reste `is_exploitable: true` et `has_errors: false`.

2. **Extractions toujours renvoyées** : **IMPORTANT** - Même avec un message de vérification humaine, l'API renvoie **TOUJOURS** les extractions (même si elles sont vides ou partielles). Les warnings sont ajoutés en plus des extractions, pas à la place.

3. **Format de réponse avec vérification humaine** :
```json
{
  "ExtractedFields": {
    "participation": {
      "participation_link_document": {
        "uuid_document": "...",
        "doc_type": "OP_INVOICE",
        "filename": "facture.pdf"
      },
      "extracted": {
        "document_type": "OP_INVOICE",
        "fields": {
          "date_achat": "2024-01-15",
          "montant_total": 150.50,
          "references": "PRODUIT A,PRODUIT B",
          "gencode": null,
          // ... autres champs extraits (même partiels)
        }
      },
      "status": {
        "is_exploitable": true,
        "has_errors": false  // False car ce sont des warnings, pas des erreurs
      },
      "errors": {
        "has_errors": false,
        "is_exploitable": true,
        "warnings": [
          {
            "code": "HUMAN_REVIEW_REQUIRED",
            "message": "Taux de complétion insuffisant: 40% < 60%",
            "severity": "warning",
            "field": "completion_rate",
            "completion_rate": 0.40,
            "missing_required_fields": ["gencode", "enseigne"]
          }
        ],
        "errors": [],
        "red_flags": []
      }
    }
  }
}
```

4. **Configuration** : Les seuils et règles sont configurables via `evaluation_config.yaml` dans la section `human_review_rules`.

5. **Priorisation** :
   - **Critique** (toujours vérifier) : champs critiques manquants, incohérences logiques majeures
   - **Important** (vérifier souvent) : formats invalides, patterns suspects
   - **Optionnel** (vérifier si activé) : longueurs suspectes, duplications excessives

---

## Configuration YAML

Exemple de configuration dans `evaluation_config.yaml` :

```yaml
human_review_rules:
  # Seuils de complétion par type de document
  completion_thresholds:
    code_barre:
      min_completion_rate: 1.0  # 100% requis
      required_fields: ["gencode"]
    
    facture:
      min_completion_rate: 0.60  # 60% des champs obligatoires
    
    ticket:
      min_completion_rate: 0.60
    
    carte_grise:
      min_completion_rate: 0.70
      required_fields: ["date_naissance", "prenom", "nom"]
    
    iban:
      min_completion_rate: 1.0
      required_fields: ["iban"]
    
    numero_serie:
      min_completion_rate: 1.0
      required_fields: ["numero_serie"]
    
    default:
      min_completion_rate: 0.70  # 70% par défaut
  
  # Seuils généraux
  general:
    max_list_length: 50
    max_duplications: 10
    min_confidence: 0.70
    max_amount: 10000
    min_field_length: 3
    max_field_length: 200
    date_max_age_years: 5
```
