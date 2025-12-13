"""
Fonctions utilitaires communes pour tous les extracteurs
Gère le mapping dynamique des schémas Pydantic selon la campagne
"""

import logging
import json
import re
from typing import Dict, Any, Optional, Union, get_origin, get_args
from pydantic import ValidationError

from src.common.pydantic_schemas import (
    BekoDocumentExtraction, 
    FactureTicketExtraction, 
    get_schema_class
)
from src.common.campaign_config import get_campaign_config
from src.evaluation.load_documents_by_column import get_expected_fields_for_document_type

logger = logging.getLogger(__name__)


def get_schema_from_evaluator(metrics_evaluator) -> Any:
    """
    Récupère le schéma Pydantic depuis metrics_evaluator
    
    Args:
        metrics_evaluator: Instance de MetricsEvaluator
        
    Returns:
        Classe de schéma Pydantic ou BekoDocumentExtraction par défaut
    """
    if hasattr(metrics_evaluator, 'schema_class') and metrics_evaluator.schema_class:
        logger.info(f"Schéma Pydantic configuré: {metrics_evaluator.schema_class.__name__}")
        return metrics_evaluator.schema_class
    else:
        logger.warning("Aucun schéma spécifique configuré, utilisation de BekoDocumentExtraction par défaut")
        return BekoDocumentExtraction


def get_schema_from_context(context: Dict) -> Any:
    """
    Détermine le schéma Pydantic depuis le contexte de campagne
    
    Args:
        context: Contexte contenant campagne_id
        
    Returns:
        Classe de schéma Pydantic ou BekoDocumentExtraction par défaut
    """
    try:
        campaign_id = context.get('campagne_id', 'beko')
        campaign_config = get_campaign_config(campaign_id)
        schema_name = campaign_config.get('schema_class')
        schema_class = get_schema_class(schema_name)
        logger.debug(f"Schéma déterminé depuis context: {schema_name}")
        return schema_class
    except Exception as e:
        logger.warning(f"Impossible de déterminer le schéma depuis context: {e}")
        return BekoDocumentExtraction


def parse_french_number(value: Any) -> Optional[float]:
    """
    Convertit une chaîne représentant un nombre au format français en float.
    Gère les formats comme '705,24', '429,99 €', '599,99€', etc.
    
    Args:
        value: Valeur à convertir (peut être str, float, int, None)
        
    Returns:
        float si conversion réussie, None si valeur invalide ou vide
    """
    if value is None:
        return None
    
    # Si c'est déjà un nombre, le retourner tel quel
    if isinstance(value, (int, float)):
        return float(value)
    
    # Si ce n'est pas une chaîne, essayer de convertir
    if not isinstance(value, str):
        try:
            return float(value)
        except (ValueError, TypeError):
            return None
    
    # Nettoyer la chaîne
    value = value.strip()
    
    # Gérer les valeurs vides
    if value == "" or value.lower() in ['none', 'null', 'n/a', 'na']:
        return None
    
    # Supprimer tous les caractères non numériques sauf la virgule et le point
    # Cela gère automatiquement: €, Eur, EUR, euro, euros, espaces, etc.
    value = re.sub(r'[^\d,.]', '', value)
    
    # Si la chaîne est vide après nettoyage
    if not value:
        return None
    
    # Remplacer la virgule par un point (format français → format anglophone)
    value = value.replace(',', '.')
    
    # Essayer de convertir en float
    try:
        return float(value)
    except (ValueError, TypeError):
        logger.debug(f"Impossible de convertir '{value}' en float")
        return None


def parse_integer(value: Any) -> Optional[int]:
    """
    Convertit une valeur en int.
    Gère les chaînes comme '1', '3', etc.
    Supprime automatiquement tous les caractères non numériques.
    
    Args:
        value: Valeur à convertir (peut être str, float, int, None)
        
    Returns:
        int si conversion réussie, None si valeur invalide ou vide
    """
    if value is None:
        return None
    
    # Si c'est déjà un int, le retourner tel quel
    if isinstance(value, int):
        return value
    
    # Si c'est un float, convertir en int (arrondi)
    if isinstance(value, float):
        return int(value)
    
    # Si ce n'est pas une chaîne, essayer de convertir
    if not isinstance(value, str):
        try:
            return int(float(value))
        except (ValueError, TypeError):
            return None
    
    # Nettoyer la chaîne
    value = value.strip()
    
    # Gérer les valeurs vides
    if value == "" or value.lower() in ['none', 'null', 'n/a', 'na']:
        return None
    
    # Supprimer tous les caractères non numériques (comme pour les floats)
    # Cela gère automatiquement: espaces, tirets, points, virgules, etc.
    value = re.sub(r'[^\d]', '', value)
    
    # Si la chaîne est vide après nettoyage
    if not value:
        return None
    
    # Essayer de convertir en int
    try:
        return int(value)
    except (ValueError, TypeError):
        logger.debug(f"Impossible de convertir '{value}' en int")
        return None


def clean_telephone(value: Any) -> Optional[str]:
    """
    Nettoie un numéro de téléphone en ne gardant que les chiffres, + et espaces.
    
    Args:
        value: Valeur à nettoyer
        
    Returns:
        str nettoyé ou None si valeur invalide
    """
    if value is None:
        return None
    
    if not isinstance(value, str):
        value = str(value)
    
    value = value.strip()
    
    if value == "" or value.lower() in ['none', 'null', 'n/a', 'na']:
        return None
    
    # Garder uniquement les chiffres, + et espaces
    value = re.sub(r'[^\d+\s]', '', value)
    
    # Supprimer les espaces multiples
    value = re.sub(r'\s+', ' ', value).strip()
    
    return value if value else None


def clean_code_postal(value: Any) -> Optional[str]:
    """
    Nettoie un code postal en ne gardant que les chiffres et lettres.
    
    Args:
        value: Valeur à nettoyer
        
    Returns:
        str nettoyé ou None si valeur invalide
    """
    if value is None:
        return None
    
    if not isinstance(value, str):
        value = str(value)
    
    value = value.strip()
    
    if value == "" or value.lower() in ['none', 'null', 'n/a', 'na']:
        return None
    
    # Garder uniquement les chiffres et lettres (pour codes postaux français et internationaux)
    value = re.sub(r'[^\dA-Za-z]', '', value)
    
    return value.upper() if value else None


