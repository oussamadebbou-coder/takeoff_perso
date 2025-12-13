"""
Conversion des erreurs du modèle en format API approprié
"""

import logging
from typing import Dict, Any, Optional, List
from src.common.pydantic_schemas import DocumentEvaluation

logger = logging.getLogger(__name__)


def convert_model_errors_to_api_format(
    doc_eval: DocumentEvaluation,
    include_details: bool = True
) -> Dict[str, Any]:
    """
    Convertit les erreurs et warnings du modèle en format API
    
    Args:
        doc_eval: DocumentEvaluation contenant les résultats et erreurs
        include_details: Si True, inclut les détails des erreurs
        
    Returns:
        Dict avec les erreurs formatées pour l'API
    """
    errors = {
        "has_errors": False,
        "is_exploitable": doc_eval.exploitable if doc_eval.exploitable is not None else True,
        "warnings": [],
        "errors": [],
        "red_flags": []
    }
    
    # Vérifier si le document est exploitable
    if not doc_eval.exploitable:
        errors["has_errors"] = True
        errors["is_exploitable"] = False
        
        # Récupérer la raison du rejet
        rejection_reason = "Document non exploitable"
        
        if doc_eval.red_flag:
            if isinstance(doc_eval.red_flag, str):
                rejection_reason = f"Red flag: {doc_eval.red_flag}"
            else:
                rejection_reason = "Red flag détecté"
        
        if hasattr(doc_eval, 'qualite_check') and doc_eval.qualite_check:
            if doc_eval.qualite_check.red_flag:
                categorie = doc_eval.qualite_check.categorie_red_flag or "qualite"
                commentaire = doc_eval.qualite_check.commentaire_systeme or "Échec du contrôle qualité"
                errors["red_flags"].append({
                    "category": categorie,
                    "message": commentaire,
                    "severity": "error"
                })
                rejection_reason = f"Contrôle qualité échoué: {commentaire}"
        
        errors["errors"].append({
            "code": "DOCUMENT_NOT_EXPLOITABLE",
            "message": rejection_reason,
            "severity": "error"
        })
    
    # Vérifier les champs nécessitant une vérification humaine
    if doc_eval.champs_evalues:
        for field_name, field_eval in doc_eval.champs_evalues.items():
            if field_eval.get('needs_human_review', False):
                review_reason = field_eval.get('review_reason') or f"Champ '{field_name}' nécessite une vérification humaine"
                errors["warnings"].append({
                    "code": "HUMAN_REVIEW_REQUIRED",
                    "message": review_reason,
                    "severity": "warning",
                    "field": field_name,
                    "extracted_value": field_eval.get('extrait'),
                    "expected_value": field_eval.get('attendu')
                })
    
    # Traiter les erreurs de validation Pydantic
    if doc_eval.erreurs:
        for error_msg in doc_eval.erreurs:
            if "validation" in error_msg.lower() or "pydantic" in error_msg.lower():
                errors["errors"].append({
                    "code": "VALIDATION_ERROR",
                    "message": error_msg,
                    "severity": "error"
                })
            elif "red flag" in error_msg.lower() or "qualité" in error_msg.lower() or "non exploitable" in error_msg.lower():
                errors["red_flags"].append({
                    "category": "quality_control",
                    "message": error_msg,
                    "severity": "error"
                })
            else:
                errors["warnings"].append({
                    "code": "EXTRACTION_WARNING",
                    "message": error_msg,
                    "severity": "warning"
                })
    
    # Ajouter les détails si demandé
    if include_details:
        if hasattr(doc_eval, 'qualite_check') and doc_eval.qualite_check:
            errors["quality_check"] = {
                "passed": doc_eval.qualite_check.exploitable if hasattr(doc_eval.qualite_check, 'exploitable') else True,
                "resolution": getattr(doc_eval.qualite_check, 'resolution', None),
                "file_size_kb": getattr(doc_eval.qualite_check, 'taille_fichier_ko', None),
                "red_flag": getattr(doc_eval.qualite_check, 'red_flag', False),
                "categorie": getattr(doc_eval.qualite_check, 'categorie_red_flag', None),
                "commentaire": getattr(doc_eval.qualite_check, 'commentaire_systeme', None)
            }
            
            # Si le contrôle qualité a échoué, ajouter un message explicite
            if hasattr(doc_eval.qualite_check, 'red_flag') and doc_eval.qualite_check.red_flag:
                commentaire = getattr(doc_eval.qualite_check, 'commentaire_systeme', None)
                categorie = getattr(doc_eval.qualite_check, 'categorie_red_flag', 'qualite')
                if commentaire and not any(c.get('message') == commentaire for c in errors["red_flags"]):
                    errors["red_flags"].append({
                        "category": categorie,
                        "message": f"Contrôle qualité échoué: {commentaire}",
                        "severity": "error"
                    })
        
        if doc_eval.precision_document is not None:
            errors["extraction_metrics"] = {
                "precision": doc_eval.precision_document,
                "completion": doc_eval.taux_completion_document,
                "quality_score": doc_eval.score_qualite_document
            }
    
    # Déterminer si des erreurs critiques existent
    if errors["errors"] or errors["red_flags"]:
        errors["has_errors"] = True
    
    # Si des warnings de vérification humaine existent, marquer has_errors comme False
    # (car ce sont des warnings, pas des erreurs bloquantes)
    if errors["warnings"] and not errors["errors"] and not errors["red_flags"]:
        errors["has_errors"] = False
    
    return errors


def format_api_response_with_errors(
    extracted_fields: Dict[str, Any],
    doc_eval: DocumentEvaluation,
    doc_type: str,
    uuid_document: str,
    filename: str
) -> Dict[str, Any]:
    """
    Formate la réponse API avec les erreurs et warnings
    
    Args:
        extracted_fields: Champs extraits (dict)
        doc_eval: DocumentEvaluation avec résultats et erreurs
        doc_type: Type de document
        uuid_document: UUID du document
        filename: Nom du fichier
        
    Returns:
        Dict formaté pour l'API avec structure ExtractedFields
    """
    errors_info = convert_model_errors_to_api_format(doc_eval, include_details=True)
    
    response = {
        "ExtractedFields": {
            "participation": {
                "participation_link_document": {
                    "uuid_document": uuid_document,
                    "doc_type": doc_type,
                    "filename": filename
                },
                "extracted": {
                    "document_type": doc_type,
                    "fields": extracted_fields
                },
                "status": {
                    "is_exploitable": errors_info["is_exploitable"],
                    "has_errors": errors_info["has_errors"]
                }
            }
        }
    }
    
    # Ajouter les erreurs et warnings si présents
    if errors_info["has_errors"] or errors_info["warnings"]:
        response["ExtractedFields"]["participation"]["errors"] = errors_info
    
    return response

