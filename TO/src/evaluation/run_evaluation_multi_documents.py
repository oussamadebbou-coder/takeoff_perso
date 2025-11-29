"""
Script d'évaluation multi-documents
Analyse TOUS les documents présents dans les colonnes CSV (facture, numéro de série, RIB, etc.)
au lieu de seulement la facture/ticket de caisse.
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
from src.evaluation.load_documents_by_column import load_documents_by_column
from src.common.campaign_config import list_campaigns, get_all_models, get_csv_to_schema_mapping, get_campaign_config
from src.common import utils


def setup_logging(campaign: str, model: str, use_dspy: bool):
    """Configure le logging."""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    model_suffix = f"{model}_dspy" if use_dspy else model
    log_filename = f"logs/{model_suffix}_{campaign}_multi_docs_{timestamp}.log"
    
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


def load_all_documents_from_csv(
    df: pd.DataFrame,
    campaign_config: dict,
    uploads_dir: Path,
    campaign_name: str,
    logger: logging.Logger
) -> list:
    """
    Charge tous les documents depuis toutes les colonnes configurées dans le CSV.
    
    Args:
        df: DataFrame du CSV
        campaign_config: Configuration de la campagne
        uploads_dir: Répertoire contenant les fichiers uploadés
        logger: Logger
    
    Returns:
        Liste de dictionnaires avec document_id, file_paths (tous les documents), ground_truth, etc.
    """
    eval_data = []
    
    # Récupérer les colonnes de documents configurées
    document_columns = campaign_config.get('document_columns', [])
    
    # Si document_columns n'est pas configuré, utiliser image_column par défaut
    if not document_columns:
        logger.warning("⚠️  'document_columns' non configuré, utilisation de 'image_column' uniquement")
        document_columns = [campaign_config.get('image_column')]
    
    logger.info(f"📋 Colonnes de documents à analyser: {document_columns}")
    
    # Vérifier que les colonnes existent dans le CSV
    missing_columns = [col for col in document_columns if col not in df.columns]
    if missing_columns:
        logger.warning(f"⚠️  Colonnes manquantes dans le CSV: {missing_columns}")
        logger.info(f"📋 Colonnes disponibles: {list(df.columns)[:10]}...")
        # Continuer avec les colonnes disponibles
        document_columns = [col for col in document_columns if col in df.columns]
    
    if not document_columns:
        logger.error("❌ Aucune colonne de document trouvée dans le CSV")
        return []
    
    for idx, row in df.iterrows():
        # Collecter tous les fichiers de toutes les colonnes de documents
        all_file_paths = []
        document_types = []
        
        for doc_column in document_columns:
            filenames = row.get(doc_column)
            
            if pd.isna(filenames) or str(filenames).strip() == '':
                continue
            
            # Gérer le cas où plusieurs fichiers sont séparés par virgule
            filename_list = str(filenames).split(',')
            
            for filename in filename_list:
                filename = filename.strip()
                if not filename:
                    continue
                
                file_path = uploads_dir / filename
                
                if file_path.exists():
                    all_file_paths.append(str(file_path))
                    # Déterminer le type de document
                    if 'facture' in doc_column.lower() or 'ticket' in doc_column.lower():
                        document_types.append('facture')
                    elif 'serie' in doc_column.lower() or 'numéro' in doc_column.lower():
                        document_types.append('numero_serie')
                    elif 'appareil' in doc_column.lower():
                        document_types.append('photo_appareil')
                    elif 'rib' in doc_column.lower() or 'bancaire' in doc_column.lower():
                        document_types.append('rib')
                    elif 'barres' in doc_column.lower() or 'code-barres' in doc_column.lower():
                        document_types.append('code_barres')
                    else:
                        document_types.append('autre')
                    logger.debug(f"✓ Document trouvé: {filename} (type: {doc_column})")
                else:
                    logger.warning(f"⚠️  Fichier introuvable: {file_path}")
        
        # Si aucun fichier n'a été trouvé pour cette ligne, passer à la suivante
        if not all_file_paths:
            logger.debug(f"⚠️  Aucun document trouvé pour la ligne {idx}, ignorée")
            continue
        
        # Créer le ground truth en utilisant le mapping CSV → schéma
        ground_truth = {}
        csv_to_schema = get_csv_to_schema_mapping(campaign_name)
        
        # Utiliser le schéma depuis la config
        from src.common.pydantic_schemas import get_schema_class
        schema_class = get_schema_class(campaign_config['schema_class'])
        
        # Initialiser tous les champs du schéma à None
        for field in schema_class.model_fields.keys():
            ground_truth[field] = None
        
        # Mapper les colonnes CSV vers les champs du schéma
        for csv_column, schema_field in csv_to_schema.items():
            if csv_column in df.columns:
                value = row[csv_column]
                # Nettoyer la valeur
                if pd.isna(value) or value == '' or str(value).lower() == 'nan':
                    cleaned_value = None
                else:
                    cleaned = str(value).strip()
                    if cleaned.endswith('.0') and cleaned[:-2].isdigit():
                        cleaned = cleaned[:-2]
                    if schema_field in ['montant_total', 'montant_eligible', 'detail_prix']:
                        try:
                            cleaned_value = float(cleaned.replace(',', '.'))
                        except (ValueError, AttributeError):
                            cleaned_value = cleaned
                    else:
                        cleaned_value = cleaned
                
                ground_truth[schema_field] = cleaned_value
        
        # Déterminer le type de source principal (pour compatibilité)
        source_type = 'MultiDocuments'
        if all_file_paths:
            first_file = Path(all_file_paths[0])
            if first_file.suffix.lower() == '.pdf':
                source_type = 'PDF'
            elif first_file.suffix.lower() in ['.jpg', '.jpeg', '.png', '.webp', '.tiff', '.bmp']:
                source_type = 'Image'
        
        # Ajouter à eval_data avec tous les fichiers
        eval_data.append({
            'document_id': f"{campaign_name}_part_{idx}",
            'png_paths': all_file_paths,  # Contient tous les fichiers de toutes les colonnes
            'ground_truth': ground_truth,
            'source_type': source_type,
            'document_types': document_types,  # Types de documents trouvés
            'num_documents': len(all_file_paths)
        })
        
        logger.debug(f"✓ Ligne {idx}: {len(all_file_paths)} document(s) chargé(s)")
    
    logger.info(f"✓ {len(eval_data)} participations avec {sum(len(e['png_paths']) for e in eval_data)} document(s) au total")
    
    return eval_data


def select_balanced_sample(
    eval_data: list,
    target_pdf: int = 25,
    target_images: int = 25,
    logger: logging.Logger = None
) -> list:
    """
    Sélectionne un échantillon équilibré de participations :
    - target_pdf PDFs répartis dans le CSV
    - target_images Images réparties dans le CSV
    
    IMPORTANT: La sélection est DÉTERMINISTE (basée sur un tri fixe du document_id)
    pour garantir que tous les modèles évaluent les MÊMES documents.
    
    Args:
        eval_data: Liste complète des participations avec documents
        target_pdf: Nombre de PDFs à sélectionner (défaut: 25)
        target_images: Nombre d'images à sélectionner (défaut: 25)
        logger: Logger pour les messages
    
    Returns:
        Liste filtrée de participations (toujours les mêmes pour une même campagne)
    """
    if logger is None:
        logger = logging.getLogger(__name__)
    
    # Classer les participations par type de fichier principal
    pdf_participations = []
    image_participations = []
    
    for item in eval_data:
        # Déterminer le type principal en regardant le premier fichier
        if not item['png_paths']:
            continue
        
        first_file_path = item['png_paths'][0]
        # Vérifier que le fichier existe et obtenir son extension
        first_file = Path(first_file_path)
        
        if not first_file.exists():
            logger.debug(f"⚠️  Fichier introuvable, ignoré: {first_file_path}")
            continue
        
        file_ext = first_file.suffix.lower()
        
        if file_ext == '.pdf':
            pdf_participations.append(item)
        elif file_ext in ['.jpg', '.jpeg', '.png', '.webp', '.tiff', '.bmp']:
            image_participations.append(item)
        else:
            logger.debug(f"⚠️  Type de fichier non reconnu: {file_ext} pour {first_file_path}")
    
    # IMPORTANT: Trier par document_id pour garantir un ordre déterministe
    # Cela assure que tous les modèles sélectionneront les MÊMES documents
    pdf_participations.sort(key=lambda x: x['document_id'])
    image_participations.sort(key=lambda x: x['document_id'])
    
    logger.info(f"\n📊 Répartition trouvée dans le CSV:")
    logger.info(f"   - PDFs: {len(pdf_participations)} documents")
    logger.info(f"   - Images: {len(image_participations)} documents")
    logger.info(f"   🔒 Sélection déterministe (tri par document_id) pour garantir les mêmes documents pour tous les modèles")
    
    selected = []
    
    # Sélectionner les PDFs de manière répartie et déterministe
    if len(pdf_participations) > 0:
        if len(pdf_participations) <= target_pdf:
            # Moins que le target : prendre tous
            selected.extend(pdf_participations)
            logger.info(f"   ✅ {len(pdf_participations)} PDFs sélectionnés (tous disponibles)")
        else:
            # Plus que le target : échantillonner uniformément avec indices fixes
            # Les indices sont toujours les mêmes grâce au tri précédent
            step = len(pdf_participations) / target_pdf
            indices = [int(i * step) for i in range(target_pdf)]
            selected_pdfs = [pdf_participations[i] for i in indices if i < len(pdf_participations)]
            selected.extend(selected_pdfs)
            logger.info(f"   ✅ {len(selected_pdfs)} PDFs sélectionnés (échantillonnage uniforme déterministe)")
    else:
        logger.warning(f"   ⚠️  Aucun PDF trouvé dans le CSV")
    
    # Sélectionner les Images de manière répartie et déterministe
    if len(image_participations) > 0:
        if len(image_participations) <= target_images:
            # Moins que le target : prendre tous
            selected.extend(image_participations)
            logger.info(f"   ✅ {len(image_participations)} Images sélectionnées (toutes disponibles)")
        else:
            # Plus que le target : échantillonner uniformément avec indices fixes
            # Les indices sont toujours les mêmes grâce au tri précédent
            step = len(image_participations) / target_images
            indices = [int(i * step) for i in range(target_images)]
            selected_images = [image_participations[i] for i in indices if i < len(image_participations)]
            selected.extend(selected_images)
            logger.info(f"   ✅ {len(selected_images)} Images sélectionnées (échantillonnage uniforme déterministe)")
    else:
        logger.warning(f"   ⚠️  Aucune image trouvée dans le CSV")
    
    # Trier par document_id pour garder un ordre cohérent final
    selected.sort(key=lambda x: x['document_id'])
    
    # Afficher les IDs sélectionnés pour vérification (premiers et derniers)
    if selected:
        first_ids = [s['document_id'] for s in selected[:3]]
        last_ids = [s['document_id'] for s in selected[-3:]]
        logger.info(f"\n✓ Échantillon final: {len(selected)} documents")
        logger.info(f"   📋 Exemples IDs sélectionnés: {first_ids} ... {last_ids}")
        logger.info(f"   🔒 Ces mêmes documents seront utilisés pour tous les modèles")
    
    return selected


def main():
    parser = argparse.ArgumentParser(
        description="Évaluation multi-documents - Analyse TOUS les documents des colonnes CSV"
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
        "--max-documents",
        type=int,
        default=None,
        help="Nombre maximum de participations à évaluer (mode test, sinon par défaut: 40 documents répartis équitablement)"
    )
    
    parser.add_argument(
        "--suffix",
        type=str,
        default="",
        help="Suffixe à ajouter au nom du dossier de résultats (ex: 'optimized' pour différencier des anciennes évaluations)"
    )
    
    parser.add_argument(
        "--csv",
        type=str,
        default=None,
        help="Chemin vers un CSV personnalisé (par défaut: utilise le CSV de la config de campagne). Utile pour utiliser un CSV pré-filtré."
    )
    
    parser.add_argument(
        "--csv-version",
        type=str,
        default="v3",
        help="Version du fichier CSV à utiliser (v2, v3, etc.) - par défaut v3"
    )
    
    args = parser.parse_args()
    
    # Setup logging
    logger = setup_logging(args.campaign, args.model, args.use_dspy)
    
    logger.info("="*60)
    logger.info("DÉMARRAGE ÉVALUATION MULTI-DOCUMENTS")
    logger.info("="*60)
    logger.info(f"Campagne: {args.campaign}")
    logger.info(f"Modèle: {args.model}")
    logger.info(f"DSPy: {args.use_dspy}")
    logger.info("="*60)
    
    try:
        # Étape 1: Déterminer d'abord le chemin du CSV à utiliser
        logger.info("\n📊 Détermination du fichier CSV...")
        
        if args.csv:
            # CSV personnalisé fourni explicitement
            csv_path = Path(args.csv)
            logger.info(f"📄 Utilisation du CSV personnalisé: {csv_path}")
            # Si on passe un CSV personnalisé, utiliser v3 pour l'évaluateur (pour éviter les erreurs)
            csv_version_for_evaluator = "v3"
        else:
            # Chercher d'abord les fichiers CSV v3 dans new_process/data/csv_filtres/
            csv_v3_path = Path(f'new_process/data/csv_filtres/df_{args.campaign}_evaluation_filtered_v3.csv')
            if csv_v3_path.exists():
                csv_path = csv_v3_path
                logger.info(f"📄 Utilisation du CSV v3 depuis new_process/data/csv_filtres/: {csv_path}")
                csv_version_for_evaluator = "v3"
            else:
                # Utiliser la version spécifiée pour la recherche automatique
                csv_version_for_evaluator = args.csv_version
                csv_path = None  # Sera déterminé par l'évaluateur
        
        # Créer l'évaluateur avec la bonne version de CSV
        logger.info("\n📋 Création de l'évaluateur...")
        # Si on a un csv_path déterminé, le passer à l'évaluateur pour éviter la recherche
        if csv_path is not None:
            logger.info(f"📄 Passage du CSV personnalisé à l'évaluateur: {csv_path}")
            # Vérifier que le fichier existe
            if not csv_path.exists():
                logger.warning(f"⚠️  Le fichier CSV n'existe pas: {csv_path}")
        
        # Convertir explicitement en Path si nécessaire
        csv_path_override_param = None
        if csv_path is not None:
            csv_path_override_param = Path(csv_path)
            logger.info(f"📄 CSV override configuré: {csv_path_override_param}")
        
        evaluator = create_evaluator(
            campaign=args.campaign,
            model=args.model,
            use_dspy=args.use_dspy,
            csv_version=csv_version_for_evaluator,
            csv_path_override=csv_path_override_param
        )
        
        # Si csv_path n'a pas été déterminé, utiliser celui de l'évaluateur
        if csv_path is None:
            csv_path = evaluator.csv_path
            logger.info(f"📄 Utilisation du CSV depuis la config: {csv_path}")
        
        # Récupérer la configuration de la campagne
        campaign_config = get_campaign_config(args.campaign)
        
        # Afficher les infos
        info = evaluator.get_info()
        logger.info("\n✓ Configuration:")
        for key, value in info.items():
            logger.info(f"  {key}: {value}")
        
        # Charger les données
        logger.info("\n📊 Chargement des données...")
        
        df = pd.read_csv(csv_path, na_values=['\\N', 'NULL', '', 'nan', 'NaN', 'N/A', 'n/a'])
        # Supprimer la colonne "Unnamed: 0" si elle existe (générée par pandas lors de la sauvegarde avec index)
        if 'Unnamed: 0' in df.columns:
            df = df.drop(columns=['Unnamed: 0'])
            logger.debug("✓ Colonne 'Unnamed: 0' supprimée")
        logger.info(f"✓ {len(df)} lignes chargées du CSV")
        
        # Étape 2: Charger TOUS les documents de toutes les colonnes configurées
        logger.info("\n📄 Chargement de TOUS les documents des colonnes CSV...")
        
        # Détecter si on utilise S3
        from src.common.s3_utils import get_s3_loader_from_env
        s3_loader = get_s3_loader_from_env()
        
        if s3_loader:
            logger.info("☁️  Mode S3 détecté")
            from src.evaluation.s3_data_loader import load_all_documents_from_csv_s3
            
            # Cache local optionnel pour éviter les re-téléchargements
            cache_dir = Path('/tmp/takeoff_cache') / args.campaign if os.getenv('USE_S3_CACHE') == 'true' else None
            
            eval_data_all = load_all_documents_from_csv_s3(
                df=df,
                campaign_config=campaign_config,
                campaign_name=args.campaign,
                s3_loader=s3_loader,
                logger=logger,
                cache_dir=cache_dir
            )
        else:
            logger.info("📁 Mode fichiers locaux")
            
            # Chercher les documents dans plusieurs emplacements possibles
            uploads_dir = None
            
            # 1. PRIORITÉ : Essayer /home/onyxia/work/takeoff/validated_documents (Onyxia)
            if uploads_dir is None and os.path.exists('/home/onyxia/work/takeoff/validated_documents'):
                validated_docs_base = Path('/home/onyxia/work/takeoff/validated_documents')
                campaign_lower = args.campaign.lower()
                campaign_upper = args.campaign.upper()
                
                if (validated_docs_base / campaign_lower).exists():
                    uploads_dir = validated_docs_base / campaign_lower
                    logger.info(f"✅ Documents trouvés dans: {uploads_dir} (Onyxia)")
                elif (validated_docs_base / campaign_upper).exists():
                    uploads_dir = validated_docs_base / campaign_upper
                    logger.info(f"✅ Documents trouvés dans: {uploads_dir} (Onyxia, majuscules)")
            
            # 2. Essayer /mnt/user-data/takeoff/validated_documents (ancien chemin Onyxia)
            if uploads_dir is None and os.path.exists('/mnt/user-data/takeoff/validated_documents'):
                validated_docs_base = Path('/mnt/user-data/takeoff/validated_documents')
                campaign_lower = args.campaign.lower()
                campaign_upper = args.campaign.upper()
                
                if (validated_docs_base / campaign_lower).exists():
                    uploads_dir = validated_docs_base / campaign_lower
                    logger.info(f"✅ Documents trouvés dans: {uploads_dir} (ancien Onyxia)")
                elif (validated_docs_base / campaign_upper).exists():
                    uploads_dir = validated_docs_base / campaign_upper
                    logger.info(f"✅ Documents trouvés dans: {uploads_dir} (ancien Onyxia, majuscules)")
            
            # 3. Essayer validated_documents d'abord (nouveaux documents), puis v1, puis legacy
            if uploads_dir is None:
                validated_docs_base_default = Path('data/validated_documents_for_upload')
                validated_docs_base_v1 = Path('data/validated_documents_for_upload_v1')
                validated_docs_base_legacy = Path('validated_documents')
                
                validated_docs_base = None
                if validated_docs_base_default.exists():
                    validated_docs_base = validated_docs_base_default
                elif validated_docs_base_v1.exists():
                    validated_docs_base = validated_docs_base_v1
                elif validated_docs_base_legacy.exists():
                    validated_docs_base = validated_docs_base_legacy
            
            if validated_docs_base is None:
                validated_docs_base = Path('validated-documents')
            
            if validated_docs_base and validated_docs_base.exists():
                # Essayer minuscules puis majuscules
                campaign_lower = args.campaign.lower()
                campaign_upper = args.campaign.upper()
                
                if (validated_docs_base / campaign_lower).exists():
                    uploads_dir = validated_docs_base / campaign_lower
                    logger.info(f"✅ Documents trouvés dans: {uploads_dir}")
                elif (validated_docs_base / campaign_upper).exists():
                    uploads_dir = validated_docs_base / campaign_upper
                    logger.info(f"✅ Documents trouvés dans: {uploads_dir} (majuscules)")
                else:
                    logger.warning(f"⚠️  Dossier non trouvé dans {validated_docs_base}/ ({campaign_lower} ou {campaign_upper})")
            
            # 4. Essayer data/uploads (dossier local classique)
            if uploads_dir is None:
                uploads_dir = Path('data/uploads') / args.campaign
                if not uploads_dir.exists():
                    logger.warning(f"⚠️  {uploads_dir} n'existe pas")
            
            # 5. Fallback : utiliser validated_documents même si pas trouvé (le script affichera une erreur claire)
            if uploads_dir is None or not uploads_dir.exists():
                # Créer un chemin par défaut pour le message d'erreur
                if os.path.exists('/home/onyxia/work/takeoff/validated_documents'):
                    uploads_dir = Path('/home/onyxia/work/takeoff/validated_documents') / args.campaign.upper()
                else:
                    uploads_dir = Path('data/uploads') / args.campaign
            
            eval_data_all = load_documents_by_column(
                df=df,
                campaign_config=campaign_config,
                uploads_dir=uploads_dir,
                campaign_name=args.campaign,
                logger=logger
            )
        
        if len(eval_data_all) == 0:
            logger.error("❌ Aucun document trouvé")
            if s3_loader:
                logger.error(f"Vérifiez que les fichiers sont bien dans le bucket S3: {s3_loader.bucket_name}")
            else:
                logger.error(f"Vérifiez que les fichiers sont bien dans {uploads_dir}")
            sys.exit(1)
        
        # Étape 3: Sélectionner les documents à évaluer
        # Si target_validated_documents est défini, charger TOUS les documents pour permettre
        # la validation jusqu'à atteindre l'objectif (certains documents peuvent être rejetés)
        # Si max_documents n'est pas défini, traiter TOUS les documents par défaut
        if args.max_documents is None:
            # Mode par défaut : traiter TOUS les documents
            logger.info(f"\n📊 Mode par défaut : traitement de TOUS les documents ({len(eval_data_all)} documents)...")
            eval_data = eval_data_all
            target_validated = len(eval_data_all)  # Objectif = tous les documents
        elif args.max_documents >= len(eval_data_all):
            # Si max_documents est >= nombre total, traiter tous les documents
            logger.info(f"\n📊 Traitement de TOUS les documents ({len(eval_data_all)} documents)...")
            eval_data = eval_data_all
            target_validated = args.max_documents
        elif args.max_documents > 0:
            # Si max_documents est défini et inférieur au total, limiter
            logger.info(f"\n⚠️  Mode max_documents activé : limitation à {args.max_documents} documents")
            eval_data = eval_data_all[:args.max_documents]
            target_validated = args.max_documents
        else:
            # Si max_documents = 0, utiliser le mode équilibré (40 documents)
            logger.info("\n📊 Sélection d'un échantillon équilibré (20 PDFs + 20 Images = 40 documents)...")
            eval_data = select_balanced_sample(
                eval_data_all,
                target_pdf=20,
                target_images=20,
                logger=logger
            )
            target_validated = 40
        
        if len(eval_data) == 0:
            logger.error("❌ Aucun document sélectionné pour l'évaluation")
            sys.exit(1)
        
        # Étape 4: Extraction
        logger.info("\n🤖 Lancement de l'extraction sur les documents sélectionnés...")
        extractor = evaluator.get_extractor()
        
        # Adapter les données pour process_campaign
        from src.common.pydantic_schemas import DocumentInfo
        
        documents_info = []
        ground_truths = {}
        
        for item in eval_data:
            doc_info = DocumentInfo(
                document_id=item['document_id'],
                png_paths=item['png_paths'],  # Un seul fichier par document
                participation_id=item.get('participation_id', item['document_id']),  # ID de la participation parente
                campagne_id=args.campaign,
                type_document=item.get('document_type', 'multi_documents'),  # Type spécifique du document
                nombre_pages=1  # Un seul document par entrée
            )
            # Ajouter les métadonnées
            doc_info.source_type = item.get('source_type', 'MultiDocuments')
            doc_info.original_filename = item.get('document_column', 'document')
            # Ajouter document_column comme attribut pour qu'il soit disponible dans le contexte
            if 'document_column' in item:
                doc_info.document_column = item['document_column']
            documents_info.append(doc_info)
            ground_truths[item['document_id']] = item['ground_truth']  # Ground truth partiel selon le type de document
            
            # Log pour vérifier le mapping au moment de la création
            if item.get('document_type') == 'numero_serie':
                numero_serie_gt = item['ground_truth'].get('numero_serie')
                file_name = Path(item['png_paths'][0]).name if item['png_paths'] else 'N/A'
                logger.debug(
                    f"📋 Création DocumentInfo: {item['document_id']} -> "
                    f"fichier={file_name}, "
                    f"ground_truth_numero_serie={numero_serie_gt}, "
                    f"csv_row={item.get('csv_row_index', 'N/A')}"
                )
        
        # Contexte de campagne
        # Si max_documents n'est pas défini, objectif = tous les documents disponibles
        if args.max_documents is None:
            target_validated = len(eval_data_all)  # Tous les documents
        else:
            target_validated = args.max_documents
        context = {
            'campagne_id': args.campaign,
            'nom_campagne': campaign_config['description'],
            'multi_documents': True,
            'target_validated_documents': target_validated
        }
        
        # Lancer l'extraction (toujours depuis le début pour cette nouvelle évaluation)
        resume_mode = False
        logger.info(f"🚀 Traitement de {len(documents_info)} documents (évalués séparément par type)...")
        
        campagne_eval = extractor.process_campaign(
            documents=documents_info,
            ground_truths=ground_truths,
            context=context,
            resume=resume_mode
        )
        
        # Sauvegarder les résultats dans un dossier séparé pour les distinguer
        # Construire le suffixe du dossier de résultats
        suffix_parts = []
        if args.suffix:
            suffix_parts.append(args.suffix)
        if args.max_documents:
            suffix_parts.append(f"max{args.max_documents}")
        
        suffix = "_" + "_".join(suffix_parts) if suffix_parts else ""
        
        output_dir = evaluator.results_dir.parent / f"{evaluator.results_dir.name}_multi_docs{suffix}"
        
        # Protection contre l'écrasement : vérifier si le dossier existe déjà avec des résultats
        if output_dir.exists():
            summary_file = output_dir / "campaign_summary.json"
            detailed_file = output_dir / "detailed_results.jsonl"
            
            if (summary_file.exists() and summary_file.stat().st_size > 0) or \
               (detailed_file.exists() and detailed_file.stat().st_size > 0):
                logger.error(
                    f"⚠️  Le dossier de résultats existe déjà: {output_dir}\n"
                    f"   Il contient déjà des résultats (campaign_summary.json ou detailed_results.jsonl).\n"
                    f"   Pour éviter l'écrasement, l'évaluation est annulée.\n"
                    f"   Si vous voulez relancer, supprimez d'abord le dossier ou utilisez un suffixe différent."
                )
                logger.info(f"📁 Dossier existant: {output_dir}")
                sys.exit(1)
        
        output_dir.mkdir(parents=True, exist_ok=True)
        extractor.output_dir = str(output_dir)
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
        logger.info("✅ ÉVALUATION MULTI-DOCUMENTS TERMINÉE")
        logger.info("="*60)
        logger.info(f"\n📊 Résultats globaux:")
        logger.info(f"  - Documents traités: {results['documents_traites']}")
        logger.info(f"  - Précision globale: {results['precision_globale']:.2%}")
        logger.info(f"  - Taux de complétion: {results['taux_completion']:.2%}")
        logger.info(f"  - Coût total: {results['cout_total']:.2f}€")
        logger.info(f"  - Temps total: {results['temps_total']:.1f}s")
        
        logger.info(f"\n📁 Résultats sauvegardés dans:")
        logger.info(f"  {output_dir}")
        
        logger.info("\n" + "="*60)
        
    except Exception as e:
        logger.error(f"\n❌ ERREUR: {e}", exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    main()