def clean_iban(value: Any) -> Optional[str]:
    """
    Nettoie un IBAN en supprimant les espaces et caractères non alphanumériques.
    
    Args:
        value: Valeur à nettoyer
        
    Returns:
        str nettoyé ou None si valeur invalide
    """
    if value is None:
        return None
    
    if not isinstance(value, str):
        value = str(value)
    
    value = value.strip()
    
    if value == "" or value.lower() in ['none', 'null', 'n/a', 'na']:
        return None
    
    # Garder uniquement les lettres et chiffres (IBAN standard)
    value = re.sub(r'[^\dA-Za-z]', '', value)
    
    return value.upper() if value else None


def clean_code_barres(value: Any) -> Optional[str]:
    """
    Nettoie un code-barres (gencode/EAN) en supprimant les espaces et caractères non numériques.
    
    Args:
        value: Valeur à nettoyer
        
    Returns:
        str nettoyé ou None si valeur invalide
    """
    if value is None:
        return None
    
    if not isinstance(value, str):
        value = str(value)
    
    value = value.strip()
    
    if value == "" or value.lower() in ['none', 'null', 'n/a', 'na']:
        return None
    
    # Garder uniquement les chiffres (codes-barres sont numériques)
    value = re.sub(r'[^\d]', '', value)
    
    return value if value else None


def clean_gencode_single(value: Any) -> Optional[str]:
    """
    Nettoie un code-barres individuel (gencode/EAN).
    Pour les codes-barres qui peuvent contenir des lettres (comme Speedy: "255/35R19 96Y XL"),
    on garde les chiffres, lettres et certains caractères spéciaux.
    
    Args:
        value: Valeur à nettoyer
        
    Returns:
        str nettoyé ou None si valeur invalide
    """
    if value is None:
        return None
    
    if not isinstance(value, str):
        value = str(value)
    
    value = value.strip()
    
    if value == "" or value.lower() in ['none', 'null', 'n/a', 'na']:
        return None
    
    # Pour les codes-barres numériques standards, garder uniquement les chiffres
    # Pour les codes-barres avec lettres (comme Speedy), garder chiffres, lettres et certains caractères
    # On détecte si c'est un format numérique pur ou avec lettres
    if re.match(r'^\d+$', value):
        # Format numérique pur : garder uniquement les chiffres
        value = re.sub(r'[^\d]', '', value)
    else:
        # Format avec lettres (ex: "255/35R19 96Y XL") : garder chiffres, lettres, /, espace
        value = re.sub(r'[^\dA-Za-z/\s]', '', value)
        # Normaliser les espaces multiples
        value = re.sub(r'\s+', ' ', value).strip()
    
    return value if value else None


def clean_numero_serie(value: Any) -> Optional[str]:
    """
    Nettoie un numéro de série en supprimant les espaces multiples.
    
    Args:
        value: Valeur à nettoyer
        
    Returns:
        str nettoyé ou None si valeur invalide
    """
    if value is None:
        return None
    
    if not isinstance(value, str):
        value = str(value)
    
    value = value.strip()
    
    if value == "" or value.lower() in ['none', 'null', 'n/a', 'na']:
        return None
    
    # Supprimer les espaces multiples
    value = re.sub(r'\s+', ' ', value).strip()
    
    return value if value else None


def clean_email(value: Any) -> Optional[str]:
    """
    Nettoie une adresse email en supprimant les espaces en début/fin.
    
    Args:
        value: Valeur à nettoyer
        
    Returns:
        str nettoyé ou None si valeur invalide
    """
    if value is None:
        return None
    
    if not isinstance(value, str):
        value = str(value)
    
    value = value.strip()
    
    if value == "" or value.lower() in ['none', 'null', 'n/a', 'na']:
        return None
    
    # Supprimer les espaces multiples
    value = re.sub(r'\s+', '', value)
    
    return value.lower() if value else None


def parse_boolean(value: Any) -> Optional[bool]:
    """
    Convertit une valeur en bool.
    Gère les chaînes comme 'true', 'false', '1', '0', 'oui', 'non', etc.
    
    Args:
        value: Valeur à convertir
        
    Returns:
        bool si conversion réussie, None si valeur invalide
    """
    if value is None:
        return None
    
    # Si c'est déjà un bool, le retourner tel quel
    if isinstance(value, bool):
        return value
    
    # Si c'est un int, convertir (0 = False, autre = True)
    if isinstance(value, int):
        return bool(value)
    
    # Si c'est une chaîne, analyser
    if isinstance(value, str):
        value_lower = value.strip().lower()
        if value_lower in ['true', '1', 'yes', 'oui', 'o', 'y', 'vrai', 'v']:
            return True
        elif value_lower in ['false', '0', 'no', 'non', 'n', 'faux', 'f']:
            return False
    
    # Par défaut, essayer la conversion bool standard
    try:
        return bool(value)
    except (ValueError, TypeError):
        return None


