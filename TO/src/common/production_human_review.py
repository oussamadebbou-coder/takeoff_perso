"""
Détection de cas nécessitant une vérification humaine en production (sans ground truth)
"""

import re
import logging
from typing import Dict, Any, List, Optional
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)


def detect_human_review_required(
    extracted_fields: Dict[str, Any],
    doc_type: str,
    field_definitions: List[Any],  # List[FieldDef] depuis doc_def.fields
    config: Dict
) -> List[Dict[str, Any]]:
    """
    Détecte les cas nécessitant une vérification humaine en production
    
    Args:
        extracted_fields: Champs extraits (dict)
        doc_type: Type de document
        field_definitions: Liste des FieldDef (avec .field, .type, .required)
        config: Configuration depuis evaluation_config.yaml
        
    Returns:
        Liste de warnings avec code HUMAN_REVIEW_REQUIRED
    """
    warnings = []
    
    # Récupérer la configuration des règles
    review_rules = config.get('human_review_rules', {})
    completion_config = review_rules.get('completion_thresholds', {})
    general_config = review_rules.get('general', {})
    
    # 1. Vérifier le taux de complétion
    completion_warning = check_completion_rate(
        extracted_fields, doc_type, field_definitions, completion_config
    )
    if completion_warning:
        warnings.append(completion_warning)
    
    # 2. Vérifier les champs critiques manquants
    critical_warnings = check_critical_fields_missing(
        extracted_fields, field_definitions
    )
    warnings.extend(critical_warnings)
    
    # 3. Vérifier les incohérences logiques
    inconsistency_warnings = check_logical_inconsistencies(
        extracted_fields, general_config
    )
    warnings.extend(inconsistency_warnings)
    
    # 4. Vérifier les champs de liste suspects
    list_warnings = check_suspicious_list_fields(
        extracted_fields, field_definitions, general_config
    )
    warnings.extend(list_warnings)
    
    # 5. Vérifier le format des codes-barres
    gencode_warnings = check_gencode_format(extracted_fields)
    warnings.extend(gencode_warnings)
    
    # 6. Vérifier les patterns suspects
    pattern_warnings = check_suspicious_patterns(extracted_fields, field_definitions)
    warnings.extend(pattern_warnings)
    
    # 7. Vérifier spécifiquement les champs prioritaires (gencode, references, numero_serie)
    priority_warnings = check_priority_fields(extracted_fields, field_definitions)
    warnings.extend(priority_warnings)
    
    return warnings


def check_completion_rate(
    extracted_fields: Dict[str, Any],
    doc_type: str,
    field_definitions: List[Any],
    completion_config: Dict
) -> Optional[Dict[str, Any]]:
    """Vérifie le taux de complétion des champs obligatoires"""
    
    # Récupérer les champs obligatoires
    required_fields = [f for f in field_definitions if getattr(f, 'required', False)]
    
    if not required_fields:
        return None  # Pas de champs obligatoires
    
    # Vérifier si des champs spécifiques sont définis pour ce type de document
    doc_type_lower = doc_type.lower().replace('_', '').replace('-', '')
    doc_type_config = None
    
    # Essayer de trouver la config pour ce type de document
    for key in completion_config.keys():
        if key.lower().replace('_', '').replace('-', '') == doc_type_lower:
            doc_type_config = completion_config[key]
            break
    
    # Si pas trouvé, utiliser 'default'
    if not doc_type_config:
        doc_type_config = completion_config.get('default', {})
    
    # Cas spécial : codes-barres
    if doc_type_lower in ['codebarre', 'code-barre', 'code_barre'] or any(
        getattr(f, 'field', '') == 'gencode' for f in required_fields
    ):
        gencode_value = extracted_fields.get('gencode')
        if not gencode_value or (isinstance(gencode_value, str) and not gencode_value.strip()):
            return {
                'code': 'HUMAN_REVIEW_REQUIRED',
                'message': 'Aucun code-barre extrait - vérification humaine requise',
                'severity': 'warning',
                'field': 'gencode'
            }
    
    # Si des champs spécifiques sont définis dans la config, les utiliser
    if doc_type_config.get('required_fields'):
        required_field_names = doc_type_config['required_fields']
        required_fields = [f for f in field_definitions if getattr(f, 'field', '') in required_field_names]
    
    # Calculer le taux de complétion
    extracted_required = [
        f for f in required_fields 
        if extracted_fields.get(getattr(f, 'field', '')) is not None 
        and extracted_fields.get(getattr(f, 'field', '')) != ""
        and extracted_fields.get(getattr(f, 'field', '')) != []
    ]
    
    completion_rate = len(extracted_required) / len(required_fields) if required_fields else 1.0
    
    # Récupérer le seuil
    min_completion = doc_type_config.get('min_completion_rate', 0.70)
    
    # Vérifier le seuil
    if completion_rate < min_completion:
        missing_fields = [
            getattr(f, 'field', '') for f in required_fields 
            if f not in extracted_required
        ]
        return {
            'code': 'HUMAN_REVIEW_REQUIRED',
            'message': f'Taux de complétion insuffisant: {completion_rate:.0%} < {min_completion:.0%} (champs obligatoires manquants)',
            'severity': 'warning',
            'field': 'completion_rate',
            'completion_rate': completion_rate,
            'required_fields_count': len(required_fields),
            'extracted_required_count': len(extracted_required),
            'missing_required_fields': missing_fields
        }
    
    return None


