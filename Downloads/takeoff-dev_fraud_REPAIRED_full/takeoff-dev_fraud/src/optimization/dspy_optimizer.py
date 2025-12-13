"""
Optimiseur DSPy générique pour l'extraction multi-campagne
Utilise BootstrapFewShot pour optimiser automatiquement les prompts
Supporte toutes les campagnes (Beko, Nathan, Speedy, Vileda, Weber)
"""

import sys

# Workaround pour Python 3.13 : module cgi supprimé mais utilisé par litellm
if sys.version_info >= (3, 13):
    import email.message
    import sys
    
    class cgi:
        @staticmethod
        def parse_header(s):
            """Workaround pour parse_header supprimé dans Python 3.13"""
            return email.message.parse_header(s)
    
    # Injecter le module cgi dans sys.modules avant l'import de litellm/dspy
    if 'cgi' not in sys.modules:
        sys.modules['cgi'] = cgi

import dspy
import logging
import json
import pandas as pd
from typing import List, Dict, Tuple, Optional
from pathlib import Path

from src.optimization.dspy_signatures import (
    BekoExtractionModule,  # Gardé pour compatibilité
    BekoExtractionSignature,  # Gardé pour compatibilité
    create_training_example,
    create_campaign_signature,
    create_campaign_module,
    create_unified_module,
    create_unified_signature
)
from src.common.utils import encode_image_to_base64, encode_file_to_base64, load_yaml_config
from src.common.campaign_config import get_campaign_config, CSV_TO_SCHEMA_MAPPING
from src.common.pydantic_schemas import get_schema_class

logger = logging.getLogger(__name__)


class CampaignMetric:
    """
    Métrique d'évaluation générique pour DSPy.
    Calcule la précision de l'extraction par rapport à la ground truth.
    S'adapte automatiquement au schéma de la campagne.
    """
    
    def __init__(self, campaign_name: str, schema_class, field_weights: Dict[str, float] = None):
        """
        Args:
            campaign_name: Nom de la campagne
            schema_class: Classe de schéma Pydantic de la campagne
            field_weights: Poids pour chaque champ (optionnel)
        """
        self.campaign_name = campaign_name
        self.schema_class = schema_class
        self.field_weights = field_weights or {}
        
        # Récupérer la liste des champs depuis le schéma Pydantic
        self.fields = list(schema_class.model_fields.keys())
        
        logger.info(f"Métrique configurée pour campagne '{campaign_name}' avec {len(self.fields)} champs")
    
    def __call__(self, example: dspy.Example, prediction: dspy.Prediction, trace=None) -> float:
        """
        Calcule le score de précision pour une prédiction.
        
        Args:
            example: Exemple avec ground truth
            prediction: Prédiction du modèle
            trace: Trace d'exécution (optionnel)
        
        Returns:
            Score entre 0 et 1 (1 = parfait)
        """
        correct = 0
        total = 0
        
        for field in self.fields:
            ground_truth = getattr(example, field, None)
            predicted = getattr(prediction, field, None)
            
            # Ignorer les champs None dans la ground truth
            if ground_truth is None or ground_truth == '':
                continue
            
            total += 1
            weight = self.field_weights.get(field, 1.0)
            
            # Normaliser et comparer
            if self._compare_values(str(ground_truth), str(predicted)):
                correct += weight
        
        # Éviter division par zéro
        if total == 0:
            return 0.0
        
        return correct / total
    
    def _compare_values(self, ground_truth: str, predicted: str) -> bool:
        """Compare deux valeurs en normalisant."""
        if predicted is None:
            return False
        
        # Normaliser (minuscules, strip espaces)
        gt = str(ground_truth).lower().strip()
        pred = str(predicted).lower().strip()
        
        # Comparaison exacte ou contient
        return gt == pred or gt in pred or pred in gt