def clean_extraction_data(data: Dict, schema_class: Any) -> Dict:
    """
    Nettoie les données extraites pour les adapter au schéma Pydantic
    
    Args:
        data: Données brutes extraites (dict)
        schema_class: Classe de schéma Pydantic
        
    Returns:
        Dict nettoyé avec seulement les champs valides
        Note: Pour l'évaluation, utilisez les données originales (data) plutôt que cleaned_data
        car cleaned_data peut contenir des valeurs par défaut pour les champs requis.
    """
    if not schema_class or not hasattr(schema_class, 'model_fields'):
        return data
    
    valid_fields = set(schema_class.model_fields.keys())
    cleaned_data = {}
    # Stocker les valeurs originales pour l'évaluation (avant mise de valeurs par défaut)
    original_data = {}
    
    for key, value in data.items():
        if key in valid_fields:
            # Stocker la valeur originale AVANT tout traitement
            original_data[key] = value
            
            # Gérer le cas où value est None directement
            if value is None:
                cleaned_data[key] = None
                continue
            
            # Convertir les valeurs vides et 'N/A' en None
            if value == "" or value == "null" or (isinstance(value, str) and value.lower() in ['none', 'null', '', 'n/a', 'na']):
                cleaned_data[key] = None
                continue
            else:
                # Vérifier le type attendu par le schéma
                field_info = schema_class.model_fields.get(key)
                if field_info:
                    # Récupérer le type attendu (peut être complexe avec Optional, Union, etc.)
                    annotation = field_info.annotation
                    type_str = str(annotation)
                    
                    # Détecter les types numériques et booléens
                    origin = get_origin(annotation)
                    args = get_args(annotation) if (origin is Union or origin is type(Union)) else [annotation]
                    
                    # Vérifier si c'est un champ float ou Optional[float]
                    is_float_field = any(arg is float or (hasattr(arg, '__name__') and arg.__name__ == 'float') for arg in args)
                    
                    # Vérifier si c'est un champ int ou Optional[int]
                    is_int_field = any(arg is int or (hasattr(arg, '__name__') and arg.__name__ == 'int') for arg in args)
                    
                    # Vérifier si c'est un champ bool ou Optional[bool]
                    is_bool_field = any(arg is bool or (hasattr(arg, '__name__') and arg.__name__ == 'bool') for arg in args)
                    
                    # Vérifier si c'est un champ str ou Optional[str]
                    is_str_field = any(arg is str or (hasattr(arg, '__name__') and arg.__name__ == 'str') for arg in args)
                    
                    # Si c'est une liste, gérer selon le type attendu
                    if isinstance(value, list):
                        # Vérifier si le type attendu accepte une liste (Union[float, List[float]] ou List[...])
                        # Pour detail_prix qui accepte Union[float, List[float]]
                        if 'detail_prix' in key.lower() and (is_float_field or 'List' in type_str or 'Union' in type_str):
                            # Convertir tous les éléments en float si nécessaire
                            cleaned_list = []
                            for item in value:
                                if item is None:
                                    continue
                                if isinstance(item, (int, float)):
                                    cleaned_list.append(float(item))
                                elif isinstance(item, str):
                                    parsed = parse_french_number(item)
                                    if parsed is not None:
                                        cleaned_list.append(parsed)
                            
                            if cleaned_list:
                                # Garder la liste si plusieurs valeurs, sinon prendre le premier élément
                                if len(cleaned_list) == 1:
                                    cleaned_data[key] = cleaned_list[0]
                                    logger.debug(f"Liste avec 1 élément pour '{key}' → float: {cleaned_list[0]}")
                                else:
                                    cleaned_data[key] = cleaned_list
                                    logger.debug(f"Liste pour '{key}': {len(cleaned_list)} valeurs → {cleaned_list}")
                            else:
                                cleaned_data[key] = None
                        # Pour gencode qui accepte Union[str, List[str]]
                        elif 'gencode' in key.lower() and ('Union' in type_str or 'List' in type_str):
                            # Convertir tous les éléments en string nettoyé si nécessaire
                            cleaned_list = []
                            for item in value:
                                if item is None:
                                    continue
                                cleaned_item = clean_gencode_single(item)
                                if cleaned_item is not None:
                                    cleaned_list.append(cleaned_item)
                            
                            if cleaned_list:
                                # Garder la liste si plusieurs valeurs, sinon prendre le premier élément
                                if len(cleaned_list) == 1:
                                    cleaned_data[key] = cleaned_list[0]
                                    logger.debug(f"Liste avec 1 élément pour '{key}' → str: {cleaned_list[0]}")
                                else:
                                    cleaned_data[key] = cleaned_list
                                    logger.debug(f"Liste pour '{key}': {len(cleaned_list)} valeurs → {cleaned_list}")
                            else:
                                cleaned_data[key] = None
                        # Vérifier si le type attendu est str (pas List)
                        elif 'str' in type_str and 'List' not in type_str and 'list' not in type_str.lower():
                            # Joindre la liste avec des virgules
                            cleaned_value = ', '.join([str(item) for item in value if item is not None])
                            logger.debug(f"Conversion liste → chaîne pour '{key}': {len(value)} éléments → '{cleaned_value[:100]}...'")
                            cleaned_data[key] = cleaned_value if cleaned_value else None
                        elif (is_float_field or is_int_field) and 'List' not in type_str and 'list' not in type_str.lower() and 'Union' not in type_str:
                            # Pour les champs numériques qui attendent un seul nombre (pas une liste)
                            # Prendre la première valeur valide
                            numeric_value = None
                            for item in value:
                                if item is None:
                                    continue
                                # Essayer de convertir en nombre
                                if isinstance(item, (int, float)):
                                    numeric_value = float(item) if is_float_field else int(item)
                                    break
                                elif isinstance(item, str):
                                    # Parser le nombre français
                                    parsed = parse_french_number(item) if is_float_field else parse_integer(item)
                                    if parsed is not None:
                                        numeric_value = parsed
                                        break
                            
                            if numeric_value is not None:
                                cleaned_data[key] = numeric_value
                                logger.debug(f"Conversion liste → première valeur pour '{key}': {len(value)} éléments → {numeric_value}")
                            else:
                                logger.warning(f"Liste vide ou invalide pour '{key}', valeur mise à None")
                                cleaned_data[key] = None
                        else:
                            # Le type attendu accepte une liste, garder tel quel
                            cleaned_data[key] = value
                    # Si c'est un champ float et que la valeur est une chaîne, essayer de la convertir
                    elif is_float_field and isinstance(value, str):
                        # Pour detail_prix qui accepte Union[float, List[float]], détecter les chaînes multi-valeurs
                        if 'detail_prix' in key.lower() and ('Union' in type_str or 'List' in type_str):
                            # Détecter les séparateurs multiples (retours à la ligne, virgules, points-virgules)
                            # Séparer par retours à la ligne, virgules, points-virgules, ou espaces multiples
                            parts = re.split(r'[\n\r,;]+|\s{2,}', value.strip())
                            parts = [p.strip() for p in parts if p.strip()]
                            
                            if len(parts) > 1:
                                # Plusieurs valeurs : les parser et créer une liste de floats
                                numeric_values = []
                                for part in parts:
                                    parsed = parse_french_number(part)
                                    if parsed is not None:
                                        numeric_values.append(parsed)
                                
                                if numeric_values:
                                    # Si une seule valeur après parsing, retourner un float
                                    if len(numeric_values) == 1:
                                        cleaned_data[key] = numeric_values[0]
                                        logger.debug(f"Conversion chaîne multi-valeurs → float pour '{key}': {len(parts)} valeurs → {numeric_values[0]}")
                                    else:
                                        # Plusieurs valeurs : retourner une liste
                                        cleaned_data[key] = numeric_values
                                        logger.debug(f"Conversion chaîne multi-valeurs → liste pour '{key}': {len(parts)} valeurs → {numeric_values}")
                                else:
                                    logger.warning(f"Impossible de parser les valeurs multiples pour '{key}', valeur mise à None")
                                    cleaned_data[key] = None
                            else:
                                # Une seule valeur : parser normalement en float
                                parsed_float = parse_french_number(value)
                                if parsed_float is not None:
                                    cleaned_data[key] = parsed_float
                                    logger.debug(f"Conversion float '{key}': '{value}' → {parsed_float}")
                                else:
                                    logger.warning(f"Impossible de convertir '{value}' en float pour '{key}', valeur mise à None")
                                    cleaned_data[key] = None
                        else:
                            # Pour les autres champs float, parser normalement
                            parsed_float = parse_french_number(value)
                            if parsed_float is not None:
                                cleaned_data[key] = parsed_float
                                logger.debug(f"Conversion float '{key}': '{value}' → {parsed_float}")
                            else:
                                logger.warning(f"Impossible de convertir '{value}' en float pour '{key}', valeur mise à None")
                                cleaned_data[key] = None
                    # Si c'est un champ int et que la valeur est une chaîne, essayer de la convertir
                    elif is_int_field and isinstance(value, str):
                        parsed_int = parse_integer(value)
                        if parsed_int is not None:
                            cleaned_data[key] = parsed_int
                            logger.debug(f"Conversion int '{key}': '{value}' → {parsed_int}")
                        else:
                            # Si la conversion échoue, mettre None pour éviter une erreur de validation
                            logger.warning(f"Impossible de convertir '{value}' en int pour '{key}', valeur mise à None")
                            cleaned_data[key] = None
                    # Si c'est un champ bool et que la valeur est une chaîne, essayer de la convertir
                    elif is_bool_field and isinstance(value, str):
                        parsed_bool = parse_boolean(value)
                        if parsed_bool is not None:
                            cleaned_data[key] = parsed_bool
                            logger.debug(f"Conversion bool '{key}': '{value}' → {parsed_bool}")
                        else:
                            # Si la conversion échoue, garder la valeur originale (Pydantic pourra essayer)
                            cleaned_data[key] = value
                    # Si c'est un champ string, appliquer le nettoyage spécifique selon le nom du champ
                    elif is_str_field and isinstance(value, str):
                        # Pour gencode qui accepte Union[str, List[str]], détecter les chaînes multi-valeurs
                        if 'gencode' in key.lower() and ('Union' in type_str or 'List' in type_str):
                            # Détecter les séparateurs multiples (virgules)
                            # Séparer par virgules
                            parts = re.split(r',', value.strip())
                            parts = [p.strip() for p in parts if p.strip()]
                            
                            if len(parts) > 1:
                                # Plusieurs valeurs : les nettoyer et créer une liste de strings
                                cleaned_values = []
                                for part in parts:
                                    cleaned_part = clean_gencode_single(part)
                                    if cleaned_part is not None:
                                        cleaned_values.append(cleaned_part)
                                
                                if cleaned_values:
                                    # Si une seule valeur après nettoyage, retourner un string
                                    if len(cleaned_values) == 1:
                                        cleaned_data[key] = cleaned_values[0]
                                        logger.debug(f"Conversion chaîne multi-valeurs → str pour '{key}': {len(parts)} valeurs → {cleaned_values[0]}")
                                    else:
                                        # Plusieurs valeurs : retourner une liste
                                        cleaned_data[key] = cleaned_values
                                        logger.debug(f"Conversion chaîne multi-valeurs → liste pour '{key}': {len(parts)} valeurs → {cleaned_values}")
                                else:
                                    logger.warning(f"Impossible de nettoyer les valeurs multiples pour '{key}', valeur mise à None")
                                    cleaned_data[key] = None
                            else:
                                # Une seule valeur : nettoyer normalement
                                cleaned_value = clean_gencode_single(value)
                                if cleaned_value is not None:
                                    cleaned_data[key] = cleaned_value
                                    logger.debug(f"Conversion gencode '{key}': '{value}' → '{cleaned_value}'")
                                else:
                                    logger.warning(f"Impossible de nettoyer '{value}' pour '{key}', valeur mise à None")
                                    cleaned_data[key] = None
                        else:
                            cleaned_value = None
                            
                            # Nettoyage spécifique selon le type de champ
                            if 'telephone' in key.lower():
                                cleaned_value = clean_telephone(value)
                            elif 'code_postal' in key.lower():
                                # Gérer Union[str, int] pour code_postal
                                if isinstance(value, int):
                                    cleaned_value = str(value)
                                else:
                                    cleaned_value = clean_code_postal(value)
                            elif 'iban' in key.lower():
                                cleaned_value = clean_iban(value)
                            elif 'ean' in key.lower() or 'code_barres' in key.lower():
                                # Pour les autres code-barres (pas gencode), utiliser clean_code_barres
                                cleaned_value = clean_code_barres(value)
                            elif 'numero_serie' in key.lower() or 'num_serie' in key.lower():
                                cleaned_value = clean_numero_serie(value)
                            elif 'email' in key.lower():
                                cleaned_value = clean_email(value)
                            else:
                                # Pour les autres champs string, nettoyer les espaces en début/fin
                                cleaned_value = value.strip() if value.strip() else None
                            
                            if cleaned_value is not None:
                                cleaned_data[key] = cleaned_value
                                if cleaned_value != value:
                                    logger.debug(f"Nettoyage string '{key}': '{value}' → '{cleaned_value}'")
                            else:
                                # Si le nettoyage retourne None, mettre None
                                # Si le champ est requis, la validation Pydantic échouera (c'est normal, c'est une erreur d'extraction)
                                cleaned_data[key] = None
                    else:
                        cleaned_data[key] = value
                        original_data[key] = value
                else:
                    # Pas de field_info, garder la valeur telle quelle
                    cleaned_data[key] = value
                    original_data[key] = value
        else:
            logger.debug(f"Champ '{key}' ignoré (non présent dans le schéma {schema_class.__name__})")
    
    # Remplacer les None par des chaînes vides pour les champs string requis
    # Cela évite les erreurs de validation Pydantic lors de la réparation JSON
    if schema_class and hasattr(schema_class, 'model_fields'):
        for field_name, field_info in schema_class.model_fields.items():
            # Vérifier si le champ est requis (Pydantic v2)
            is_required = False
            if hasattr(field_info, 'is_required'):
                is_required = field_info.is_required()
            else:
                # Fallback: vérifier si default est Ellipsis ou PydanticUndefined
                try:
                    from pydantic_core import PydanticUndefined
                    is_required = (field_info.default is ... or field_info.default is PydanticUndefined)
                except ImportError:
                    # Si PydanticUndefined n'est pas disponible, utiliser Ellipsis
                    is_required = (field_info.default is ...)
            
            # Vérifier si c'est un champ string (pas Optional[str])
            annotation = field_info.annotation
            origin = get_origin(annotation)
            args = get_args(annotation) if (origin is Union or origin is type(Union)) else [annotation]
            
            # Vérifier si c'est un champ str requis (pas Optional[str])
            is_str_field = any(arg is str or (hasattr(arg, '__name__') and arg.__name__ == 'str') for arg in args)
            is_optional = any(arg is type(None) or (hasattr(arg, '__name__') and arg.__name__ == 'NoneType') for arg in args)
            
            # Si c'est un champ string requis (pas Optional)
            if is_required and is_str_field and not is_optional:
                # Si le champ est manquant ou None, l'initialiser avec une chaîne vide
                if field_name not in cleaned_data or cleaned_data.get(field_name) is None:
                    cleaned_data[field_name] = ""
                    logger.debug(f"Initialisé le champ requis '{field_name}' avec '' (était manquant ou None)")
    
    # Stocker les données originales dans cleaned_data pour qu'elles soient accessibles
    # (même si elles sont identiques aux données nettoyées, c'est pour cohérence)
    cleaned_data['_original_data'] = original_data
    
    return cleaned_data