def check_critical_fields_missing(
    extracted_fields: Dict[str, Any],
    field_definitions: List[Any]
) -> List[Dict[str, Any]]:
    """Vérifie si des champs critiques sont manquants"""
    warnings = []
    
    # Champs critiques généraux
    critical_fields = ['date_achat', 'montant_total', 'numero_facture', 'enseigne']
    
    # Champs critiques prioritaires (les plus importants)
    priority_critical_fields = ['gencode', 'references', 'numero_serie']
    
    # Vérifier d'abord les champs prioritaires
    for field_def in field_definitions:
        field_name = getattr(field_def, 'field', '')
        if field_name in priority_critical_fields:
            value = extracted_fields.get(field_name)
            if value is None or value == "" or value == []:
                warnings.append({
                    'code': 'HUMAN_REVIEW_REQUIRED',
                    'message': f'⚠️ CHAMP PRIORITAIRE MANQUANT: {field_name} - vérification humaine requise',
                    'severity': 'warning',
                    'field': field_name,
                    'priority': 'high'
                })
    
    # Vérifier les autres champs critiques
    for field_def in field_definitions:
        field_name = getattr(field_def, 'field', '')
        if field_name in critical_fields:
            value = extracted_fields.get(field_name)
            if value is None or value == "" or value == []:
                warnings.append({
                    'code': 'HUMAN_REVIEW_REQUIRED',
                    'message': f'Champ critique manquant: {field_name}',
                    'severity': 'warning',
                    'field': field_name
                })
    
    return warnings


