"""
Script principal d'évaluation pour la campagne Nathan
Orchestre: préparation → conversion → contrôle qualité → extraction → évaluation
"""

import sys
import os
import argparse
import logging
from datetime import datetime

# Ajouter le répertoire parent au path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../..')))

from src.common.utils import load_yaml_config, setup_logging, save_json, save_jsonl
from src.common.preprocessing import DocumentConverter
from src.common.quality_control import QualityController
from src.common.evaluation_metrics import MetricsEvaluator
from src.common.pydantic_schemas import DocumentInfo
from src.evaluation.data_preparation_nathan import prepare_evaluation_data


def run_evaluation_nathan(
    model_name: str,
    csv_path: str,
    uploads_dir: str,
    config_dir: str,
    output_dir: str,
    converted_png_dir: str,
    optimized_module_path: str = None,
    verbose: bool = False
):
    """
    Exécute l'évaluation complète pour un modèle - Campagne Nathan
    
    Args:
        model_name: Nom du modèle (gemini_flash_2_0, gemini_flash_2_5, gemini_pro_2_5, *_dspy)
        csv_path: Chemin vers le CSV Nathan
        uploads_dir: Répertoire des fichiers uploadés
        config_dir: Répertoire de configuration
        output_dir: Répertoire de sortie des résultats
        converted_png_dir: Répertoire pour les PNG convertis
        optimized_module_path: Chemin vers module DSPy optimisé (optionnel)
        verbose: Mode verbose
    """
    # Setup logging
    log_file = f"logs/{model_name}_nathan_evaluation_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
    logger = setup_logging(log_file, level=logging.DEBUG if verbose else logging.INFO)
    
    logger.info("="*80)
    logger.info(f"ÉVALUATION NATHAN - {model_name.upper()}")
    logger.info("="*80)
    logger.info(f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    logger.info(f"Campagne: Nathan (jeux éducatifs)")
    logger.info(f"CSV: {csv_path}")
    logger.info(f"Output: {output_dir}")
    if optimized_module_path:
        logger.info(f"Module DSPy optimisé: {optimized_module_path}")
    logger.info("="*80)
    
    # Charger les configurations
    logger.info("\n1. CHARGEMENT DES CONFIGURATIONS")
    models_config = load_yaml_config(f"{config_dir}/models_config.yaml")
    eval_config = load_yaml_config(f"{config_dir}/evaluation_config.yaml")
    logger.info("✓ Configurations chargées")
    
    # Préparer les données depuis le CSV Nathan
    logger.info("\n2. PRÉPARATION DES DONNÉES NATHAN")
    documents_raw, ground_truths = prepare_evaluation_data(csv_path, uploads_dir)
    logger.info(f"✓ {len(documents_raw)} documents Nathan à traiter")
    
    # Convertir tous les documents en PNG
    logger.info("\n3. CONVERSION DES DOCUMENTS EN PNG")
    converter = DocumentConverter(
        output_dir=converted_png_dir,
        dpi=eval_config['conversion']['dpi'],
        normalize=eval_config['conversion']['normalize'],
        max_dimension=eval_config['conversion']['max_dimension']
    )
    
    documents_info = converter.batch_convert_documents(documents_raw)
    logger.info(f"✓ {len(documents_info)} documents convertis")
    
    # Sauvegarder le mapping de conversion
    mapping_file = os.path.join(converted_png_dir, "conversion_mapping_nathan.json")
    converter.save_conversion_mapping(mapping_file, "nathan")
    logger.info(f"✓ Mapping sauvegardé: {mapping_file}")
    
    # Contrôle qualité sur tous les PNG
    logger.info("\n4. CONTRÔLE QUALITÉ DES IMAGES")
    quality_controller = QualityController(
        config=eval_config['quality_control'],
        red_flags_dir=f"{output_dir}/red_flags",
        use_llm_check=False
    )
    
    # Collecter toutes les images à contrôler
    all_images = []
    for doc_info in documents_info:
        all_images.extend(doc_info.pages_png)
    
    quality_checks = quality_controller.batch_check_quality(all_images)
    
    # Mapper les checks aux documents
    quality_map = {check.image_path: check for check in quality_checks}
    
    # Mettre à jour documents_info avec les checks
    documents_exploitables = []
    for doc_info in documents_info:
        # Vérifier si toutes les pages sont exploitables
        all_pages_ok = all(
            quality_map.get(page, None) and quality_map[page].exploitable 
            for page in doc_info.pages_png
        )
        
        if all_pages_ok:
            documents_exploitables.append(doc_info)
    
    logger.info(f"✓ {len(documents_exploitables)}/{len(documents_info)} documents exploitables")
    
    # Initialiser l'extracteur selon le modèle
    logger.info(f"\n5. INITIALISATION DE L'EXTRACTEUR {model_name.upper()}")
    
    metrics_evaluator = MetricsEvaluator(eval_config['evaluation'])
    
    # Initialiser l'extracteur selon le modèle
    if model_name == "gemini_flash_2_0":
        from src.models.gemini_flash_2_0 import GeminiFlash20Extractor
        ExtractorClass = GeminiFlash20Extractor
        extractor_kwargs = {}
        
    elif model_name == "gemini_flash_2_5":
        from src.models.gemini_flash_2_5 import GeminiFlash25Extractor
        ExtractorClass = GeminiFlash25Extractor
        extractor_kwargs = {}
        
    elif model_name == "gemini_pro_2_5":
        from src.models.gemini_pro_2_5 import GeminiPro25Extractor
        ExtractorClass = GeminiPro25Extractor
        extractor_kwargs = {}
        
    # === MODÈLES DSPY ===
    elif model_name == "gemini_flash_2_0_dspy":
        from src.models.gemini_flash_2_0_dspy import GeminiFlash20DSPyExtractor
        ExtractorClass = GeminiFlash20DSPyExtractor
        extractor_kwargs = {"optimized_module_path": optimized_module_path}
        
    elif model_name == "gemini_flash_2_5_dspy":
        from src.models.gemini_flash_2_5_dspy import GeminiFlash25DSPyExtractor
        ExtractorClass = GeminiFlash25DSPyExtractor
        extractor_kwargs = {"optimized_module_path": optimized_module_path}
        
    elif model_name == "gemini_pro_2_5_dspy":
        from src.models.gemini_pro_2_5_dspy import GeminiPro25DSPyExtractor
        ExtractorClass = GeminiPro25DSPyExtractor
        extractor_kwargs = {"optimized_module_path": optimized_module_path}
        
    else:
        raise ValueError(f"Modèle inconnu: {model_name}")
    
    # Instancier l'extracteur avec les kwargs appropriés
    extractor = ExtractorClass(
        model_config=models_config,
        quality_controller=quality_controller,
        metrics_evaluator=metrics_evaluator,
        output_dir=output_dir,
        **extractor_kwargs
    )
    
    logger.info(f"✓ Extracteur {model_name} initialisé")
    
    # Extraction et évaluation
    logger.info(f"\n6. EXTRACTION ET ÉVALUATION")
    logger.info(f"Traitement de {len(documents_exploitables)} documents Nathan...")
    
    context = {
        'campagne_id': 'nathan',
        'nom_campagne': 'Jeux éducatifs Nathan',
        'type_operation': 'remboursement',
        'produits': 'jeux éducatifs Nathan'
    }
    
    campagne_eval = extractor.process_campaign(
        documents=documents_exploitables,
        ground_truths=ground_truths,
        context=context
    )
    
    # Sauvegarder les résultats
    logger.info(f"\n7. SAUVEGARDE DES RÉSULTATS")
    extractor.save_results(campagne_eval)
    
    # Afficher le résumé final
    logger.info("\n" + "="*80)
    logger.info("RÉSUMÉ FINAL - NATHAN")
    logger.info("="*80)
    logger.info(f"Modèle: {model_name}")
    logger.info(f"Documents traités: {len(documents_exploitables)}")
    logger.info(f"Précision globale: {campagne_eval.precision_globale:.2%}")
    logger.info(f"Taux d'exploitabilité: {campagne_eval.taux_exploitabilite:.2%}")
    logger.info(f"Coût total: {campagne_eval.cout_total_inference:.4f}€")
    logger.info(f"Coût moyen/document: {campagne_eval.cout_moyen_par_document:.4f}€")
    logger.info(f"Temps total: {campagne_eval.temps_traitement_total_ms/1000:.1f}s")
    logger.info("="*80)
    
    logger.info(f"\n✓ Évaluation Nathan terminée avec succès!")
    logger.info(f"Résultats disponibles dans: {output_dir}")


def main():
    """Point d'entrée principal"""
    parser = argparse.ArgumentParser(
        description="Évaluation d'un modèle sur la campagne Nathan"
    )
    
    parser.add_argument(
        "--model",
        required=True,
        choices=[
            "gemini_flash_2_0", "gemini_flash_2_5", "gemini_pro_2_5",
            "gemini_flash_2_0_dspy", "gemini_flash_2_5_dspy", "gemini_pro_2_5_dspy"
        ],
        help="Modèle à utiliser (avec ou sans DSPy)"
    )
    
    parser.add_argument(
        "--optimized-module",
        default=None,
        help="Chemin vers le module DSPy optimisé (optionnel)"
    )
    
    parser.add_argument(
        "--csv",
        required=True,
        help="Chemin vers le CSV Nathan (df_nathan_evaluation.csv)"
    )
    
    parser.add_argument(
        "--uploads-dir",
        required=True,
        help="Répertoire contenant les fichiers uploadés"
    )
    
    parser.add_argument(
        "--config-dir",
        default="config",
        help="Répertoire de configuration"
    )
    
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Répertoire de sortie (par défaut: results/{model}/nathan)"
    )
    
    parser.add_argument(
        "--converted-png-dir",
        default="data/converted_png/nathan",
        help="Répertoire pour les PNG convertis"
    )
    
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Mode verbose"
    )
    
    args = parser.parse_args()
    
    # Définir output_dir par défaut
    if args.output_dir is None:
        args.output_dir = f"results/{args.model}/nathan"
    
    # Exécuter l'évaluation
    run_evaluation_nathan(
        model_name=args.model,
        csv_path=args.csv,
        uploads_dir=args.uploads_dir,
        config_dir=args.config_dir,
        output_dir=args.output_dir,
        converted_png_dir=args.converted_png_dir,
        optimized_module_path=args.optimized_module,
        verbose=args.verbose
    )


if __name__ == "__main__":
    main()