def normalize_json_string(json_str: str) -> str:
    """
    Normalise une chaîne JSON pour corriger les problèmes courants :
    - Convertit les guillemets simples en doubles (pour les clés/valeurs)
    - Extrait le JSON si du texte est présent avant/après
    - Nettoie les caractères invisibles (BOM, etc.)
    - Améliore le nettoyage markdown
    
    Args:
        json_str: Chaîne JSON potentiellement mal formatée
        
    Returns:
        Chaîne JSON normalisée
    """
    # Nettoyer les caractères invisibles (BOM, etc.)
    json_str = json_str.strip()
    # Enlever BOM UTF-8 si présent
    if json_str.startswith('\ufeff'):
        json_str = json_str[1:]
    
    # Nettoyer markdown de manière plus robuste
    json_str = json_str.strip()
    # Enlever ```json ou ``` au début
    if json_str.startswith("```json"):
        json_str = json_str[7:].lstrip()
    elif json_str.startswith("```"):
        json_str = json_str[3:].lstrip()
    # Enlever ``` à la fin
    if json_str.endswith("```"):
        json_str = json_str[:-3].rstrip()
    json_str = json_str.strip()
    
    # Extraire le JSON si du texte est présent avant/après
    # Chercher le premier { ou [ qui commence le JSON
    first_brace = json_str.find('{')
    first_bracket = json_str.find('[')
    
    if first_brace >= 0 or first_bracket >= 0:
        # Déterminer le début du JSON
        if first_brace >= 0 and (first_bracket < 0 or first_brace < first_bracket):
            start_pos = first_brace
        else:
            start_pos = first_bracket
        
        # Chercher la fin du JSON (dernier } ou ] correspondant)
        if start_pos > 0:
            json_str = json_str[start_pos:]
    
    # Chercher la fin du JSON (dernier } ou ] qui ferme la structure principale)
    # Compter les accolades/crochets pour trouver la fin
    brace_count = 0
    bracket_count = 0
    end_pos = len(json_str)
    
    for i, char in enumerate(json_str):
        if char == '{':
            brace_count += 1
        elif char == '}':
            brace_count -= 1
            if brace_count == 0 and bracket_count == 0:
                # Fin de la structure principale
                end_pos = i + 1
                break
        elif char == '[':
            bracket_count += 1
        elif char == ']':
            bracket_count -= 1
            if brace_count == 0 and bracket_count == 0:
                end_pos = i + 1
                break
    
    if end_pos < len(json_str):
        json_str = json_str[:end_pos]
    
    # Convertir les guillemets simples en doubles (pour les clés/valeurs JSON)
    # IMPORTANT: Dans des guillemets doubles JSON, les guillemets simples n'ont pas besoin d'être échappés
    # Donc \' dans des guillemets simples devient simplement ' dans des guillemets doubles
    
    # Pattern pour les clés avec guillemets simples: 'key': (gère les échappements)
    def replace_key(match):
        key_content = match.group(1)
        # Convertir \' en ' (dans des guillemets doubles, ' n'a pas besoin d'échappement)
        # Mais préserver \\' (backslash littéral suivi de guillemet)
        key_content = re.sub(r"(?<!\\)\\'", "'", key_content)
        return f'"{key_content}": '
    json_str = re.sub(r"'([^'\\]*(?:\\.[^'\\]*)*)':\s*", replace_key, json_str)
    
    # Pattern pour les valeurs avec guillemets simples: : 'value' ou , 'value' (gère les échappements)
    def replace_value(match):
        prefix = match.group(1)  # : ou ,
        value_content = match.group(2)
        # Convertir \' en ' (dans des guillemets doubles, ' n'a pas besoin d'échappement)
        value_content = re.sub(r"(?<!\\)\\'", "'", value_content)
        return f'{prefix} "{value_content}"'
    json_str = re.sub(r"([:,])\s*'([^'\\]*(?:\\.[^'\\]*)*)'", replace_value, json_str)
    
    # Pattern pour les valeurs avec guillemets simples en fin de ligne (tronquées)
    def replace_truncated_value(match):
        value_content = match.group(1)
        # Convertir \' en ' (dans des guillemets doubles, ' n'a pas besoin d'échappement)
        value_content = re.sub(r"(?<!\\)\\'", "'", value_content)
        return f': "{value_content}"'
    json_str = re.sub(r":\s*'([^'\\]*(?:\\.[^'\\]*)*)$", replace_truncated_value, json_str, flags=re.MULTILINE)
    
    return json_str.strip()