def check_logical_inconsistencies(
    extracted_fields: Dict[str, Any],
    general_config: Dict
) -> List[Dict[str, Any]]:
    """Vérifie les incohérences logiques"""
    warnings = []
    
    # Date dans le futur
    date_achat = extracted_fields.get('date_achat')
    if date_achat:
        try:
            if isinstance(date_achat, str):
                date_obj = datetime.strptime(date_achat, '%Y-%m-%d')
                if date_obj > datetime.now():
                    warnings.append({
                        'code': 'HUMAN_REVIEW_REQUIRED',
                        'message': 'Date dans le futur - vérification humaine requise',
                        'severity': 'warning',
                        'field': 'date_achat'
                    })
                # Date trop ancienne (> 5 ans)
                max_age_years = general_config.get('date_max_age_years', 5)
                if date_obj < datetime.now() - timedelta(days=max_age_years * 365):
                    warnings.append({
                        'code': 'HUMAN_REVIEW_REQUIRED',
                        'message': f'Date trop ancienne (> {max_age_years} ans) - vérification humaine requise',
                        'severity': 'warning',
                        'field': 'date_achat'
                    })
        except (ValueError, TypeError):
            pass
    
    # Montant total = 0 ou négatif
    montant_total = extracted_fields.get('montant_total')
    if montant_total is not None:
        try:
            montant = float(montant_total)
            if montant <= 0:
                warnings.append({
                    'code': 'HUMAN_REVIEW_REQUIRED',
                    'message': 'Montant total invalide (≤ 0) - vérification humaine requise',
                    'severity': 'warning',
                    'field': 'montant_total'
                })
            # Montant très élevé
            max_amount = general_config.get('max_amount', 10000)
            if montant > max_amount:
                warnings.append({
                    'code': 'HUMAN_REVIEW_REQUIRED',
                    'message': f'Montant total très élevé (> {max_amount}€) - vérification humaine requise',
                    'severity': 'warning',
                    'field': 'montant_total'
                })
        except (ValueError, TypeError):
            pass
    
    # Note: Vérifications de format pour code_postal, telephone et email retirées
    # car elles ne sont pas essentielles et peuvent être traitées par la suite
    
    return warnings


def check_suspicious_list_fields(
    extracted_fields: Dict[str, Any],
    field_definitions: List[Any],
    general_config: Dict
) -> List[Dict[str, Any]]:
    """Vérifie les champs de liste suspects"""
    warnings = []
    
    list_fields = ['references', 'gencode']
    max_list_length = general_config.get('max_list_length', 50)
    max_duplications = general_config.get('max_duplications', 10)
    min_field_length = general_config.get('min_field_length', 3)
    max_field_length = general_config.get('max_field_length', 200)
    
    for field_name in list_fields:
        value = extracted_fields.get(field_name)
        if value is None:
            continue
        
        # Parser en liste si c'est une string
        if isinstance(value, str):
            value_list = [v.strip() for v in value.split(',') if v.strip()]
        elif isinstance(value, list):
            value_list = value
        else:
            continue
        
        # Liste très longue
        if len(value_list) > max_list_length:
            warnings.append({
                'code': 'HUMAN_REVIEW_REQUIRED',
                'message': f'Liste très longue ({len(value_list)} items > {max_list_length}) - vérification humaine requise',
                'severity': 'warning',
                'field': field_name
            })
        
        # Duplications suspectes
        from collections import Counter
        counts = Counter(value_list)
        max_count = max(counts.values()) if counts else 0
        if max_count > max_duplications:
            warnings.append({
                'code': 'HUMAN_REVIEW_REQUIRED',
                'message': f'Duplications suspectes (même valeur répétée {max_count} fois) - vérification humaine requise',
                'severity': 'warning',
                'field': field_name
            })
        
        # Valeurs très courtes ou très longues
        for item in value_list:
            if isinstance(item, str):
                if len(item) < min_field_length:
                    warnings.append({
                        'code': 'HUMAN_REVIEW_REQUIRED',
                        'message': f'Valeur très courte dans {field_name} (< {min_field_length} caractères) - vérification humaine requise',
                        'severity': 'warning',
                        'field': field_name
                    })
                if len(item) > max_field_length:
                    warnings.append({
                        'code': 'HUMAN_REVIEW_REQUIRED',
                        'message': f'Valeur très longue dans {field_name} (> {max_field_length} caractères) - vérification humaine requise',
                        'severity': 'warning',
                        'field': field_name
                    })
    
    return warnings


