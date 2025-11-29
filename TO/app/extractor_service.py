"""
Service d'extraction pour l'API
Encapsule l'initialisation et l'utilisation du modèle Gemini Pro 2.5
"""

import os
import sys
import logging
import tempfile
from pathlib import Path
from typing import Dict, Any, Optional, List

# Charger les variables d'environnement depuis .env
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    # Si python-dotenv n'est pas installé, essayer de charger manuellement
    env_file = Path(__file__).parent.parent / '.env'
    if env_file.exists():
        with open(env_file, 'r') as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#') and '=' in line:
                    key, value = line.split('=', 1)
                    os.environ[key.strip()] = value.strip()

# Ajouter le répertoire racine au path pour les imports
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.models.gemini_pro_2_5 import GeminiPro25Extractor
from src.common.quality_control import QualityController
from src.common.evaluation_metrics import MetricsEvaluator
from src.common.pydantic_schemas import DocumentInfo, DocumentEvaluation
from src.common.utils import load_yaml_config, encode_file_to_base64, encode_image_to_base64
from src.models.dynamic_schema import create_schema_from_doc_def
from src.models.api_error_converter import format_api_response_with_errors
from src.common.production_human_review import detect_human_review_required
from app.schemas import DocDef
from app.normalization import normalize_extracted_fields

logger = logging.getLogger(__name__)