def repair_truncated_json(json_str: str) -> Optional[Dict]:
    """
    Tente de réparer un JSON tronqué en fermant les structures non terminées.
    
    Args:
        json_str: Chaîne JSON potentiellement tronquée
        
    Returns:
        Dict parsé si réparation réussie, None sinon
    """
    # D'abord normaliser le JSON (guillemets, markdown, etc.)
    json_str = normalize_json_string(json_str)
    
    try:
        # Essayer de parser tel quel d'abord
        return json.loads(json_str)
    except json.JSONDecodeError as e:
        error_msg = str(e)
        error_pos = getattr(e, 'pos', None)
        
        # Détecter si c'est une chaîne non terminée
        # Amélioration: mieux détecter et fermer les chaînes tronquées
        in_string = False
        escape_next = False
        string_start_pos = -1
        
        # Analyser l'état des guillemets jusqu'à la position d'erreur
        check_pos = error_pos if error_pos and error_pos < len(json_str) else len(json_str)
        
        for i in range(check_pos):
            char = json_str[i]
            
            if escape_next:
                escape_next = False
                continue
            
            if char == '\\':
                escape_next = True
                continue
            
            if char == '"':
                if not in_string:
                    in_string = True
                    string_start_pos = i
                else:
                    in_string = False
                    string_start_pos = -1
        
        # Si on est dans une chaîne non fermée, la fermer
        if in_string and string_start_pos >= 0:
            # Tronquer à la position d'erreur (ou fin) et fermer la chaîne
            if error_pos and error_pos < len(json_str):
                # Tronquer à la position d'erreur et fermer
                json_str = json_str[:error_pos].rstrip() + '"'
            else:
                # Fermer simplement à la fin
                json_str = json_str.rstrip() + '"'
            logger.debug(f"Chaîne non terminée détectée et fermée à la position {error_pos or len(json_str)}")
        
        # Vérifier aussi les cas où l'erreur n'est pas explicitement "Unterminated string"
        # mais où on est clairement dans une chaîne
        elif error_pos and ("Expecting" in error_msg or "Unterminated" in error_msg):
            # Re-vérifier si on est dans une chaîne en analysant plus précisément
            in_string_check = False
            escape_next_check = False
            
            for i in range(min(error_pos, len(json_str))):
                if escape_next_check:
                    escape_next_check = False
                    continue
                if json_str[i] == '\\':
                    escape_next_check = True
                    continue
                if json_str[i] == '"':
                    in_string_check = not in_string_check
            
            if in_string_check:
                # On est dans une chaîne, la fermer
                if error_pos < len(json_str):
                    json_str = json_str[:error_pos].rstrip() + '"'
                else:
                    json_str = json_str.rstrip() + '"'
                logger.debug(f"Chaîne détectée dans erreur '{error_msg}', fermeture appliquée")
    
    # Compter les accolades et crochets pour fermer les structures
    open_braces = json_str.count('{') - json_str.count('}')
    open_brackets = json_str.count('[') - json_str.count(']')
    
    # Fermer les structures non fermées
    if open_braces > 0 or open_brackets > 0:
        # Supprimer la virgule finale si présente (peut causer des problèmes)
        json_str = json_str.rstrip().rstrip(',')
        # Fermer les crochets d'abord (structures imbriquées)
        json_str += ']' * open_brackets
        # Puis les accolades
        json_str += '}' * open_braces
    
    # Essayer de parser à nouveau
    try:
        return json.loads(json_str)
    except json.JSONDecodeError as e:
        logger.debug(f"Échec réparation JSON après fermeture structures: {e}")
        # Dernière tentative : extraire les paires clé-valeur valides avec regex
        try:
            # Pattern amélioré pour capturer les paires clé-valeur même avec chaînes tronquées
            # Chercher "key": suivi de valeur (string, null, number, bool)
            pattern = r'"([^"]+)":\s*("([^"]*)"|null|\d+\.?\d*|true|false)'
            matches = re.findall(pattern, json_str)
            if matches:
                data = {}
                for match in matches:
                    key = match[0]
                    value_str = match[1]
                    if value_str == 'null':
                        data[key] = None
                    elif value_str == 'true':
                        data[key] = True
                    elif value_str == 'false':
                        data[key] = False
                    elif value_str.startswith('"') and value_str.endswith('"'):
                        data[key] = value_str[1:-1]
                    else:
                        try:
                            data[key] = float(value_str) if '.' in value_str else int(value_str)
                        except ValueError:
                            data[key] = value_str
                
                # Si on a récupéré des données, retourner
                if data:
                    logger.debug(f"Récupération partielle: {len(data)} champs extraits")
                    return data
        except Exception as regex_error:
            logger.debug(f"Échec extraction regex: {regex_error}")
        
        return None