class CampaignOptimizer:
    """
    Optimiseur DSPy générique pour l'extraction multi-campagne.
    Utilise BootstrapFewShot pour améliorer les prompts.
    Supporte toutes les campagnes.
    """
    
    def __init__(
        self,
        campaign_name: str,
        model_name: str,
        model_config: Dict,
        output_dir: str = "results/dspy_optimization"
    ):
        """
        Args:
            campaign_name: Nom de la campagne (beko, nathan, speedy, vileda, weber)
            model_name: Nom du modèle DSPy (ex: "gemini_flash_2_0_dspy")
            model_config: Configuration complète des modèles (depuis models_config.yaml)
            output_dir: Répertoire pour sauvegarder les résultats
        """
        self.campaign_name = campaign_name.lower()
        self.model_name = model_name
        
        # Récupérer la config de la campagne (sauf pour mode unifié)
        if self.campaign_name == 'unified':
            # Mode unifié: pas de campagne spécifique
            self.campaign_config = None
            self.schema_class = None
        else:
            self.campaign_config = get_campaign_config(self.campaign_name)
            self.schema_class = get_schema_class(self.campaign_config['schema_class'])
        
        # Récupérer la config du modèle depuis model_config
        # Chercher d'abord avec le nom exact (avec _dspy), puis sans _dspy comme fallback
        model_key = model_name.replace('_dspy', '')  # Définir model_key pour le fallback
        
        if model_name in model_config:
            model_specific_config = model_config[model_name]
        else:
            # Fallback: chercher sans _dspy
            if model_key in model_config:
                model_specific_config = model_config[model_key]
            else:
                # Dernier fallback: utiliser openrouter
                model_specific_config = model_config.get('openrouter', {})
        
        # Récupérer les paramètres OpenRouter
        openrouter_config = model_config.get('openrouter', {})
        api_key_env = openrouter_config.get('api_key_env', 'OPENROUTER_API_KEY')
        import os
        api_key_value = os.getenv(api_key_env)
        if not api_key_value:
            raise ValueError(f"Clé API non trouvée: {api_key_env}")
        
        api_base = openrouter_config.get('api_base', 'https://openrouter.ai/api/v1')
        
        # Récupérer le model_id pour DSPy
        # DSPy utilise le model_id OpenRouter (ex: "google/gemini-2.0-flash-001")
        dspy_model_id = model_specific_config.get('model_id', model_key)
        
        # Récupérer les paramètres du modèle
        temperature = model_specific_config.get('temperature', 0.1)
        max_tokens = model_specific_config.get('max_tokens', 4096)
        
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        
        # Configurer DSPy avec OpenRouter via LiteLLM
        self.lm = dspy.LM(
            model=dspy_model_id,
            api_key=api_key_value,
            api_base=api_base,
            temperature=temperature,
            max_tokens=max_tokens,
            model_type="chat"
        )
        
        dspy.settings.configure(lm=self.lm)
        
        logger.info(f"DSPy configuré pour campagne '{self.campaign_name}' avec modèle {dspy_model_id}")
    
    def prepare_training_data(
        self,
        csv_path: str,
        uploads_dir: str,
        num_examples: int = 20
    ) -> Tuple[List[dspy.Example], List[dspy.Example]]:
        """
        Prépare les données d'entraînement depuis le CSV.
        
        Args:
            csv_path: Chemin vers le CSV Beko
            uploads_dir: Répertoire des fichiers uploadés
            num_examples: Nombre d'exemples à utiliser
        
        Returns:
            (trainset, devset) - Ensembles d'entraînement et validation
        """
        logger.info(f"Chargement des données depuis {csv_path}")
        
        df = pd.read_csv(csv_path)
        
        # Limiter au nombre d'exemples demandés
        df = df.head(num_examples * 2)  # × 2 pour avoir train + dev
        
        examples = []
        
        for idx, row in df.iterrows():
            # Nom du fichier
            filename = row.get("Facture d'achat ou ticket de caisse", '')
            if pd.isna(filename) or filename == '':
                continue
            
            file_path = Path(uploads_dir) / filename.strip()
            
            if not file_path.exists():
                logger.warning(f"Fichier introuvable: {file_path}")
                continue
            
            # Encoder l'image ou PDF
            try:
                is_pdf = str(file_path).lower().endswith('.pdf')
                if is_pdf:
                    # PDF - convertir en mémoire
                    images_b64 = encode_file_to_base64(str(file_path), is_pdf=True, dpi=300)
                    image_b64 = images_b64[0] if images_b64 else None
                else:
                    # Image - encoder
                    if str(file_path).lower().endswith('.png'):
                        image_b64 = encode_image_to_base64(str(file_path))
                    else:
                        images_b64 = encode_file_to_base64(str(file_path), is_pdf=False)
                        image_b64 = images_b64[0] if images_b64 else None
                
                if not image_b64:
                    logger.error(f"Impossible d'encoder le fichier: {file_path}")
                    continue
            except Exception as e:
                logger.error(f"Erreur encodage {file_path}: {e}")
                continue
            
            # Préparer les données du document
            document_data = {
                'image_base64': image_b64,
                'context': f"Document commercial - facture/ticket de caisse"
            }
            
            # Ground truth depuis le CSV
            ground_truth = {
                'civilite': row.get('Civilité'),
                'prenom': row.get('Prénom'),
                'nom': row.get('Nom'),
                'raison_sociale': row.get('Raison Sociale'),
                'telephone': row.get('Téléphone'),
                'email': row.get('Email'),
                'date_naissance': row.get('Date / année de naissance'),
                'adresse': row.get('Adresse'),
                'complement_adresse': row.get('Complément adresse'),
                'code_postal': row.get('Code postal'),
                'ville': row.get('Ville'),
                'pays': row.get('Pays'),
                'iban': row.get('Iban'),
                'enseigne': row.get('Enseigne'),
                'point_vente': row.get('Point de vente'),
                'code_postal_pdv': row.get('Code postal Point de vente'),
                'ville_pdv': row.get('Ville Point de vente'),
                'numero_facture': row.get("Facture d'achat ou ticket de caisse"),
                'date_achat': row.get('Date / année de naissance'),  # Adapter selon CSV
                'montant_total': row.get('Montant total de la facture'),
                'montant_eligible': row.get('Detail des prix'),
                'references': row.get('Références'),
                'gencode': row.get('Numero de série'),
                'numero_serie': row.get('Numero de série')
            }
            
            # Créer l'exemple DSPy
            example = create_training_example(document_data, ground_truth)
            examples.append(example)
            
            logger.info(f"Exemple {len(examples)}/{num_examples * 2} préparé")
        
        # Split train/dev (80/20)
        split_idx = int(len(examples) * 0.8)
        trainset = examples[:split_idx]
        devset = examples[split_idx:]
        
        logger.info(f"✓ {len(trainset)} exemples d'entraînement")
        logger.info(f"✓ {len(devset)} exemples de validation")
        
        return trainset, devset
    
    def optimize(
        self,
        trainset: List[dspy.Example],
        devset: List[dspy.Example],
        max_bootstrapped_demos: int = 3,  # Réduit de 4 à 3 pour éviter saturation 8 MB
        max_labeled_demos: int = 5  # Réduit de 8 à 5 pour éviter saturation 8 MB
    ):
        """
        Optimise le module avec BootstrapFewShot.
        
        Args:
            trainset: Ensemble d'entraînement
            devset: Ensemble de validation
            max_bootstrapped_demos: Nombre max d'exemples bootstrappés
            max_labeled_demos: Nombre max d'exemples labellisés
        
        Returns:
            Module optimisé (spécifique à la campagne)
        """
        logger.info(f"Démarrage de l'optimisation DSPy pour campagne '{self.campaign_name}'...")
        
        # Créer le module de base
        if self.campaign_name == 'unified':
            # Mode unifié: utiliser le module multi-campagnes
            module_class = create_unified_module()
            base_module = module_class()
            # Pour la métrique, utiliser une métrique générique (ou la première campagne)
            # On peut utiliser beko comme référence pour la structure
            from src.common.pydantic_schemas import get_schema_class
            from src.common.campaign_config import get_campaign_config
            ref_campaign = 'beko'
            ref_config = get_campaign_config(ref_campaign)
            ref_schema = get_schema_class(ref_config['schema_class'])
            metric = CampaignMetric(ref_campaign, ref_schema)
        else:
            # Mode campagne spécifique
            module_class = create_campaign_module(self.campaign_name)
            base_module = module_class()
            metric = CampaignMetric(self.campaign_name, self.schema_class)
        
        # Optimiseur BootstrapFewShot
        optimizer = dspy.BootstrapFewShot(
            metric=metric,
            max_bootstrapped_demos=max_bootstrapped_demos,
            max_labeled_demos=max_labeled_demos
        )
        
        # Lancer l'optimisation
        logger.info("Compilation du module optimisé...")
        # BootstrapFewShot.compile() prend seulement le module et le trainset
        # Le valset est utilisé via la métrique pour évaluer les combinaisons
        optimized_module = optimizer.compile(
            base_module,
            trainset=trainset
        )
        
        logger.info("✓ Optimisation terminée")
        
        return optimized_module
    
    def evaluate(
        self,
        module,
        testset: List[dspy.Example]
    ) -> Dict:
        """
        Évalue un module sur un ensemble de test.
        
        Args:
            module: Module à évaluer
            testset: Ensemble de test
        
        Returns:
            Résultats d'évaluation
        """
        logger.info(f"Évaluation sur {len(testset)} exemples...")
        
        metric = CampaignMetric(self.campaign_name, self.schema_class)
        scores = []
        
        for example in testset:
            prediction = module(
                document_image=example.document_image,
                context=example.context
            )
            
            score = metric(example, prediction)
            scores.append(score)
        
        results = {
            'num_examples': len(testset),
            'mean_score': sum(scores) / len(scores) if scores else 0,
            'min_score': min(scores) if scores else 0,
            'max_score': max(scores) if scores else 0,
            'scores': scores
        }
        
        logger.info(f"✓ Score moyen: {results['mean_score']:.2%}")
        
        return results
    
    def save_optimized_module(
        self,
        module,
        save_path: str
    ):
        """
        Sauvegarde le module optimisé.
        
        Args:
            module: Module à sauvegarder
            save_path: Chemin de sauvegarde
        """
        module.save(save_path)
        logger.info(f"✓ Module sauvegardé: {save_path}")
    
    def save_results(self, results: Dict, filename: str = "optimization_results.json"):
        """Sauvegarde les résultats d'optimisation."""
        output_path = self.output_dir / filename
        
        with open(output_path, 'w') as f:
            json.dump(results, f, indent=2)
        
        logger.info(f"✓ Résultats sauvegardés: {output_path}")