class ExtractorService:
    """Service pour gérer l'extraction de documents avec Gemini Pro 2.5"""
    

    def __init__(
        self, 
        config_dir: str = None, 
        output_dir: str = "app/results",
        enable_normalization: bool = True
    ):
        """
        Initialise le service d'extraction

        Args:
            config_dir: Répertoire contenant les fichiers de configuration
                (par défaut: dossier "config" à la racine du projet, sinon app/)
            output_dir: Répertoire pour sauvegarder les résultats
            enable_normalization: Si True, normalise les champs extraits (civilité, pays, etc.)
        """
        # Déterminer le répertoire de configuration
        if config_dir is None:
            app_dir = Path(__file__).parent
            project_root = PROJECT_ROOT
            root_config = project_root / "config"
            if (root_config / "models_config.yaml").exists():
                # Cas recommandé : fichiers dans ./config/
                self.config_dir = root_config
            else:
                # Fallback : fichiers à côté de extractor_service.py (comportement historique)
                self.config_dir = app_dir
        else:
            self.config_dir = Path(config_dir)

        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.enable_normalization = enable_normalization

        # Charger les configurations
        models_config = load_yaml_config(str(self.config_dir / "models_config.yaml"))
        eval_config = load_yaml_config(str(self.config_dir / "evaluation_config.yaml"))

        # Initialiser le contrôleur de qualité
        self.quality_controller = QualityController(
            config=eval_config.get('quality_control', {}),
            red_flags_dir=str(self.output_dir / 'red_flags'),
            use_llm_check=False  # Désactiver pour l'API
        )

        # Initialiser l'évaluateur de métriques (sans schéma fixe pour schémas dynamiques)
        metrics_evaluator = MetricsEvaluator(
            config=eval_config.get('evaluation', {}),
            schema_class=None  # Schéma sera défini dynamiquement
        )

        # Initialiser l'extracteur
        self.extractor = GeminiPro25Extractor(
            model_config=models_config,
            quality_controller=self.quality_controller,
            metrics_evaluator=metrics_evaluator,
            output_dir=str(self.output_dir)
        )

        # Stocker la config pour la détection de vérification humaine
        self.eval_config = eval_config

        logger.info("✅ Service d'extraction initialisé")

    async def extract_from_upload(
        self,
        file,  # FastAPI UploadFile
        doc_def: DocDef,
        uuid_operation: str,
        uuid_participant: str,
        doc_type: str
    ) -> Dict[str, Any]:
        """
        Extrait les données d'un fichier uploadé
        
        Args:
            file: Fichier uploadé (FastAPI UploadFile)
            doc_def: Définition du document (DocDef) contenant les champs à extraire
            uuid_operation: UUID de l'opération
            uuid_participant: UUID du participant
            doc_type: Type de document
            
        Returns:
            Dict formaté pour l'API avec structure ExtractedFields
        """
        uuid_document = None
        temp_file_path = None
        
        try:
            # Créer un schéma dynamique depuis le DocDef
            schema_class = create_schema_from_doc_def(doc_def)
            self.extractor.set_dynamic_schema(doc_def.fields, schema_name=schema_class.__name__)
            
            # Sauvegarder le fichier temporairement
            file_extension = Path(file.filename).suffix.lower() if file.filename else '.pdf'
            with tempfile.NamedTemporaryFile(delete=False, suffix=file_extension) as temp_file:
                content = await file.read()
                temp_file.write(content)
                temp_file_path = temp_file.name
            
            # Générer un UUID pour le document
            import uuid as uuid_lib
            uuid_document = uuid_lib.uuid4().hex
            
            # Encoder le fichier en base64
            is_pdf = file_extension == '.pdf'
            if is_pdf:
                images_b64 = encode_file_to_base64(temp_file_path, is_pdf=True, dpi=300)
            else:
                # Image - encoder directement
                if file_extension == '.png':
                    images_b64 = [encode_image_to_base64(temp_file_path)]
                else:
                    images_b64 = encode_file_to_base64(temp_file_path, is_pdf=False)
            
            if not images_b64:
                raise ValueError(f"Impossible d'encoder le fichier: {file.filename}")
            
            # Extraire les noms de champs pour le prompt
            fields_to_extract = [field.field for field in doc_def.fields]
            
            # Effectuer le contrôle qualité et l'extraction avec les images base64
            from src.common.pydantic_schemas import DocumentEvaluation, ImageQualityCheck
            from datetime import datetime
            
            # Étape 1: Contrôle qualité sur chaque image base64
            quality_checks = []
            exploitable_base64 = []
            
            for idx, img_b64 in enumerate(images_b64):
                if not img_b64:
                    continue
                
                # Contrôle qualité depuis base64
                check = self.quality_controller.check_image_quality_from_base64(
                    img_b64, 
                    file.filename or f"page_{idx+1}"
                )
                quality_checks.append(check)
                
                if check.exploitable:
                    exploitable_base64.append(img_b64)
            
            # Créer le DocumentEvaluation
            doc_eval = DocumentEvaluation(
                document_id=uuid_document,
                participation_id=uuid_participant,
                type_document=doc_type,
                nombre_pages=len(images_b64),
                exploitable=len(exploitable_base64) == len(images_b64) and len(exploitable_base64) > 0,
                red_flag=len(exploitable_base64) == 0 or len(exploitable_base64) < len(images_b64),
                qualite_check=quality_checks[0] if quality_checks else None
            )
            
            # Si aucune image exploitable, rejeter immédiatement
            if not exploitable_base64:
                doc_eval.exploitable = False
                doc_eval.red_flag = True
                rejection_reason = "Aucune page exploitable"
                if quality_checks:
                    rejection_reason = quality_checks[0].commentaire_systeme or rejection_reason
                doc_eval.erreurs.append(f"Document non exploitable (échec contrôle qualité - {rejection_reason})")
                
                # Formater la réponse avec erreur de contrôle qualité
                return format_api_response_with_errors(
                    extracted_fields={},
                    doc_eval=doc_eval,
                    doc_type=doc_type,
                    uuid_document=uuid_document,
                    filename=file.filename or "document"
                )
            
            # Étape 2: Extraction avec le modèle (seulement si exploitable)
            try:
                # Construire le prompt unifié
                prompt = self.extractor.build_extraction_prompt(
                    fields_to_extract=fields_to_extract,
                    doc_type=doc_type,
                    num_pages=len(exploitable_base64)
                )
                
                # Appeler le modèle avec les images exploitables
                response = self.extractor.call_model(prompt, exploitable_base64)
                
                # Parser la réponse avec le schéma dynamique
                extracted_obj = self.extractor.parse_response(response, schema_class=schema_class)
                
                # Convertir l'objet Pydantic en dict
                extracted_fields = extracted_obj.model_dump(exclude_none=False)
                
                # Normaliser les champs extraits si l'option est activée
                if self.enable_normalization:
                    field_definitions = [
                        {"field": field.field, "type": field.type}
                        for field in doc_def.fields
                    ]
                    extracted_fields = normalize_extracted_fields(
                        extracted_fields,
                        field_definitions=field_definitions
                    )
                    logger.debug(f"Normalisation appliquée sur {len(extracted_fields)} champs")
                
                doc_eval.donnees_extraites = extracted_fields
                
                # Étape 3: Détection de vérification humaine (production, sans ground truth)
                # Détecter les cas nécessitant une vérification humaine
                human_review_warnings = detect_human_review_required(
                    extracted_fields=extracted_fields,
                    doc_type=doc_type,
                    field_definitions=doc_def.fields,
                    config=self.eval_config
                )
                
                # Ajouter les warnings dans champs_evalues pour qu'ils soient formatés par api_error_converter
                if human_review_warnings and not doc_eval.champs_evalues:
                    doc_eval.champs_evalues = {}
                
                for warning in human_review_warnings:
                    field_name = warning.get('field', 'general')
                    if field_name not in doc_eval.champs_evalues:
                        doc_eval.champs_evalues[field_name] = {
                            'needs_human_review': True,
                            'review_reason': warning.get('message', 'Vérification humaine requise'),
                            'extrait': extracted_fields.get(field_name) if field_name != 'general' else None
                        }
                # Étape 4 : contrôle des champs obligatoires + taux de complétion
                # -------------------------------------------------------------
                # 1) Récupérer la liste des champs obligatoires depuis la définition du doc
                mandatory_fields = [
                    f.field for f in doc_def.fields
                    if getattr(f, "is_mandatory", False)
                ]

                # 2) On ignore product_references pour le calcul du taux
                simple_fields = {
                    k: v for k, v in extracted_fields.items()
                    if k != "product_references"
                }

                # 3) Champs obligatoires manquants (None, "", [], {})
                missing_mandatory = [
                    name for name in mandatory_fields
                    if not simple_fields.get(name)
                ]

                # 4) Taux de complétion global sur les champs simples
                filled = sum(
                    1 for v in simple_fields.values()
                    if v not in (None, "", [], {})
                )
                total = len(simple_fields) or 1
                completion_rate = filled / total

                # Seuil configurable dans evaluation_config.yaml
                min_completion_rate = (
                    self.eval_config.get("evaluation", {})
                    .get("min_completion_rate", 0.7)  # défaut : 70%
                )


                # 5) Gestion des cas de complétion / champs obligatoires
                # ------------------------------------------------------
                # 🟥 CAS 2 : champs obligatoires manquants → NON EXPLOITABLE
                if missing_mandatory:
                    doc_eval.exploitable = False
                    doc_eval.red_flag = True

                    reason_parts = [
                        "champs obligatoires manquants: " + ", ".join(missing_mandatory)
                    ]
                    # On peut mentionner le taux de complétion à titre informatif,
                    # mais on ne dira PAS "échec contrôle qualité" ici.
                    if completion_rate < min_completion_rate:
                        reason_parts.append(
                            f"taux de complétion trop bas ({completion_rate:.0%} < {min_completion_rate:.0%})"
                        )

                    doc_eval.erreurs.append(
                        "Document non exploitable (" + " ; ".join(reason_parts) + ")"
                    )

                    # On marque aussi ces champs dans champs_evalues pour les dashboards / front
                    if not doc_eval.champs_evalues:
                        doc_eval.champs_evalues = {}
                    for name in missing_mandatory:
                        if name not in doc_eval.champs_evalues:
                            doc_eval.champs_evalues[name] = {
                                "needs_human_review": True,
                                "review_reason": "Champ obligatoire manquant",
                                "extrait": simple_fields.get(name),
                            }

                # 🟡 CAS 3 : pas d'obligatoires manquants, mais complétion < seuil → REVUE HUMAINE
                elif completion_rate < min_completion_rate:
                    # Le document reste exploitable,
                    # mais on signale une vérification humaine nécessaire.
                    if not doc_eval.champs_evalues:
                        doc_eval.champs_evalues = {}

                    doc_eval.champs_evalues["general"] = {
                        "needs_human_review": True,
                        "review_reason": (
                            f"Taux de complétion trop bas "
                            f"({completion_rate:.0%} < {min_completion_rate:.0%})"
                        ),
                        "extrait": None,
                    }
            except Exception as e:
                logger.error(f"Erreur lors de l'extraction: {e}", exc_info=True)
                doc_eval.exploitable = False
                doc_eval.erreurs.append(f"Erreur lors de l'extraction: {str(e)}")
                extracted_fields = {}
            
            # Formater la réponse API avec les erreurs et warnings complets
            return format_api_response_with_errors(
                extracted_fields=extracted_fields,
                doc_eval=doc_eval,
                doc_type=doc_type,
                uuid_document=uuid_document,
                filename=file.filename or "document"
            )
            
        except Exception as e:
            logger.error(f"Erreur lors de l'extraction: {e}", exc_info=True)
            
            # Créer une réponse d'erreur
            error_response = {
                "ExtractedFields": {
                    "participation": {
                        "participation_link_document": {
                            "uuid_document": uuid_document or "unknown",
                            "doc_type": doc_type,
                            "filename": file.filename or "document"
                        },
                        "extracted": {
                            "document_type": doc_type,
                            "fields": {}
                        },
                        "status": {
                            "is_exploitable": False,
                            "has_errors": True
                        },
                        "errors": {
                            "has_errors": True,
                            "is_exploitable": False,
                            "errors": [{
                                "code": "EXTRACTION_ERROR",
                                "message": str(e),
                                "severity": "error"
                            }],
                            "warnings": [],
                            "red_flags": []
                        }
                    }
                }
            }
            return error_response
            
        finally:
            # Nettoyer le fichier temporaire
            if temp_file_path and os.path.exists(temp_file_path):
                try:
                    os.unlink(temp_file_path)
                except Exception as e:
                    logger.warning(f"Impossible de supprimer le fichier temporaire {temp_file_path}: {e}")


# Instance globale du service (singleton)
_extractor_service: Optional[ExtractorService] = None


def get_extractor_service(enable_normalization: bool = True) -> ExtractorService:
    """
    Récupère ou crée l'instance du service d'extraction (singleton)
    
    Args:
        enable_normalization: Si True, active la normalisation des champs extraits
    """
    global _extractor_service
    if _extractor_service is None:
        _extractor_service = ExtractorService(enable_normalization=enable_normalization)
    return _extractor_service

