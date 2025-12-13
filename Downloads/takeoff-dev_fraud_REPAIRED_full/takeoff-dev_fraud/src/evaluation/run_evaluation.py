"""
Script principal d'évaluation - Version multi-campagnes
Utilise CampaignEvaluator pour supporter toutes les campagnes
"""

import argparse
import logging
import os
import sys
from datetime import datetime
from pathlib import Path
import pandas as pd
from dotenv import load_dotenv

# Charger les variables d'environnement depuis .env
env_path = Path(__file__).parent.parent.parent / '.env'
if env_path.exists():
    load_dotenv(env_path)

# Ajouter le répertoire racine au path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from src.evaluation.campaign_evaluator import create_evaluator
from src.common.campaign_config import list_campaigns, get_all_models, get_csv_to_schema_mapping
from src.common import utils


def setup_logging(campaign: str, model: str, use_dspy: bool):
    """Configure le logging."""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    model_suffix = f"{model}_dspy" if use_dspy else model
    log_filename = f"logs/{model_suffix}_{campaign}_evaluation_{timestamp}.log"
    
    # Créer le dossier logs s'il n'existe pas
    Path("logs").mkdir(exist_ok=True)
    
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler(log_filename),
            logging.StreamHandler()
        ]
    )
    
    return logging.getLogger(__name__)