def parse_model_response(
    response: str, 
    schema_class: Any, 
    context: Optional[Dict] = None
) -> FactureTicketExtraction:
    """
    Parse et valide la réponse du modèle avec le schéma Pydantic approprié
    
    Args:
        response: Réponse JSON du modèle (string)
        schema_class: Classe de schéma Pydantic à utiliser
        context: Contexte optionnel pour déterminer le schéma si nécessaire
        
    Returns:
        Instance du schéma Pydantic validé
    """
    # Déterminer le schéma final
    final_schema = schema_class
    if final_schema is None or final_schema == BekoDocumentExtraction:
        if context:
            final_schema = get_schema_from_context(context)
        else:
            final_schema = BekoDocumentExtraction
    
    try:
        # Normaliser le JSON (guillemets, markdown, extraction, etc.)
        response = normalize_json_string(response)
        
        # Parser le JSON
        data = json.loads(response)
        
        # Nettoyer les données pour le schéma
        cleaned_data = clean_extraction_data(data, final_schema)
        
        # Extraire les données originales (avant valeurs par défaut) pour l'évaluation
        # S'assurer que _original_data est retiré de cleaned_data avant validation Pydantic
        original_data = cleaned_data.pop('_original_data', data) if '_original_data' in cleaned_data else data
        
        # S'assurer que _original_data n'est plus dans cleaned_data (double vérification)
        if '_original_data' in cleaned_data:
            logger.warning(f"⚠️  _original_data encore présent après pop, suppression forcée")
            del cleaned_data['_original_data']
        
        # Debug: vérifier le nombre de champs None dans cleaned_data
        none_count = sum(1 for v in cleaned_data.values() if v is None)
        logger.debug(f"Données nettoyées: {len(cleaned_data)} champs, {none_count} None")
        
        # Valider avec Pydantic
        # Si le contexte indique un type de document partiel, utiliser model_construct() directement
        # pour éviter les erreurs de validation sur les champs non attendus
        context = context or {}
        document_type = context.get('type_document')
        
        # Vérifier si c'est un document partiel (moins de champs attendus que le schéma complet)
        is_partial_document = False
        if document_type:
            try:
                from src.evaluation.load_documents_by_column import get_expected_fields_for_document_type
                campaign_id = context.get('campagne_id', 'beko')
                expected_fields = get_expected_fields_for_document_type(
                    document_type=document_type,
                    document_column=context.get('document_column', ''),
                    campaign_name=campaign_id,
                    schema_class=final_schema
                )
                all_fields = set(final_schema.model_fields.keys())
                is_partial_document = len(expected_fields) < len(all_fields)
                if is_partial_document:
                    logger.debug(f"Document partiel détecté ({document_type}): {len(expected_fields)} champs attendus sur {len(all_fields)} total")
            except Exception as e:
                logger.debug(f"Impossible de déterminer si document partiel: {e}")
        
        # Si beaucoup de champs requis sont None, c'est probablement une extraction échouée ou un document partiel
        # Dans ce cas, utiliser model_construct() pour éviter les erreurs de validation
        if not is_partial_document:
            required_fields = [field for field, info in final_schema.model_fields.items() if info.is_required]
            required_none_count = sum(1 for field in required_fields if cleaned_data.get(field) is None)
            required_missing_count = sum(1 for field in required_fields if field not in cleaned_data)
            total_missing_or_none = required_none_count + required_missing_count
            
            if total_missing_or_none > len(required_fields) * 0.5:  # Plus de 50% des champs requis sont None ou manquants
                logger.warning(f"Beaucoup de champs requis sont None/manquants ({total_missing_or_none}/{len(required_fields)}: {required_none_count} None, {required_missing_count} manquants), utilisation de model_construct() pour éviter erreur de validation")
                is_partial_document = True
        
        # Vérifier si cleaned_data contient encore _original_data (ne devrait jamais arriver)
        if '_original_data' in cleaned_data:
            logger.error(f"⚠️  _original_data toujours présent dans cleaned_data après nettoyage! Clés: {list(cleaned_data.keys())[:10]}")
            cleaned_data.pop('_original_data', None)
        
        if is_partial_document:
            # Document partiel : utiliser model_construct() directement pour éviter les erreurs de validation
            try:
                extraction = final_schema.model_construct(**cleaned_data)
            except AttributeError:
                extraction = final_schema.construct(**cleaned_data)
        else:
            # Document complet : validation normale
            try:
                extraction = final_schema(**cleaned_data)
            except ValidationError as e:
                # Si la validation échoue, récupérer les messages d'erreur
                error_messages = [f"{field}: {error['msg']}" for field, error in e.errors().items()]
                logger.error(f"Validation Pydantic échouée pour le document complet: {error_messages}")
                # Essayer avec model_construct() comme fallback
                logger.warning("Tentative avec model_construct() comme fallback...")
                try:
                    extraction = final_schema.model_construct(**cleaned_data)
                except AttributeError:
                    extraction = final_schema.construct(**cleaned_data)
        
        # Stocker les données originales dans l'objet pour l'évaluation
        # (utiliser setattr pour éviter les problèmes avec Pydantic)
        extraction._original_data = original_data
        
        return extraction
    
    except json.JSONDecodeError as e:
        logger.warning(f"Erreur parsing JSON: {e}")
        logger.debug(f"Réponse brute (premiers 500 caractères): {response[:500]}")
        
        # Tenter de réparer le JSON tronqué
        repaired_data = repair_truncated_json(response)
        if repaired_data:
            logger.info("✅ JSON réparé avec succès, extraction partielle récupérée")
            try:
                cleaned_data = clean_extraction_data(repaired_data, final_schema)
                original_data = cleaned_data.pop('_original_data', repaired_data)
                # S'assurer que _original_data n'est plus dans cleaned_data
                cleaned_data.pop('_original_data', None)
                extraction = final_schema(**cleaned_data)
                extraction._original_data = original_data
                return extraction
            except Exception as repair_error:
                logger.warning(f"Erreur validation données réparées: {repair_error}")
                # Essayer avec les données brutes réparées (après nettoyage)
                try:
                    cleaned_repaired = clean_extraction_data(repaired_data, final_schema)
                    original_data = cleaned_repaired.pop('_original_data', repaired_data)
                    # S'assurer que _original_data n'est plus dans cleaned_repaired
                    cleaned_repaired.pop('_original_data', None)
                    extraction = final_schema(**cleaned_repaired)
                    extraction._original_data = original_data
                    return extraction
                except Exception:
                    # Dernière tentative : créer avec seulement les champs valides
                    # Utiliser clean_extraction_data qui gère déjà le remplacement des None par ""
                    try:
                        safe_data = clean_extraction_data(repaired_data, final_schema)
                        original_data = safe_data.pop('_original_data', repaired_data)
                        # S'assurer que _original_data n'est plus dans safe_data
                        safe_data.pop('_original_data', None)
                        extraction = final_schema(**safe_data)
                        extraction._original_data = original_data
                        return extraction
                    except Exception:
                        logger.error("Impossible de créer objet même avec données réparées")
        
        # Si la réparation a échoué, retourner un objet vide
        logger.error("❌ Impossible de réparer le JSON, retour objet vide")
        if final_schema:
            return final_schema()
        return BekoDocumentExtraction()
    
    except Exception as e:
        logger.error(f"Erreur validation Pydantic: {e}")
        logger.error(f"Données reçues: {data if 'data' in locals() else 'N/A'}")
        # En cas d'erreur de validation (champs requis manquants), c'est une erreur d'extraction normale
        # On crée un objet partiel avec les données disponibles pour permettre l'évaluation
        if final_schema:
            try:
                # Nettoyer les données avant de créer l'objet partiel
                if 'data' in locals() and isinstance(data, dict):
                    cleaned_data = clean_extraction_data(data, final_schema)
                    original_data = cleaned_data.pop('_original_data', data)
                    # S'assurer que _original_data n'est plus dans cleaned_data
                    cleaned_data.pop('_original_data', None)
                    
                    # Créer un objet partiel avec model_construct()
                    # Selon la documentation Pydantic v2, model_construct() ne fait AUCUNE validation
                    # et met automatiquement les champs requis manquants à None
                    # Cela permet de créer un objet partiel sans biaiser les résultats d'évaluation
                    try:
                        extraction = final_schema.model_construct(**cleaned_data)
                    except AttributeError:
                        # Fallback pour Pydantic v1
                        extraction = final_schema.construct(**cleaned_data)
                    
                    # Stocker les données originales pour l'évaluation
                    extraction._original_data = original_data
                    logger.warning(f"⚠️  Objet partiel créé (champs requis manquants) - erreur d'extraction normale")
                    return extraction
                else:
                    # Si pas de données, créer un objet vide
                    extraction = final_schema()
                    extraction._original_data = {}
                    return extraction
            except Exception as fallback_error:
                logger.warning(f"Erreur lors de la création de l'objet partiel: {fallback_error}")
                # Dernière tentative : créer avec seulement les champs valides sans conversion
                try:
                    safe_data = {}
                    if final_schema and hasattr(final_schema, 'model_fields'):
                        valid_fields = final_schema.model_fields.keys()
                        source_data = None
                        if 'data' in locals() and isinstance(data, dict):
                            source_data = data
                        elif 'repaired_data' in locals() and isinstance(repaired_data, dict):
                            source_data = repaired_data
                        
                        if source_data:
                            # Extraire seulement les champs valides, en gardant les None tels quels
                            # model_construct() mettra automatiquement les champs manquants à None
                            for key in valid_fields:
                                if key in source_data:
                                    value = source_data[key]
                                    # Convertir 'N/A' en None
                                    if isinstance(value, str) and value.strip().upper() in ['N/A', 'NA', 'NONE', 'NULL', '']:
                                        value = None
                                    safe_data[key] = value
                                # Ne pas ajouter les champs manquants - model_construct() les mettra à None automatiquement
                    
                    # S'assurer que _original_data n'est pas dans safe_data
                    safe_data.pop('_original_data', None)
                    
                    # Utiliser model_construct() qui ne fait aucune validation
                    # et met automatiquement les champs requis manquants à None (sans valeurs par défaut)
                    try:
                        extraction = final_schema.model_construct(**safe_data)
                    except AttributeError:
                        extraction = final_schema.construct(**safe_data)
                    
                    extraction._original_data = safe_data if safe_data else source_data
                    return extraction
                except Exception:
                    logger.error("Impossible de créer objet même avec données réparées")
        
        # Si tout a échoué, retourner un objet vide
        logger.error("❌ Impossible de créer objet d'extraction, retour objet vide")
        if final_schema:
            extraction = final_schema()
            extraction._original_data = {}
            return extraction
        extraction = BekoDocumentExtraction()
        extraction._original_data = {}
        return extraction