def check_gencode_format(extracted_fields: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Vérifie le format des codes-barres"""
    warnings = []
    
    gencode = extracted_fields.get('gencode')
    if not gencode:
        return warnings
    
    # Parser en liste si c'est une string
    if isinstance(gencode, str):
        codes = [c.strip() for c in gencode.split(',') if c.strip()]
    elif isinstance(gencode, list):
        codes = gencode
    else:
        return warnings
    
    valid_lengths = [8, 12, 13, 14]  # Formats EAN/UPC standards
    
    for code in codes:
        code_str = str(code).strip()
        
        # Longueur incorrecte
        if len(code_str) not in valid_lengths:
            warnings.append({
                'code': 'HUMAN_REVIEW_REQUIRED',
                'message': f'Format de code-barres suspect (longueur {len(code_str)}, attendu: {valid_lengths}) - vérification humaine requise',
                'severity': 'warning',
                'field': 'gencode'
            })
        
        # Contient des lettres
        if not code_str.isdigit():
            warnings.append({
                'code': 'HUMAN_REVIEW_REQUIRED',
                'message': 'Code-barres contient des lettres (attendu numérique) - vérification humaine requise',
                'severity': 'warning',
                'field': 'gencode'
            })
    
    return warnings


def check_suspicious_patterns(
    extracted_fields: Dict[str, Any],
    field_definitions: List[Any]
) -> List[Dict[str, Any]]:
    """Vérifie les patterns suspects"""
    warnings = []
    
    # Valeurs génériques/par défaut
    generic_values = ['TEST', 'EXAMPLE', 'NULL', 'N/A', 'NA', 'NONE', '']
    
    # Valeurs identiques pour plusieurs champs
    text_fields = ['prenom', 'nom', 'enseigne']
    text_values = {}
    for field_name in text_fields:
        value = extracted_fields.get(field_name)
        if value and isinstance(value, str):
            value_lower = value.strip().upper()
            if value_lower in generic_values:
                warnings.append({
                    'code': 'HUMAN_REVIEW_REQUIRED',
                    'message': f'Valeur générique détectée dans {field_name}: "{value}" - vérification humaine requise',
                    'severity': 'warning',
                    'field': field_name
                })
            text_values[field_name] = value_lower
    
    # Vérifier si plusieurs champs ont la même valeur
    if len(text_values) >= 2:
        values_list = list(text_values.values())
        if len(set(values_list)) < len(values_list):
            # Il y a des doublons
            warnings.append({
                'code': 'HUMAN_REVIEW_REQUIRED',
                'message': 'Valeurs identiques pour plusieurs champs différents - vérification humaine requise',
                'severity': 'warning',
                'field': 'multiple'
            })
    
    # References contient des codes-barres (13 chiffres)
    references = extracted_fields.get('references')
    if references:
        if isinstance(references, str):
            refs = [r.strip() for r in references.split(',')]
        elif isinstance(references, list):
            refs = references
        else:
            refs = []
        
        for ref in refs:
            ref_str = str(ref).strip()
            # Détecter si c'est un code-barres (13 chiffres consécutifs)
            if re.match(r'^\d{13}$', ref_str):
                warnings.append({
                    'code': 'HUMAN_REVIEW_REQUIRED',
                    'message': f'Code-barres détecté dans references au lieu d\'un nom de produit - vérification humaine requise',
                    'severity': 'warning',
                    'field': 'references'
                })
    
    return warnings


def check_priority_fields(
    extracted_fields: Dict[str, Any],
    field_definitions: List[Any]
) -> List[Dict[str, Any]]:
    """Vérifie spécifiquement les champs prioritaires: gencode, references, numero_serie"""
    warnings = []
    
    # 1. Vérifier gencode (codes-barres)
    gencode = extracted_fields.get('gencode')
    if gencode:
        # Parser en liste
        if isinstance(gencode, str):
            codes = [c.strip() for c in gencode.split(',') if c.strip()]
        elif isinstance(gencode, list):
            codes = gencode
        else:
            codes = []
        
        # Vérifier si liste vide après parsing
        if not codes:
            warnings.append({
                'code': 'HUMAN_REVIEW_REQUIRED',
                'message': '⚠️ CHAMP PRIORITAIRE: gencode est présent mais vide après parsing - vérification humaine requise',
                'severity': 'warning',
                'field': 'gencode',
                'priority': 'high'
            })
        else:
            # Vérifier chaque code
            for code in codes:
                code_str = str(code).strip()
                # Code très court (< 8 caractères)
                if len(code_str) < 8:
                    warnings.append({
                        'code': 'HUMAN_REVIEW_REQUIRED',
                        'message': f'⚠️ CHAMP PRIORITAIRE: Code-barres trop court ({len(code_str)} caractères < 8) - vérification humaine requise',
                        'severity': 'warning',
                        'field': 'gencode',
                        'priority': 'high'
                    })
                # Code très long (> 14 caractères)
                if len(code_str) > 14:
                    warnings.append({
                        'code': 'HUMAN_REVIEW_REQUIRED',
                        'message': f'⚠️ CHAMP PRIORITAIRE: Code-barres trop long ({len(code_str)} caractères > 14) - vérification humaine requise',
                        'severity': 'warning',
                        'field': 'gencode',
                        'priority': 'high'
                    })
    
    # 2. Vérifier references (produits)
    references = extracted_fields.get('references')
    if references:
        # Parser en liste
        if isinstance(references, str):
            refs = [r.strip() for r in references.split(',') if r.strip()]
        elif isinstance(references, list):
            refs = references
        else:
            refs = []
        
        # Liste vide après parsing
        if not refs:
            warnings.append({
                'code': 'HUMAN_REVIEW_REQUIRED',
                'message': '⚠️ CHAMP PRIORITAIRE: references est présent mais vide après parsing - vérification humaine requise',
                'severity': 'warning',
                'field': 'references',
                'priority': 'high'
            })
        else:
            # Vérifier chaque référence
            for ref in refs:
                ref_str = str(ref).strip()
                # Référence très courte (< 2 caractères)
                if len(ref_str) < 2:
                    warnings.append({
                        'code': 'HUMAN_REVIEW_REQUIRED',
                        'message': f'⚠️ CHAMP PRIORITAIRE: Référence produit très courte (< 2 caractères) - vérification humaine requise',
                        'severity': 'warning',
                        'field': 'references',
                        'priority': 'high'
                    })
                # Référence contient uniquement des chiffres (suspect, devrait être un nom)
                if ref_str.isdigit() and len(ref_str) >= 8:
                    warnings.append({
                        'code': 'HUMAN_REVIEW_REQUIRED',
                        'message': f'⚠️ CHAMP PRIORITAIRE: Référence contient uniquement des chiffres (suspect, devrait être un nom de produit) - vérification humaine requise',
                        'severity': 'warning',
                        'field': 'references',
                        'priority': 'high'
                    })
    
    # 3. Vérifier numero_serie
    numero_serie = extracted_fields.get('numero_serie')
    if numero_serie:
        num_str = str(numero_serie).strip()
        
        # Numéro de série très court (< 5 caractères)
        if len(num_str) < 5:
            warnings.append({
                'code': 'HUMAN_REVIEW_REQUIRED',
                'message': f'⚠️ CHAMP PRIORITAIRE: Numéro de série très court ({len(num_str)} caractères < 5) - vérification humaine requise',
                'severity': 'warning',
                'field': 'numero_serie',
                'priority': 'high'
            })
        
        # Numéro de série très long (> 50 caractères)
        if len(num_str) > 50:
            warnings.append({
                'code': 'HUMAN_REVIEW_REQUIRED',
                'message': f'⚠️ CHAMP PRIORITAIRE: Numéro de série très long ({len(num_str)} caractères > 50) - vérification humaine requise',
                'severity': 'warning',
                'field': 'numero_serie',
                'priority': 'high'
            })
        
        # Numéro de série contient des caractères suspects (espaces multiples, caractères spéciaux)
        if '  ' in num_str or re.search(r'[^\w\-]', num_str):
            warnings.append({
                'code': 'HUMAN_REVIEW_REQUIRED',
                'message': '⚠️ CHAMP PRIORITAIRE: Numéro de série contient des caractères suspects - vérification humaine requise',
                'severity': 'warning',
                'field': 'numero_serie',
                'priority': 'high'
            })
    
    return warnings

