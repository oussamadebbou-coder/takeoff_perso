"""
Extracteur pour Gemini Pro 2.5
Utilise OpenRouter pour accéder au modèle
"""

import os
import logging
import json
import time
from typing import Dict, List
from openai import OpenAI
from openai import APIError, APIConnectionError, APITimeoutError
import httpx

from src.models.base_extractor import BaseExtractor
from src.common.pydantic_schemas import FactureTicketExtraction
from src.common.utils import encode_image_to_base64, encode_file_to_base64
from src.models.extractor_utils import (
    get_schema_from_evaluator,
    parse_model_response,
    build_campaign_prompt
)
from src.models.unified_prompt import build_unified_prompt


logger = logging.getLogger(__name__)


class GeminiPro25Extractor(BaseExtractor):
    """Extracteur utilisant Gemini Pro 2.5 via OpenRouter"""
    
    def __init__(self, model_config: Dict, quality_controller, metrics_evaluator, output_dir: str):
        super().__init__(
            model_name="gemini_pro_2_5",
            model_config=model_config,
            quality_controller=quality_controller,
            metrics_evaluator=metrics_evaluator,
            output_dir=output_dir
        )
        
        # Initialiser le client OpenRouter
        api_key =os.getenv(model_config['openrouter']['api_key_env'])
        if not api_key:
            raise ValueError(f"Clé API non trouvée: {model_config['openrouter']['api_key_env']}")
        
        # Récupérer les paramètres de timeout et retry depuis la config
        model_cfg = model_config['gemini_pro_2_5']
        timeout_seconds = model_cfg.get('timeout_seconds', 45)
        max_retries = model_cfg.get('retry_attempts', 3)
        
        self.client = OpenAI(
            base_url=model_config['openrouter']['api_base'],
            api_key=api_key,
            timeout=timeout_seconds,
            max_retries=max_retries
        )
        
        self.model_id = model_cfg['model_id']
        self.temperature = model_cfg['temperature']
        self.max_tokens = model_cfg['max_tokens']
        self.timeout_seconds = timeout_seconds
        
        # Récupérer le schéma depuis metrics_evaluator
        self.schema_class = get_schema_from_evaluator(metrics_evaluator)
        
        # Schéma dynamique (sera défini lors de l'extraction si fourni)
        self.dynamic_schema_class = None
        
        logger.info(f"Client OpenRouter initialisé pour {self.model_id} (timeout={timeout_seconds}s, max_retries={max_retries})")
    
    def set_dynamic_schema(self, fields: List, schema_name: str = "DynamicExtraction"):
        """
        Définit un schéma dynamique à partir d'une liste de FieldDef
        
        Args:
            fields: Liste de FieldDef ou de noms de champs (str)
            schema_name: Nom du schéma
        """
        from app.schemas import FieldDef
        from src.models.dynamic_schema import create_dynamic_schema
        
        # Si fields est une liste de strings, convertir en FieldDef
        if fields and isinstance(fields[0], str):
            field_defs = [FieldDef(field=field, type="string", is_mandatory=False) for field in fields]
        elif fields and isinstance(fields[0], FieldDef):
            field_defs = fields
        else:
            raise ValueError("fields doit être une liste de FieldDef ou de strings")
        
        self.dynamic_schema_class = create_dynamic_schema(field_defs, schema_name)
        logger.info(f"Schéma dynamique défini: {schema_name} avec {len(field_defs)} champs")
    
    def build_extraction_prompt(
        self, 
        context: Dict = None, 
        num_pages: int = 1,
        fields_to_extract: List[str] = None,
        doc_type: str = None
    ) -> str:
        """
        Construit le prompt d'extraction
        
        Args:
            context: Contexte (optionnel, pour compatibilité)
            num_pages: Nombre de pages
            fields_to_extract: Liste des champs à extraire (prioritaire)
            doc_type: Type de document (prioritaire)
        """
        # Si fields_to_extract est fourni, utiliser le prompt unifié
        if fields_to_extract is not None:
            return build_unified_prompt(
                fields_to_extract=fields_to_extract,
                doc_type=doc_type,
                num_pages=num_pages
            )
        # Sinon, utiliser l'ancienne méthode avec contexte
        if context:
            return build_campaign_prompt(context, self.schema_class, num_pages)
        # Fallback générique
        return build_unified_prompt(fields_to_extract=[], doc_type=doc_type, num_pages=num_pages)


        

    def call_model(self, prompt: str, images_b64: List[str]) -> str:
        """Appelle le modèle via OpenRouter avec retry automatique"""
        
        # Construire les messages avec images
        content = [{"type": "text", "text": prompt}]
        
        for img_b64 in images_b64:
            content.append({
                "type": "image_url",
                "image_url": {
                    "url": f"data:image/png;base64,{img_b64}"
                }
            })
        
        messages = [{"role": "user", "content": content}]
        
        # Retry automatique pour les erreurs "pas de choices"
        max_retries = 2  # 1 tentative initiale + 2 retries = 3 tentatives au total
        retry_delay = 2  # Délai initial entre retries (secondes)
        
        for attempt in range(max_retries + 1):
            try:
                response = self.client.chat.completions.create(
                    model=self.model_id,
                    messages=messages,
                    temperature=self.temperature,
                    max_tokens=self.max_tokens
                )
                
                # Vérifier que la réponse est valide
                if not response or not hasattr(response, 'choices') or not response.choices:
                    error_msg = "Réponse invalide du modèle: pas de choices"
                    # Logger plus d'informations pour debug
                    logger.warning(f"{error_msg} (tentative {attempt + 1}/{max_retries + 1})")
                    if hasattr(response, '__dict__'):
                        logger.debug(f"Structure réponse: {response.__dict__}")
                    
                    # Si c'est la dernière tentative, lever l'erreur
                    if attempt >= max_retries:
                        logger.error(f"{error_msg} - Toutes les tentatives épuisées")
                        raise ValueError(error_msg)
                    
                    # Attendre avant de retry
                    time.sleep(retry_delay * (attempt + 1))  # Backoff exponentiel
                    continue
                
                choice = response.choices[0]
                if not choice or not hasattr(choice, 'message') or not choice.message:
                    error_msg = "Réponse invalide du modèle: pas de message dans choice"
                    logger.warning(f"{error_msg} (tentative {attempt + 1}/{max_retries + 1})")
                    if attempt >= max_retries:
                        logger.error(f"{error_msg} - Toutes les tentatives épuisées")
                        raise ValueError(error_msg)
                    time.sleep(retry_delay * (attempt + 1))
                    continue
                
                content = choice.message.content
                if content is None:
                    error_msg = "Réponse invalide du modèle: content est None"
                    logger.warning(f"{error_msg} (tentative {attempt + 1}/{max_retries + 1})")
                    logger.debug(f"Structure réponse: choices={len(response.choices)}, choice={choice}, message={choice.message}")
                    if attempt >= max_retries:
                        logger.error(f"{error_msg} - Toutes les tentatives épuisées")
                        raise ValueError(error_msg)
                    time.sleep(retry_delay * (attempt + 1))
                    continue
                
                # Succès !
                if attempt > 0:
                    logger.info(f"✓ Succès après {attempt + 1} tentatives")
                return content
            
            except (APIError, APIConnectionError, APITimeoutError) as e:
                error_str = str(e)
                error_type = type(e).__name__
                
                # Détecter les erreurs 403 (Key limit exceeded) - NE PAS RETENTER
                if "403" in error_str or "Key limit exceeded" in error_str or "PermissionDeniedError" in error_type:
                    error_msg = f"Erreur API OpenRouter (403 Key limit exceeded): {e}"
                    logger.error(f"{error_msg} - Limite API dépassée, arrêt immédiat (pas de retry)")
                    raise PermissionError(error_msg) from e
                
                # Détecter les erreurs Cloudflare/503 - RETRY avec délais plus longs
                if "<!DOCTYPE html>" in error_str or "Cloudflare" in error_str or "503" in error_str or "Service Temporarily Unavailable" in error_str:
                    error_msg = "Erreur OpenRouter (503 Service Temporarily Unavailable - Cloudflare)"
                    logger.warning(f"{error_msg} (tentative {attempt + 1}/{max_retries + 1})")
                    if attempt >= max_retries:
                        logger.error(f"{error_msg} - Toutes les tentatives épuisées")
                        raise ConnectionError(error_msg) from e
                    # Backoff exponentiel plus agressif pour 503 (5s, 10s, 20s)
                    wait_time = min(5 * (2 ** attempt), 30)  # Max 30 secondes
                    logger.info(f"⏳ Attente {wait_time}s avant retry...")
                    time.sleep(wait_time)
                    continue
                else:
                    logger.warning(f"Erreur API OpenRouter: {type(e).__name__}: {e} (tentative {attempt + 1}/{max_retries + 1})")
                    if attempt >= max_retries:
                        logger.error(f"Erreur API OpenRouter: {type(e).__name__}: {e} - Toutes les tentatives épuisées")
                        raise
                    time.sleep(retry_delay * (attempt + 1))
                    continue
            
            except (httpx.RequestError, httpx.HTTPStatusError) as e:
                # Erreurs httpx lors de la lecture de la réponse, connexion ou statut HTTP
                # RequestError est la classe de base pour ReadError, ReadTimeout, ConnectError, etc.
                error_str = str(e)
                error_type = type(e).__name__
                
                # Détecter les erreurs 403 (Key limit exceeded) - NE PAS RETENTER
                if "403" in error_str or "Key limit exceeded" in error_str:
                    error_msg = f"Erreur httpx (403 Key limit exceeded): {error_type}"
                    logger.error(f"{error_msg} - Limite API dépassée, arrêt immédiat (pas de retry)")
                    raise PermissionError(error_msg) from e
                
                # Détecter les erreurs Cloudflare/503 - RETRY avec délais plus longs
                if "503" in error_str or "Service Temporarily Unavailable" in error_str or "Cloudflare" in error_str:
                    error_msg = f"Erreur httpx (503 Service Temporarily Unavailable - Cloudflare): {error_type}"
                    logger.warning(f"{error_msg} (tentative {attempt + 1}/{max_retries + 1})")
                    if attempt >= max_retries:
                        logger.error(f"{error_msg} - Toutes les tentatives épuisées")
                        raise ConnectionError(error_msg) from e
                    # Backoff exponentiel plus agressif pour 503 (5s, 10s, 20s)
                    wait_time = min(5 * (2 ** attempt), 30)  # Max 30 secondes
                    logger.info(f"⏳ Attente {wait_time}s avant retry...")
                    time.sleep(wait_time)
                    continue
                else:
                    logger.warning(f"Erreur httpx ({error_type}): {e} (tentative {attempt + 1}/{max_retries + 1})")
                    if attempt >= max_retries:
                        logger.error(f"Erreur httpx ({error_type}): {e} - Toutes les tentatives épuisées")
                        raise ConnectionError(f"Erreur httpx ({error_type}): {e}") from e
                    time.sleep(retry_delay * (attempt + 1))
                    continue
            
            except ValueError as e:
                # Erreurs de validation de réponse - ne pas retry si c'est déjà la dernière tentative
                if attempt >= max_retries:
                    raise
                # Sinon, continuer la boucle pour retry
                time.sleep(retry_delay * (attempt + 1))
                continue
            
            except Exception as e:
                # Autres erreurs inattendues
                error_str = str(e)
                error_type = type(e).__name__
                
                # Détecter les erreurs 403 (Key limit exceeded) - NE PAS RETENTER
                if "403" in error_str or "Key limit exceeded" in error_str or "PermissionDeniedError" in error_type:
                    error_msg = f"Erreur inattendue (403 Key limit exceeded): {error_type}: {e}"
                    logger.error(f"{error_msg} - Limite API dépassée, arrêt immédiat (pas de retry)")
                    raise PermissionError(error_msg) from e
                
                # Détecter les erreurs HTML/Cloudflare/503 dans les exceptions génériques
                if "<!DOCTYPE html>" in error_str or "Cloudflare" in error_str or "503" in error_str or "Service Temporarily Unavailable" in error_str:
                    error_msg = "Erreur OpenRouter (503 Service Temporarily Unavailable - Cloudflare)"
                    logger.warning(f"{error_msg} (tentative {attempt + 1}/{max_retries + 1})")
                    if attempt >= max_retries:
                        logger.error(f"{error_msg} - Toutes les tentatives épuisées")
                        raise ConnectionError(error_msg) from e
                    # Backoff exponentiel plus agressif pour 503
                    wait_time = min(5 * (2 ** attempt), 30)  # Max 30 secondes
                    logger.info(f"⏳ Attente {wait_time}s avant retry...")
                    time.sleep(wait_time)
                    continue
                else:
                    logger.warning(f"Erreur inattendue: {type(e).__name__}: {e} (tentative {attempt + 1}/{max_retries + 1})")
                    if attempt >= max_retries:
                        logger.error(f"Erreur inattendue: {type(e).__name__}: {e} - Toutes les tentatives épuisées")
                        raise
                    time.sleep(retry_delay * (attempt + 1))
                    continue
        
        # Ne devrait jamais arriver ici, mais au cas où
        raise ValueError("Échec après toutes les tentatives de retry")
    
    def parse_response(self, response: str, context: Dict = None, schema_class=None) -> FactureTicketExtraction:
        """
        Parse la réponse JSON du modèle avec le schéma approprié
        
        Args:
            response: Réponse JSON du modèle
            context: Contexte optionnel
            schema_class: Schéma à utiliser (prioritaire sur dynamic_schema_class et schema_class)
        """
        # Utiliser le schéma fourni, ou le schéma dynamique, ou le schéma par défaut
        schema_to_use = schema_class or self.dynamic_schema_class or self.schema_class
        return parse_model_response(response, schema_to_use, context)
    
    def extract_from_single_image(self, image_path: str, context: Dict) -> FactureTicketExtraction:
        """Extraction d'une seule image (PNG ou fichier original)"""
        
        # Détecter si c'est un PDF ou une image
        is_pdf = image_path.lower().endswith('.pdf')
        
        # Encoder l'image (convertit PDF en mémoire si nécessaire)
        if is_pdf:
            images_b64 = encode_file_to_base64(image_path, is_pdf=True, dpi=300)
            image_b64 = images_b64[0] if images_b64 else None
        else:
            # Si c'est déjà un PNG, utiliser encode_image_to_base64 (plus rapide)
            if image_path.lower().endswith('.png'):
                image_b64 = encode_image_to_base64(image_path)
            else:
                # Image JPG/JPEG - encoder directement
                images_b64 = encode_file_to_base64(image_path, is_pdf=False)
                image_b64 = images_b64[0] if images_b64 else None
        
        if not image_b64:
            raise ValueError(f"Impossible d'encoder l'image: {image_path}")
        
        # Construire le prompt
        prompt = self.build_extraction_prompt(context, num_pages=1)
        
        # Appeler le modèle
        response = self.call_model(prompt, [image_b64])
        
        # Parser et retourner avec le context
        return self.parse_response(response, context)
    
    def extract_from_base64_images(self, images_b64: List[str], context: Dict) -> FactureTicketExtraction:
        """
        Extrait les données directement depuis des images base64 déjà préprocessées.
        Cette méthode est utilisée après le contrôle qualité pour éviter le double preprocessing.
        """
        if not images_b64:
            raise ValueError("Aucune image base64 fournie")
        
        # Construire le prompt
        prompt = self.build_extraction_prompt(context, num_pages=len(images_b64))
        
        # Appeler le modèle avec les images base64 déjà préparées
        response = self.call_model(prompt, images_b64)
        
        # Parser et retourner avec le context
        return self.parse_response(response, context)
    
    def extract_from_multiple_images(self, image_paths: List[str], context: Dict) -> FactureTicketExtraction:
        """Extraction de plusieurs images (document multi-pages ou PDF)"""
        
        # Si c'est un seul fichier PDF, utiliser encode_file_to_base64
        if len(image_paths) == 1 and image_paths[0].lower().endswith('.pdf'):
            images_b64 = encode_file_to_base64(image_paths[0], is_pdf=True, dpi=300)
        else:
            # Encoder toutes les images (PNG ou autres)
            images_b64 = []
            for path in image_paths:
                if path.lower().endswith('.pdf'):
                    # PDF - convertir en mémoire
                    pdf_images = encode_file_to_base64(path, is_pdf=True, dpi=300)
                    images_b64.extend(pdf_images)
                elif path.lower().endswith('.png'):
                    # PNG - encoder directement
                    images_b64.append(encode_image_to_base64(path))
                else:
                    # Autre format image - encoder
                    img_list = encode_file_to_base64(path, is_pdf=False)
                    images_b64.extend(img_list)
        
        if not images_b64:
            raise ValueError(f"Impossible d'encoder les images: {image_paths}")
        
        # Construire le prompt
        prompt = self.build_extraction_prompt(context, num_pages=len(images_b64))
        
        # Appeler le modèle avec toutes les images
        response = self.call_model(prompt, images_b64)
        
        # Parser et retourner avec le context
        return self.parse_response(response, context)
    
    def estimate_cost(self, num_pages: int) -> float:
        """
        Estime le coût pour Gemini Pro 2.5
        Estimation approximative basée sur les pricing OpenRouter
        """
        # Prix approximatif: ~0.003€ par image (plus cher mais plus performant)
        cost_per_page = 0.003
        return cost_per_page * num_pages