def build_campaign_prompt(context: Dict, schema_class: Any, num_pages: int = 1) -> str:
    """
    Construit le prompt d'extraction selon la campagne et le type de document
    
    Args:
        context: Contexte contenant campagne_id, type_document (optionnel), document_column (optionnel)
        schema_class: Classe de schéma Pydantic
        num_pages: Nombre de pages
        
    Returns:
        Prompt d'extraction formaté
    """
    from src.common.utils import load_yaml_config
    
    # Détecter la campagne depuis le context
    campaign_id = context.get('campagne_id', 'beko')
    document_type = context.get('type_document')
    document_column = context.get('document_column')
    
    # Déterminer les champs à extraire selon le type de document
    fields_to_extract = None
    if document_type and schema_class:
        try:
            fields_to_extract = get_expected_fields_for_document_type(
                document_type=document_type,
                document_column=document_column or '',
                campaign_name=campaign_id,
                schema_class=schema_class
            )
            logger.debug(f"Champs attendus pour {document_type}: {fields_to_extract}")
        except Exception as e:
            logger.warning(f"Erreur détermination champs attendus pour {document_type}: {e}")
            fields_to_extract = None
    
    # Si pas de champs spécifiques, utiliser tous les champs du schéma
    if fields_to_extract is None and schema_class and hasattr(schema_class, 'model_fields'):
        fields_to_extract = set(schema_class.model_fields.keys())
    
    try:
        config = load_yaml_config('config/models_config.yaml')
        
        # Priorité 1: Utiliser le prompt unifié s'il existe
        prompt = config.get('prompt_unified', '')
        
        # Si on utilise le prompt unifié, ajouter l'information de la campagne au début
        if prompt and campaign_id:
            campaign_header = f"\n\n🎯 CAMPAGNE ACTUELLE : {campaign_id.upper()}\n"
            prompt = campaign_header + prompt
        
        # Priorité 2: Utiliser le prompt spécifique à la campagne
        if not prompt:
            campaign_config = get_campaign_config(campaign_id)
            prompt_key = campaign_config.get('prompt_key', 'prompt_beko')
            prompt = config.get(prompt_key, config.get('prompt_beko', ''))
        
        # Si un prompt personnalisé existe ET qu'on a des champs spécifiques à extraire, ajouter les instructions
        if prompt and fields_to_extract and document_type and len(fields_to_extract) < len(schema_class.model_fields):
            fields_list = sorted(list(fields_to_extract))
            instruction_suffix = (
                f"\n\n⚠️ IMPORTANT : Ce document est de type '{document_type}'. "
                f"Extrais UNIQUEMENT les {len(fields_list)} champs suivants : {', '.join(fields_list)}. "
                f"Pour tous les autres champs, utilise null. Ne tente pas d'extraire d'autres informations."
            )
            prompt += instruction_suffix
            logger.info(f"📝 Prompt adapté pour {document_type}: extraction de {len(fields_list)} champs uniquement ({', '.join(fields_list)})")
        
        if not prompt:
            # Fallback : construire le prompt depuis le schéma
            if fields_to_extract:
                fields_list = sorted(list(fields_to_extract))
                if document_type and len(fields_to_extract) < len(schema_class.model_fields):
                    # Document partiel : préciser qu'on n'extrait que certains champs
                    prompt = (
                        "Tu es un expert en extraction d'informations depuis des documents.\n"
                        f"Ce document est de type '{document_type}'. Extrais UNIQUEMENT les {len(fields_list)} champs suivants au format JSON:\n"
                        f"{', '.join(fields_list)}\n"
                        f"Pour tous les autres champs, utilise null. Ne tente pas d'extraire d'autres informations."
                    )
                else:
                    # Document complet : extraire tous les champs
                    prompt = (
                        f"Tu es un expert en extraction d'informations depuis des documents.\n"
                        f"Extrais les {len(fields_list)} champs suivants au format JSON:\n"
                        f"{', '.join(fields_list)}\n"
                    f"Utilise null pour les champs absents."
                )
    except Exception as e:
        logger.warning(f"Erreur chargement prompt pour {campaign_id}: {e}")
        # Fallback générique
        if fields_to_extract and document_type:
            fields_list = sorted(list(fields_to_extract))
            prompt = (
                f"Tu es un expert en extraction d'informations depuis des documents.\n"
                f"Ce document est de type '{document_type}'. Extrais UNIQUEMENT les champs suivants au format JSON:\n"
                f"{', '.join(fields_list)}\n"
                f"Utilise null pour tous les autres champs."
            )
        else:
            prompt = (
            "Tu es un expert en extraction d'informations depuis des documents.\n"
            "Extrais toutes les informations du document au format JSON.\n"
            "Utilise null pour les champs absents."
        )
    
    if num_pages > 1:
        prompt += f"\n\nCe document contient {num_pages} pages. Analyse toutes les pages."
    
    return prompt