# Alias pour compatibilité (legacy)
class BekoOptimizer(CampaignOptimizer):
    """Alias pour compatibilité avec le code existant."""
    
    def __init__(self, model_name: str, model_config: Dict, **kwargs):
        # Appeler avec campaign='beko' par défaut
        super().__init__(
            campaign_name='beko',
            model_name=model_name,
            model_config=model_config,
            **kwargs
        )


# Alias pour la métrique (legacy)
BekoMetric = CampaignMetric


def main():
    """Point d'entrée pour l'optimisation DSPy standalone."""
    import argparse
    import os
    
    parser = argparse.ArgumentParser(description="Optimisation DSPy pour Beko")
    parser.add_argument("--csv", required=True, help="Chemin vers le CSV")
    parser.add_argument("--uploads-dir", required=True, help="Répertoire des uploads")
    parser.add_argument("--model", default="google/gemini-flash-1.5", help="Modèle à utiliser")
    parser.add_argument("--num-examples", type=int, default=20, help="Nombre d'exemples")
    parser.add_argument("--output-dir", default="results/dspy_optimization", help="Répertoire de sortie")
    
    args = parser.parse_args()
    
    # Charger la clé API
    api_key = os.getenv('OPENROUTER_API_KEY')
    if not api_key:
        raise ValueError("OPENROUTER_API_KEY non définie")
    
    # Créer l'optimiseur
    optimizer = BekoOptimizer(
        model_name=args.model,
        api_key=api_key,
        api_base="https://openrouter.ai/api/v1",
        output_dir=args.output_dir
    )
    
    # Préparer les données
    trainset, devset = optimizer.prepare_training_data(
        csv_path=args.csv,
        uploads_dir=args.uploads_dir,
        num_examples=args.num_examples
    )
    
    # Optimiser
    base_module = BekoExtractionModule()
    optimized_module = optimizer.optimize(trainset, devset)
    
    # Évaluer baseline vs optimisé
    logger.info("\n" + "="*60)
    logger.info("ÉVALUATION BASELINE")
    logger.info("="*60)
    baseline_results = optimizer.evaluate(base_module, devset)
    
    logger.info("\n" + "="*60)
    logger.info("ÉVALUATION OPTIMISÉE")
    logger.info("="*60)
    optimized_results = optimizer.evaluate(optimized_module, devset)
    
    # Sauvegarder
    results = {
        'baseline': baseline_results,
        'optimized': optimized_results,
        'improvement': optimized_results['mean_score'] - baseline_results['mean_score']
    }
    
    optimizer.save_results(results)
    optimizer.save_optimized_module(
        optimized_module,
        str(optimizer.output_dir / f"{args.model.replace('/', '_')}_optimized.json")
    )
    
    logger.info("\n" + "="*60)
    logger.info(f"AMÉLIORATION: {results['improvement']:+.2%}")
    logger.info("="*60)


if __name__ == "__main__":
    main()