def main():
    parser = argparse.ArgumentParser(
        description="Évaluation d'extraction de données - Multi-campagnes"
    )
    
    # Arguments principaux
    parser.add_argument(
        "--campaign",
        required=True,
        choices=list_campaigns(),
        help="Campagne à évaluer"
    )
    
    parser.add_argument(
        "--model",
        required=True,
        choices=get_all_models(include_dspy=False),
        help="Modèle à utiliser"
    )
    
    parser.add_argument(
        "--use-dspy",
        action="store_true",
        help="Utiliser DSPy pour l'optimisation"
    )
    
    # Arguments optionnels
    parser.add_argument(
        "--image-column",
        type=str,
        default=None,
        help="Override de la colonne contenant les images (optionnel)"
    )
    
    parser.add_argument(
        "--max-documents",
        type=int,
        default=None,
        help="Nombre maximum de documents à évaluer (pour tests)"
    )
    
    parser.add_argument(
        "--skip-conversion",
        action="store_true",
        help="Sauter la conversion PDF->PNG (si déjà fait)"
    )
    
    args = parser.parse_args()
    
    # Setup logging
    logger = setup_logging(args.campaign, args.model, args.use_dspy)
    
    logger.info("="*60)
    logger.info("DÉMARRAGE ÉVALUATION")
    logger.info("="*60)
    logger.info(f"Campagne: {args.campaign}")
    logger.info(f"Modèle: {args.model}")
    logger.info(f"DSPy: {args.use_dspy}")
    if args.image_column:
        logger.info(f"Colonne image (override): {args.image_column}")
    logger.info("="*60)
    
    try:
        # Créer l'évaluateur
        logger.info("\n📋 Création de l'évaluateur...")
        evaluator = create_evaluator(
            campaign=args.campaign,
            model=args.model,
            use_dspy=args.use_dspy,
            image_column=args.image_column
        )
        
        # Afficher les infos
        info = evaluator.get_info()
        logger.info("\n✓ Configuration:")
        for key, value in info.items():
            logger.info(f"  {key}: {value}")
        
        # Étape 1: Charger les données
        logger.info("\n📊 Chargement des données...")
        df = pd.read_csv(evaluator.csv_path, na_values=['\\N', 'NULL', '', 'nan', 'NaN', 'N/A', 'n/a'])
        # Supprimer la colonne "Unnamed: 0" si elle existe (générée par pandas lors de la sauvegarde avec index)
        if 'Unnamed: 0' in df.columns:
            df = df.drop(columns=['Unnamed: 0'])
            logger.debug("✓ Colonne 'Unnamed: 0' supprimée")
        logger.info(f"✓ {len(df)} documents chargés")
        
        # Si max_documents est défini, on chargera tous les documents pour permettre
        # la validation jusqu'à atteindre l'objectif (certains documents peuvent être rejetés)
        # La limitation se fera dans process_campaign via target_validated_documents
        target_validated = args.max_documents if args.max_documents else 40
        if args.max_documents and args.max_documents < len(df):
            logger.info(f"📊 Mode objectif: {target_validated} documents validés")
            logger.info(f"   Chargement de TOUS les documents ({len(df)} documents) pour permettre la validation...")
            # Ne pas limiter df ici, laisser tous les documents pour la validation
        elif args.max_documents and args.max_documents >= len(df):
            logger.info(f"📊 Traitement de TOUS les documents ({len(df)} documents)...")
        
        # Étape 2: Utiliser directement les fichiers originaux (plus de conversion PNG préalable)
        logger.info("\n📄 Utilisation des fichiers originaux (sans conversion PNG préalable)...")
        
        # Étape 3: Préparer les données d'évaluation
        logger.info("\n🎯 Préparation des données d'évaluation...")
        
        eval_data = []
        image_column = evaluator.config['image_column']
        uploads_dir = Path('data/uploads') / args.campaign
        
        if image_column not in df.columns:
            logger.error(f"❌ Colonne '{image_column}' introuvable dans le CSV")
            logger.error(f"Colonnes disponibles: {list(df.columns)}")
            sys.exit(1)
        
        for idx, row in df.iterrows():
            image_filename = row[image_column]
            
            if pd.isna(image_filename) or str(image_filename).strip() == '':
                continue
            
            # Chercher le fichier original dans data/uploads/{campaign}/
            original_file = uploads_dir / str(image_filename).strip()
            
            if not original_file.exists():
                logger.warning(f"⚠️  Fichier original introuvable: {original_file}")
                continue
            
            # Pour les PDFs, on utilisera directement le fichier PDF (sera converti en mémoire)
            # Pour les images, on utilisera directement le fichier image
            # On passe un seul chemin pour le fichier original (le système gérera la conversion)
            file_paths = [str(original_file)]  # Liste avec un seul élément (le fichier original)
            
            # Créer le ground truth en utilisant le mapping CSV → schéma
            ground_truth = {}
            csv_to_schema = get_csv_to_schema_mapping(args.campaign)
            
            # Initialiser tous les champs du schéma à None
            for field in evaluator.schema_class.model_fields.keys():
                ground_truth[field] = None
            
            # Mapper les colonnes CSV vers les champs du schéma
            columns_not_found = []
            for csv_column, schema_field in csv_to_schema.items():
                if csv_column in df.columns:
                    value = row[csv_column]
                    # Nettoyer la valeur (gère NaN, types numériques, etc.)
                    if pd.isna(value) or value == '' or str(value).lower() == 'nan':
                        cleaned_value = None
                    else:
                        cleaned = str(value).strip()
                        # Supprimer les ".0" inutiles pour les codes postaux
                        if cleaned.endswith('.0') and cleaned[:-2].isdigit():
                            cleaned = cleaned[:-2]
                        # Convertir en float pour les champs numériques si possible
                        if schema_field in ['montant_total', 'montant_eligible', 'detail_prix']:
                            try:
                                cleaned_value = float(cleaned.replace(',', '.'))
                            except (ValueError, AttributeError):
                                cleaned_value = cleaned
                        else:
                            cleaned_value = cleaned
                    
                    ground_truth[schema_field] = cleaned_value
                else:
                    columns_not_found.append(csv_column)
            
            # Avertir si des colonnes attendues ne sont pas trouvées (sauf pour le premier document pour éviter spam)
            if columns_not_found and idx == 0:
                logger.warning(f"⚠️  Colonnes non trouvées dans le CSV (pour {len(columns_not_found)} champs): {', '.join(columns_not_found[:5])}")
                logger.warning(f"📋 Colonnes disponibles dans CSV: {', '.join(sorted(df.columns)[:10])}...")
            
            # Compter les valeurs non-null pour diagnostic
            non_null_count = sum(1 for v in ground_truth.values() if v is not None)
            if non_null_count == 0 and idx == 0:
                logger.warning(f"⚠️  Aucune donnée de terrain chargée pour {eval_data[0]['document_id']} - vérifier le mapping CSV")
            
            # Déterminer le type de source (PDF ou Image) depuis le nom du fichier dans le CSV
            source_type = 'Unknown'
            if image_filename:
                image_filename_lower = str(image_filename).lower()
                if image_filename_lower.endswith('.pdf'):
                    source_type = 'PDF'
                elif any(image_filename_lower.endswith(ext) for ext in ['.jpg', '.jpeg', '.png', '.webp', '.tiff', '.bmp']):
                    source_type = 'Image'
                else:
                    # Par défaut, essayer de détecter depuis l'extension
                    source_type = 'Image' if '.' in image_filename_lower else 'Unknown'
            
            # Ajouter à eval_data avec le fichier original
            eval_data.append({
                'document_id': f"{args.campaign}_part_{idx}",
                'png_paths': file_paths,  # Maintenant contient le chemin du fichier original
                'ground_truth': ground_truth,
                'source_type': source_type,
                'original_filename': str(image_filename) if image_filename else None
            })
        
        logger.info(f"✓ {len(eval_data)} documents prêts pour l'évaluation")
        
        if len(eval_data) == 0:
            logger.error("❌ Aucun document à évaluer")
            logger.error(f"Vérifiez que les fichiers originaux sont bien dans {uploads_dir}")
            sys.exit(1)
        
        # Étape 4: Extraction
        logger.info("\n🤖 Lancement de l'extraction...")
        extractor = evaluator.get_extractor()
        
        # Adapter les données pour process_campaign
        from src.common.pydantic_schemas import DocumentInfo
        
        documents_info = []
        ground_truths = {}
        
        for item in eval_data:
            doc_info = DocumentInfo(
                document_id=item['document_id'],
                png_paths=item['png_paths'],
                participation_id=item['document_id'],
                campagne_id=args.campaign,
                type_document='facture',
                nombre_pages=len(item['png_paths'])
            )
            # Ajouter les métadonnées de source
            doc_info.source_type = item.get('source_type', 'Unknown')
            doc_info.original_filename = item.get('original_filename', None)
            documents_info.append(doc_info)
            ground_truths[item['document_id']] = item['ground_truth']
        
        # Contexte de campagne
        # Si max_documents n'est pas défini, objectif par défaut de 40 documents validés
        target_validated = args.max_documents if args.max_documents else 40
        context = {
            'campagne_id': args.campaign,
            'nom_campagne': evaluator.config['description'],
            'target_validated_documents': target_validated
        }
        
        # Lancer l'extraction (sans reprise pour une évaluation complète depuis le début)
        resume_mode = False  # Désactiver la reprise pour repartir à zéro
        campagne_eval = extractor.process_campaign(
            documents=documents_info,
            ground_truths=ground_truths,
            context=context,
            resume=resume_mode
        )
        
        # Sauvegarder les résultats
        extractor.save_results(campagne_eval)
        
        # Convertir en format attendu pour l'affichage
        results = {
            'documents_traites': campagne_eval.nombre_documents_total,
            'precision_globale': campagne_eval.precision_globale,
            'taux_completion': campagne_eval.taux_exploitabilite,
            'cout_total': campagne_eval.cout_total_inference,
            'temps_total': campagne_eval.temps_traitement_total_ms / 1000
        }
        
        # Étape 5: Résultats
        logger.info("\n" + "="*60)
        logger.info("✅ ÉVALUATION TERMINÉE")
        logger.info("="*60)
        logger.info(f"\n📊 Résultats globaux:")
        logger.info(f"  - Documents traités: {results['documents_traites']}")
        logger.info(f"  - Précision globale: {results['precision_globale']:.2%}")
        logger.info(f"  - Taux de complétion: {results['taux_completion']:.2%}")
        logger.info(f"  - Coût total: {results['cout_total']:.2f}€")
        logger.info(f"  - Temps total: {results['temps_total']:.1f}s")
        
        logger.info(f"\n📁 Résultats sauvegardés dans:")
        logger.info(f"  {evaluator.results_dir}")
        
        logger.info("\n" + "="*60)
        
    except Exception as e:
        logger.error(f"\n❌ ERREUR: {e}", exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    main()