def main():
    """Point d'entrée pour exécution standalone"""
    import sys
    import argparse
    from src.common.utils import load_yaml_config, setup_logging
    from src.common.quality_control import QualityController
    from src.common.evaluation_metrics import MetricsEvaluator
    
    parser = argparse.ArgumentParser(description="Évaluation Gemini Pro 2.5")
    parser.add_argument("--campaign", required=True, help="ID de la campagne")
    parser.add_argument("--config-dir", default="config", help="Répertoire de configuration")
    parser.add_argument("--output-dir", default="results/gemini_pro_2_5", help="Répertoire de sortie")
    parser.add_argument("--verbose", action="store_true", help="Mode verbose")
    
    args = parser.parse_args()
    
    # Setup logging
    log_file = f"logs/gemini_pro_2_5_{args.campaign}.log"
    logger = setup_logging(log_file, level=logging.DEBUG if args.verbose else logging.INFO)
    
    logger.info("="*60)
    logger.info(f"ÉVALUATION GEMINI PRO 2.5 - Campagne {args.campaign}")
    logger.info("="*60)
    
    # Charger les configurations
    models_config = load_yaml_config(f"{args.config_dir}/models_config.yaml")
    eval_config = load_yaml_config(f"{args.config_dir}/evaluation_config.yaml")
    
    # Initialiser les composants
    quality_controller = QualityController(
        config=eval_config['quality_control'],
        red_flags_dir=f"{args.output_dir}/red_flags",
        use_llm_check=False  # Désactiver pour l'instant
    )
    
    metrics_evaluator = MetricsEvaluator(eval_config['evaluation'])
    
    # Initialiser l'extracteur
    extractor = GeminiPro25Extractor(
        model_config=models_config,
        quality_controller=quality_controller,
        metrics_evaluator=metrics_evaluator,
        output_dir=args.output_dir
    )
    
    # TODO: Charger les documents et lancer l'évaluation
    # Ce sera fait dans le script principal
    
    logger.info("Extracteur initialisé avec succès")
    logger.info(f"Résultats seront sauvegardés dans: {args.output_dir}")


if __name__ == "__main__":
    main()
