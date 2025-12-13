"""
Évaluateur générique pour toutes les campagnes.
Gère l'extraction et l'évaluation indépendamment de la campagne spécifique.

Mode DSPy "predict" :
    - Quand --use-dspy est activé, le système cherche automatiquement un module DSPy optimisé
    - Recherche dans : results/dspy_optimization/{model_name}/
    - Si trouvé : utilise le module optimisé (mode predict)
    - Si non trouvé : utilise le module de base (non optimisé)
    - Les modules optimisés doivent être générés au préalable via dspy_optimizer.py
"""

import logging
import os
from pathlib import Path
from typing import Optional, Dict, Any

from src.common.campaign_config import get_campaign_config, CAMPAIGNS
from src.common.pydantic_schemas import get_schema_class


logger = logging.getLogger(__name__)


class CampaignEvaluator:
    """
    Évaluateur générique pour une campagne donnée.
    Charge automatiquement la configuration et instancie l'extracteur approprié.
    """
    
    def __init__(
        self,
        campaign_name: str,
        model_name: str,
        use_dspy: bool = False,
        image_column_override: Optional[str] = None,
        csv_version: str = "v2",
        csv_path_override: Optional[Path] = None
    ):
        """
        Initialise l'évaluateur pour une campagne.
        
        Args:
            campaign_name: Nom de la campagne (beko, nathan, speedy, vileda, weber)
            model_name: Nom du modèle (gemini_flash_2_0, etc.)
            use_dspy: Utiliser DSPy ou non
            image_column_override: Override de la colonne image (optionnel)
            csv_version: Version du fichier CSV à utiliser (v2, v3, etc.) - par défaut v2
            csv_path_override: Chemin CSV personnalisé (si fourni, bypass la recherche automatique)
        """
        self.campaign_name = campaign_name.lower()
        self.model_name = model_name
        self.use_dspy = use_dspy
        self.csv_version = csv_version
        
        # Charger la configuration de la campagne
        self.config = get_campaign_config(self.campaign_name)
        
        # Override de la colonne image si spécifié
        if image_column_override:
            logger.info(f"Override colonne image: {image_column_override}")
            self.config['image_column'] = image_column_override
        
        # Récupérer la classe de schéma Pydantic
        self.schema_class = get_schema_class(self.config['schema_class'])
        
        # Chemins
        logger.info(f"🔍 Configuration CSV - csv_path_override: {csv_path_override}, csv_version: {self.csv_version}")
        if csv_path_override is not None:
            # Convertir en Path si ce n'est pas déjà un Path
            if isinstance(csv_path_override, (str, Path)):
                self.csv_path = Path(csv_path_override)
                logger.info(f"✓✓✓ BYPASS RECHERCHE - Utilisation du CSV personnalisé: {self.csv_path}")
                # Vérifier que le fichier existe
                if not self.csv_path.exists():
                    logger.error(f"❌ Le fichier CSV personnalisé n'existe pas: {self.csv_path}")
                    # Lever une erreur claire
                    raise FileNotFoundError(
                        f"Le fichier CSV spécifié n'existe pas: {self.csv_path}\n"
                        f"Vérifiez que le fichier existe bien à cet emplacement."
                    )
            else:
                logger.warning(f"⚠️  csv_path_override a un type inattendu: {type(csv_path_override)}, utilisation de la recherche automatique")
                logger.info(f"Recherche automatique du CSV {self.csv_version}...")
                self.csv_path = self._get_csv_path()
        else:
            logger.info(f"⚠️  Aucun csv_path_override fourni - Recherche automatique du CSV {self.csv_version}...")
        self.csv_path = self._get_csv_path()
        self.png_dir = self._get_png_dir()
        self.results_dir = self._get_results_dir()
        
        # Extracteur (sera instancié au besoin)
        self.extractor = None
        
        logger.info(f"CampaignEvaluator initialisé:")
        logger.info(f"  - Campagne: {self.campaign_name}")
        logger.info(f"  - Modèle: {self.model_name}")
        logger.info(f"  - DSPy: {self.use_dspy}")
        logger.info(f"  - Schéma: {self.config['schema_class']}")
        logger.info(f"  - Colonne image: {self.config['image_column']}")
        logger.info(f"  - CSV: {self.csv_path}")
    
    def _get_csv_path(self) -> Path:
        """Construit le chemin vers le fichier CSV."""
        # Détection environnement Onyxia - essayer plusieurs chemins
        base_path = None
        is_onyxia = False
        
        # 1. Essayer /home/onyxia/work/takeoff/csv (nouveau chemin Onyxia)
        if os.path.exists('/home/onyxia/work/takeoff/csv'):
            base_path = Path('/home/onyxia/work/takeoff/csv')
            is_onyxia = True
        # 2. Essayer /mnt/user-data/takeoff/csv (ancien chemin Onyxia)
        elif os.path.exists('/mnt/user-data/takeoff/csv'):
            base_path = Path('/mnt/user-data/takeoff/csv')
            is_onyxia = True
        # 3. Essayer csv/ à la racine du projet
        elif os.path.exists('csv'):
            base_path = Path('csv')
        # 4. Sinon, chemin local par défaut
        else:
            base_path = Path('data/persistent/raw')
        
        csv_file = self.config['csv_file']
        # Construire le nom du fichier avec la version spécifiée (ex: df_beko.csv -> df_beko_evaluation_filtered_v3.csv)
        # Le csv_file peut être df_beko.csv ou df_beko_evaluation_filtered.csv
        if '_evaluation_filtered' in csv_file:
            csv_file_versioned = csv_file.replace('.csv', f'_{self.csv_version}.csv')
        else:
            # Si c'est df_beko.csv, construire df_beko_evaluation_filtered_v3.csv (ou autre version)
            csv_file_base = csv_file.replace('.csv', '')
            csv_file_versioned = f'{csv_file_base}_evaluation_filtered_{self.csv_version}.csv'
        
        # Pour les évaluations, privilégier les fichiers TEST (pas ceux utilisés pour l'entraînement)
        # Le fichier versionné est df_beko_evaluation_filtered_v3.csv
        # Le fichier test doit être df_beko_evaluation_filtered_v3_test.csv
        csv_file_test = csv_file_versioned.replace('.csv', '_test.csv')
        csv_file_train = csv_file_versioned.replace('.csv', '_train.csv')
        
        # Sur Onyxia: chercher directement dans csv/ (pas de sous-dossier filtered_quality)
        # En local: chercher dans data/persistent/raw/filtered_quality/
        if is_onyxia:
            # Chercher directement dans le dossier csv/ sur Onyxia
            csv_path_test = base_path / csv_file_test
            csv_path_versioned = base_path / csv_file_versioned
        else:
            # Chercher dans filtered_quality/ en local
            csv_path_test = base_path / 'filtered_quality' / csv_file_test
            csv_path_versioned = base_path / 'filtered_quality' / csv_file_versioned
        
        # Priorité 1: Fichier TEST (pour évaluations)
        if csv_path_test.exists():
            logger.info(f"✓ CSV TEST trouvé (pour évaluation): {csv_path_test}")
            return csv_path_test
        
        # Priorité 2: Fichier versionné standard (fallback)
        if csv_path_versioned.exists():
            logger.info(f"✓ CSV {self.csv_version} trouvé: {csv_path_versioned}")
            return csv_path_versioned
        
        # Fallback: essayer directement dans base_path même si pas Onyxia
        csv_path = base_path / csv_file_versioned
        if csv_path.exists():
            return csv_path
        
        # Si toujours non trouvé, essayer avec juste le nom du fichier
        filename = Path(csv_file_versioned).name
        csv_path_alt = base_path / filename
        if csv_path_alt.exists():
            return csv_path_alt
        
        # Si aucun fichier trouvé, lever une exception
        if is_onyxia:
            tested_paths = [
                str(base_path / csv_file_versioned),
                str(base_path / Path(csv_file_versioned).name)
            ]
            error_msg = f"Vérifiez que le fichier *_{self.csv_version}.csv existe dans {base_path}/."
        else:
            tested_paths = [
                str(base_path / 'filtered_quality' / csv_file_versioned),
                str(base_path / csv_file_versioned),
                str(base_path / Path(csv_file_versioned).name)
            ]
            error_msg = f"Vérifiez que le fichier *_{self.csv_version}.csv existe dans filtered_quality/."
        
        raise FileNotFoundError(
            f"CSV {self.csv_version} introuvable pour la campagne '{self.campaign_name}'.\n"
            f"Chemins testés:\n" + "\n".join(f"  - {p}" for p in tested_paths) + "\n"
            + error_msg
        )
    
    def _get_png_dir(self) -> Path:
        """Construit le chemin vers le dossier PNG."""
        png_dir = Path(f'data/converted_png/{self.campaign_name}')
        png_dir.mkdir(parents=True, exist_ok=True)
        return png_dir
    
    def _get_results_dir(self) -> Path:
        """Construit le chemin vers le dossier résultats."""
        model_dir = f"{self.model_name}_dspy" if self.use_dspy else self.model_name
        results_dir = Path(f'results/{model_dir}/{self.campaign_name}')
        results_dir.mkdir(parents=True, exist_ok=True)
        return results_dir
    
    def _find_optimized_module(self) -> Optional[str]:
        """
        Recherche un module DSPy optimisé pour cette campagne ET ce modèle.
        Mode 'predict' : utilise le module optimisé s'il existe, sinon module de base.
        
        Recherche par ordre de priorité:
        1. Module spécifique à la campagne: {campaign}_optimized_*.json
        2. Module générique: optimized_module.json
        3. Module de base (retourne None)
        
        Returns:
            Chemin vers le module optimisé ou None si introuvable
        """
        if not self.use_dspy:
            return None
        
        # PRIORITÉ 1: Chercher le module spécifique à la campagne
        campaign_specific_paths = [
            Path(f'results/dspy_optimization/{self.model_name}/{self.campaign_name}_optimized_*.json'),
            Path(f'results/dspy_optimization/{self.model_name}'),
        ]
        
        # Chercher dans le dossier du modèle
        model_dir = Path(f'results/dspy_optimization/{self.model_name}')
        if model_dir.exists() and model_dir.is_dir():
            # Chercher tous les fichiers {campaign}_optimized_*.json
            import glob
            pattern = str(model_dir / f'{self.campaign_name}_optimized_*.json')
            matches = glob.glob(pattern)
            if matches:
                # Prendre le plus récent
                latest = max(matches, key=lambda p: Path(p).stat().st_mtime)
                logger.info(f"✓ Module DSPy optimisé trouvé pour campagne '{self.campaign_name}': {latest}")
                return latest
        
        # PRIORITÉ 2: Chercher un module générique (fallback)
        generic_paths = [
            Path(f'results/dspy_optimization/{self.model_name}/optimized_module.json'),
            Path(f'results/dspy_optimization/{self.model_name}_optimized.json'),
        ]
        
        # Chercher les fichiers génériques
        for path in generic_paths:
            if path.exists() and path.is_file():
                logger.warning(
                    f"⚠️  Module DSPy générique trouvé (pas spécifique à '{self.campaign_name}'): {path}\n"
                    f"   Ce module peut ne pas être optimal pour cette campagne.\n"
                    f"   Recommandation: Entraîner un module spécifique avec:\n"
                    f"   python scripts/test_dspy_model.py --campaign {self.campaign_name} --model {self.model_name}"
                )
                return str(path)
        
        # Chercher aussi dans config/dspy/optimization_config.yaml
        try:
            import yaml
            config_path = Path('config/dspy/optimization_config.yaml')
            if config_path.exists():
                with open(config_path, 'r') as f:
                    dspy_config = yaml.safe_load(f)
                
                model_config = dspy_config.get('models', {}).get(self.model_name, {})
                if model_config:
                    output_dir = model_config.get('output_dir')
                    if output_dir:
                        output_path = Path(output_dir)
                        # Chercher spécifique à la campagne d'abord
                        campaign_pattern = output_path / f'{self.campaign_name}_optimized_*.json'
                        import glob
                        matches = glob.glob(str(campaign_pattern))
                        if matches:
                            latest = max(matches, key=lambda p: Path(p).stat().st_mtime)
                            logger.info(f"✓ Module DSPy optimisé trouvé: {latest}")
                            return latest
                        # Sinon chercher générique
                        generic = output_path / 'optimized_module.json'
                        if generic.exists():
                            logger.warning(
                                f"⚠️  Module générique trouvé dans config (pas spécifique à '{self.campaign_name}')"
                            )
                            return str(generic)
        except Exception as e:
            logger.debug(f"Impossible de charger config DSPy: {e}")
        
        logger.info(
            f"ℹ️  Aucun module DSPy optimisé trouvé pour campagne '{self.campaign_name}' - "
            f"utilisation du module de base (non optimisé)\n"
            f"   Pour améliorer les performances, entraînez un module spécifique:\n"
            f"   python scripts/test_dspy_model.py --campaign {self.campaign_name} --model {self.model_name}"
        )
        return None
    
    def get_extractor(self):
        """
        Instancie et retourne l'extracteur approprié.
        Utilise lazy loading pour éviter les imports inutiles.
        """
        if self.extractor is not None:
            return self.extractor
        
        # Normaliser le nom du modèle : gérer les noms avec suffixe _dspy
        base_model_name = self.model_name
        is_dspy_model = False
        
        # Si le nom du modèle contient "_dspy", extraire le nom de base
        if self.model_name.endswith("_dspy"):
            base_model_name = self.model_name[:-5]  # Enlever "_dspy"
            is_dspy_model = True
            # Si use_dspy n'est pas déjà True, le forcer
            if not self.use_dspy:
                logger.info(f"⚠️  Modèle {self.model_name} détecté comme DSPy, activation automatique")
                self.use_dspy = True
        
        # Import dynamique
        try:
            if base_model_name == "gemini_flash_2_0":
                if self.use_dspy or is_dspy_model:
                    from src.models.gemini_flash_2_0_dspy import GeminiFlash20DSPyExtractor
                    ExtractorClass = GeminiFlash20DSPyExtractor
                else:
                    from src.models.gemini_flash_2_0 import GeminiFlash20Extractor
                    ExtractorClass = GeminiFlash20Extractor
                    
            elif base_model_name == "gemini_flash_2_5":
                if self.use_dspy or is_dspy_model:
                    from src.models.gemini_flash_2_5_dspy import GeminiFlash25DSPyExtractor
                    ExtractorClass = GeminiFlash25DSPyExtractor
                else:
                    from src.models.gemini_flash_2_5 import GeminiFlash25Extractor
                    ExtractorClass = GeminiFlash25Extractor
                    
            elif base_model_name == "gemini_pro_2_5":
                if self.use_dspy or is_dspy_model:
                    from src.models.gemini_pro_2_5_dspy import GeminiPro25DSPyExtractor
                    ExtractorClass = GeminiPro25DSPyExtractor
                else:
                    from src.models.gemini_pro_2_5 import GeminiPro25Extractor
                    ExtractorClass = GeminiPro25Extractor
                    
            elif base_model_name == "claude_sonnet_4_5":
                if self.use_dspy or is_dspy_model:
                    from src.models.claude_sonnet_4_5_dspy import ClaudeSonnet45DSPyExtractor
                    ExtractorClass = ClaudeSonnet45DSPyExtractor
                else:
                    from src.models.claude_sonnet_4_5 import ClaudeSonnet45Extractor
                    ExtractorClass = ClaudeSonnet45Extractor
            else:
                raise ValueError(f"Modèle inconnu: {self.model_name} (base: {base_model_name})")
            
            # Instancier l'extracteur
            if self.use_dspy:
                # DSPy extractors need different parameters
                from src.common.quality_control import QualityController
                from src.common.evaluation_metrics import MetricsEvaluator
                import yaml
                
                # Load model config
                with open('config/models_config.yaml', 'r') as f:
                    models_config = yaml.safe_load(f)
                
                # Create quality controller and metrics evaluator
                # Load evaluation config
                with open('config/evaluation_config.yaml', 'r') as f:
                    eval_config = yaml.safe_load(f)
                
                # Create quality controller and metrics evaluator
                quality_controller = QualityController(
                    config=eval_config.get('quality_control', {}),
                    red_flags_dir=str(self.results_dir / 'red_flags'),
                    use_llm_check=False
                )
                
                # Ajouter le nom de la campagne à la config pour les champs exclus
                eval_config_with_campaign = eval_config.get('evaluation', {}).copy()
                eval_config_with_campaign['campaign_name'] = self.campaign_name
                
                metrics_evaluator = MetricsEvaluator(
                    config=eval_config_with_campaign,
                    schema_class=self.schema_class  # Passer la classe de schéma Pydantic
                )
                
                # Chercher automatiquement un module DSPy optimisé (mode predict)
                optimized_module_path = self._find_optimized_module()
                
                self.extractor = ExtractorClass(
                    model_config=models_config,
                    quality_controller=quality_controller,
                    metrics_evaluator=metrics_evaluator,
                    output_dir=str(self.results_dir),
                    optimized_module_path=optimized_module_path
                )
            else:
                # Regular extractors (même signature que DSPy)
                from src.common.quality_control import QualityController
                from src.common.evaluation_metrics import MetricsEvaluator
                import yaml
                
                # Load model config
                with open('config/models_config.yaml', 'r') as f:
                    models_config = yaml.safe_load(f)
                
                # Load evaluation config
                with open('config/evaluation_config.yaml', 'r') as f:
                    eval_config = yaml.safe_load(f)
                
                # Create quality controller and metrics evaluator
                quality_controller = QualityController(
                    config=eval_config.get('quality_control', {}),
                    red_flags_dir=str(self.results_dir / 'red_flags'),
                    use_llm_check=False
                )
                
                # Ajouter le nom de la campagne à la config pour les champs exclus
                eval_config_with_campaign = eval_config.get('evaluation', {}).copy()
                eval_config_with_campaign['campaign_name'] = self.campaign_name
                
                metrics_evaluator = MetricsEvaluator(
                    config=eval_config_with_campaign,
                    schema_class=self.schema_class  # Passer la classe de schéma Pydantic
                )
                
                self.extractor = ExtractorClass(
                    model_config=models_config,
                    quality_controller=quality_controller,
                    metrics_evaluator=metrics_evaluator,
                    output_dir=str(self.results_dir)
                )
            
            logger.info(f"Extracteur instancié: {ExtractorClass.__name__}")
            return self.extractor
            
        except ImportError as e:
            raise ImportError(
                f"Impossible d'importer l'extracteur pour {self.model_name}: {e}"
            )
    
    def get_data_preparation_module(self):
        """
        Retourne le module de préparation des données approprié.
        Pour l'instant, tous utilisent le même module, mais on garde la flexibilité.
        """
        from src.evaluation import data_preparation
        return data_preparation
    
    def get_info(self) -> Dict[str, Any]:
        """Retourne les informations de configuration."""
        return {
            'campaign': self.campaign_name,
            'description': self.config['description'],
            'model': self.model_name,
            'use_dspy': self.use_dspy,
            'schema': self.config['schema_class'],
            'nb_fields': self.config['nb_fields'],
            'image_column': self.config['image_column'],
            'csv_path': str(self.csv_path),
            'png_dir': str(self.png_dir),
            'results_dir': str(self.results_dir),
        }
    
    def validate_setup(self) -> bool:
        """
        Valide que tous les éléments nécessaires sont présents.
        
        Returns:
            True si le setup est valide
            
        Raises:
            FileNotFoundError: Si des fichiers sont manquants
        """
        errors = []
        
        # Vérifier CSV
        if not self.csv_path.exists():
            errors.append(f"CSV manquant: {self.csv_path}")
        
        # Vérifier dossier PNG
        if not self.png_dir.exists():
            errors.append(f"Dossier PNG manquant: {self.png_dir}")
        
        # Vérifier dossier results
        if not self.results_dir.exists():
            errors.append(f"Dossier results manquant: {self.results_dir}")
        
        if errors:
            error_msg = "\n".join(errors)
            raise FileNotFoundError(
                f"Setup invalide:\n{error_msg}\n\n"
                f"Exécutez: bash scripts/setup_onyxia.sh"
            )
        
        logger.info("✓ Setup validé")
        return True


def create_evaluator(
    campaign: str,
    model: str,
    use_dspy: bool = False,
    image_column: Optional[str] = None,
    csv_version: str = "v2",
    csv_path_override: Optional[Path] = None
) -> CampaignEvaluator:
    """
    Factory function pour créer un évaluateur.
    
    Args:
        campaign: Nom de la campagne
        model: Nom du modèle
        use_dspy: Utiliser DSPy
        image_column: Override de la colonne image
        csv_version: Version du fichier CSV à utiliser (v2, v3, etc.) - par défaut v2
        csv_path_override: Chemin CSV personnalisé (si fourni, bypass la recherche automatique)
        
    Returns:
        CampaignEvaluator configuré
    """
    evaluator = CampaignEvaluator(
        campaign_name=campaign,
        model_name=model,
        use_dspy=use_dspy,
        image_column_override=image_column,
        csv_version=csv_version,
        csv_path_override=csv_path_override
    )
    
    evaluator.validate_setup()
    
    return evaluator