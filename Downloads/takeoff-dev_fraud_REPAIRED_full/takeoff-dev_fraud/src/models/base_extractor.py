"""
Classe de base abstraite pour les extracteurs de données
Tous les modèles (Gemini, Claude) héritent de cette classe
"""

from abc import ABC, abstractmethod
import time
import logging
from typing import Dict, List, Any, Optional, Tuple
from datetime import datetime
import json
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock


from src.common.pydantic_schemas import (
    DocumentInfo,
    FactureTicketExtraction,
    DocumentEvaluation,
    ParticipationEvaluation,
    CampagneEvaluation
)
from src.common.quality_control import QualityController
from src.common.evaluation_metrics import MetricsEvaluator
from src.common.utils import save_json, save_jsonl, encode_image_to_base64, encode_file_to_base64


logger = logging.getLogger(__name__)


class BaseExtractor(ABC):
    """Classe de base pour tous les extracteurs"""
    
    def __init__(
        self,
        model_name: str,
        model_config: Dict,
        quality_controller: QualityController,
        metrics_evaluator: MetricsEvaluator,
        output_dir: str
    ):
        """
        Args:
            model_name: Nom du modèle
            model_config: Configuration du modèle
            quality_controller: Contrôleur de qualité
            metrics_evaluator: Évaluateur de métriques
            output_dir: Répertoire de sortie pour les résultats
        """
        self.model_name = model_name
        self.model_config = model_config
        self.quality_controller = quality_controller
        self.metrics_evaluator = metrics_evaluator
        self.output_dir = output_dir
        
        # Pour les extracteurs DSPy, utiliser des images réduites pour éviter limite tokens
        self.use_reduced_images = '_dspy' in model_name.lower()
        
        self.results = []
        self.errors = []
        
        # Pour la parallélisation
        # La config peut être au niveau racine ou dans la section du modèle
        # Forcer le mode séquentiel si max_parallel_requests n'est pas explicitement défini
        if model_name in model_config:
            # Config est dans la section du modèle
            model_specific_config = model_config[model_name]
            self.max_workers = model_specific_config.get('max_parallel_requests', 1)  # Par défaut 1 (séquentiel)
            self.max_requests_per_minute = model_specific_config.get('max_requests_per_minute', 20)
        else:
            # Config est au niveau racine (legacy)
            self.max_workers = model_config.get('max_parallel_requests', 1)  # Par défaut 1 (séquentiel)
        self.max_requests_per_minute = model_config.get('max_requests_per_minute', 20)
        
        self.save_lock = Lock()  # Lock pour la sauvegarde thread-safe
        
        logger.info(f"Initialisation extracteur: {model_name} (max_parallel={self.max_workers})")
    
    @abstractmethod
    def extract_from_single_image(
        self, 
        image_path: str, 
        context: Dict
    ) -> FactureTicketExtraction:
        """
        Extrait les données d'une seule image
        À implémenter par chaque modèle spécifique
        
        Args:
            image_path: Chemin vers l'image PNG
            context: Contexte (campagne, type document, etc.)
        
        Returns:
            FactureTicketExtraction avec les données extraites
        """
        pass
    
    @abstractmethod
    def extract_from_multiple_images(
        self, 
        image_paths: List[str], 
        context: Dict
    ) -> FactureTicketExtraction:
        """
        Extrait les données de plusieurs images (document multi-pages)
        À implémenter par chaque modèle spécifique
        
        Args:
            image_paths: Liste de chemins vers les images PNG
            context: Contexte
        
        Returns:
            FactureTicketExtraction avec les données extraites
        """
        pass
    
    @abstractmethod
    def extract_from_base64_images(
        self,
        images_b64: List[str],
        context: Dict
    ) -> FactureTicketExtraction:
        """
        Extrait les données directement depuis des images base64 déjà préprocessées.
        Cette méthode est utilisée après le contrôle qualité pour éviter le double preprocessing.
        À implémenter par chaque modèle spécifique.
        
        Args:
            images_b64: Liste des images encodées en base64 (déjà préprocessées)
            context: Contexte d'extraction
        
        Returns:
            FactureTicketExtraction avec les données extraites
        """
        pass
    
    def extract_from_document(
        self,
        document_info: DocumentInfo,
        context: Dict
    ) -> FactureTicketExtraction:
        """
        Extrait les données d'un document (gère mono et multi-pages)
        Supporte maintenant les fichiers originaux (PDF, JPG) en plus des PNG
        
        Args:
            document_info: Informations sur le document
            context: Contexte d'extraction
        
        Returns:
            FactureTicketExtraction
        """
        pages = document_info.pages_png
        
        # Détecter si c'est un fichier PDF (peut être dans pages_png maintenant)
        # Pour les PDFs, on passe le fichier directement (sera converti en mémoire)
        if len(pages) == 1:
            # Vérifier si c'est un PDF
            file_path = pages[0]
            is_pdf = file_path.lower().endswith('.pdf')
            
            if is_pdf:
                # Pour les PDFs, on peut avoir plusieurs pages mais un seul fichier
                # extract_from_multiple_images gère la conversion PDF multi-pages
                logger.debug(f"Extraction PDF: {document_info.document_id}")
                return self.extract_from_multiple_images(pages, context)
            else:
                logger.debug(f"Extraction single image: {document_info.document_id}")
                return self.extract_from_single_image(pages[0], context)
        else:
            logger.debug(f"Extraction multi-images ({len(pages)} pages): {document_info.document_id}")
            return self.extract_from_multiple_images(pages, context)
    
    def process_document(
        self,
        document_info: DocumentInfo,
        ground_truth: Optional[Dict],
        context: Dict
    ) -> DocumentEvaluation:
        """
        Pipeline complet pour un document:
        1. Contrôle qualité
        2. Extraction (si exploitable)
        3. Validation Pydantic
        4. Évaluation vs vérité terrain
        
        Args:
            document_info: Informations sur le document
            ground_truth: Vérité terrain (données CSV)
            context: Contexte
        
        Returns:
            DocumentEvaluation avec tous les résultats
        """
        logger.info(f"Traitement document: {document_info.document_id}")
        
        start_time = time.time()
        
        # Initialiser l'évaluation du document
        # Gérer le cas où nombre_pages est None ou invalide
        num_pages_safe = document_info.nombre_pages if (document_info.nombre_pages is not None and document_info.nombre_pages > 0) else 1
        doc_eval = DocumentEvaluation(
            document_id=document_info.document_id,
            participation_id=document_info.participation_id,
            campagne_id=document_info.campagne_id,
            type_document=document_info.type_document,
            nombre_pages=num_pages_safe,
            pages_traitees=document_info.pages_png,
            exploitable=False,
            red_flag=False,
            modele_utilise=self.model_name
        )
        
        # Ajouter le ground truth immédiatement (même si le document n'est pas exploitable)
        if ground_truth:
            doc_eval.donnees_verite_terrain = ground_truth
        
        # Ajouter le type de source si disponible dans DocumentInfo
        if hasattr(document_info, 'source_type'):
            doc_eval.source_type = document_info.source_type
        if hasattr(document_info, 'original_filename'):
            doc_eval.original_filename = document_info.original_filename
        
        try:
            # Étape 1: Preprocessing D'ABORD - Convertir toutes les pages en base64
            # Cette approche garantit que le QC évalue exactement ce qui sera envoyé au modèle
            logger.debug(f"Preprocessing de {len(document_info.pages_png)} pages...")
            pages_base64 = []
            pages_base64_mapping = []  # Pour garder trace de quelle base64 correspond à quelle page
            
            for page_path in document_info.pages_png:
                try:
                    is_pdf = page_path.lower().endswith('.pdf')
                    
                    if is_pdf:
                        # PDF : convertir en base64 (toutes les pages)
                        # Pour DSPy, utiliser des paramètres très réduits pour éviter limite tokens
                        if self.use_reduced_images:
                            # Gemini Flash 2.0 a une limite de ~1M tokens (1048575)
                            # Réduire drastiquement : dpi=60, max_dimension=200 pour éviter dépassement
                            pdf_images_b64 = encode_file_to_base64(page_path, is_pdf=True, dpi=60, max_dimension=200)
                        else:
                            # Utiliser DPI 250 pour bon compromis qualité/vitesse (qualité préservée pour évaluations)
                            pdf_images_b64 = encode_file_to_base64(page_path, is_pdf=True, dpi=250, max_dimension=3072)
                        pages_base64.extend(pdf_images_b64)
                        # Garder trace : chaque page base64 correspond au même fichier PDF
                        for img_b64 in pdf_images_b64:
                            pages_base64_mapping.append(page_path)
                    else:
                        # Image : convertir en base64 avec preprocessing
                        # ⚡ OPTIMISÉ : Utiliser max_dimension réduit pour accélérer
                        # Utiliser encode_file_to_base64 pour garantir le preprocessing (même pour PNG)
                        # Pour DSPy, utiliser des paramètres très réduits pour éviter limite tokens
                        if self.use_reduced_images:
                            # Réduire drastiquement : max_dimension=200 pour éviter dépassement de limite tokens
                            img_list = encode_file_to_base64(page_path, is_pdf=False, max_dimension=200)
                        else:
                            # Utiliser max_dimension 3072 pour bon compromis qualité/vitesse (qualité préservée)
                            img_list = encode_file_to_base64(page_path, is_pdf=False, max_dimension=3072)
                        pages_base64.extend(img_list)
                        for img_b64 in img_list:
                            pages_base64_mapping.append(page_path)
                except Exception as e:
                    logger.error(f"Erreur preprocessing {page_path}: {e}")
                    # En cas d'erreur, marquer comme non exploitable
                    pages_base64.append(None)
                    pages_base64_mapping.append(page_path)
            
            # Étape 2: Contrôle qualité sur images base64 préprocessées
            quality_checks = []
            exploitable_base64 = []
            exploitable_indices = []
            
            for idx, (img_b64, original_path) in enumerate(zip(pages_base64, pages_base64_mapping)):
                if img_b64 is None:
                    # Erreur de preprocessing - créer un check d'échec manuellement
                    from src.common.pydantic_schemas import ImageQualityCheck
                    check = ImageQualityCheck(
                        image_path=original_path,
                        timestamp_check=datetime.now(),
                        resolution=(0, 0),
                        taille_fichier_ko=0.0,
                        niveau_1_passe=False,
                        exploitable=False,
                        red_flag=True,
                        categorie_red_flag="erreur_preprocessing",
                        commentaire_systeme="Erreur lors du preprocessing"
                    )
                    quality_checks.append(check)
                    continue
                
                # QC sur l'image base64 préprocessée
                check = self.quality_controller.check_image_quality_from_base64(img_b64, original_path)
                quality_checks.append(check)
                
                if check.exploitable:
                    exploitable_base64.append(img_b64)
                    exploitable_indices.append(idx)
            
            # RÈGLE STRICTE : TOUTES les pages doivent être exploitables pour qu'un document soit considéré comme exploitable
            # Si une seule page échoue le contrôle qualité, le document entier est rejeté
            doc_eval.exploitable = len(exploitable_base64) == len(pages_base64) and len(exploitable_base64) > 0
            
            if not doc_eval.exploitable:
                doc_eval.red_flag = True
                if len(exploitable_base64) == 0:
                    logger.warning(f"✗ Document non exploitable: {document_info.document_id} (aucune page exploitable sur {len(pages_base64)})")
                else:
                    logger.warning(
                        f"✗ Document non exploitable: {document_info.document_id} "
                        f"({len(exploitable_base64)}/{len(pages_base64)} pages exploitables - TOUTES les pages doivent être exploitables)"
                    )
            
            # Sauvegarder le premier check (ou le pire) comme représentatif
            doc_eval.qualite_check = quality_checks[0] if quality_checks else None
            
            # PROTECTION CRITIQUE : Ne jamais envoyer un document non exploitable au modèle
            # Cette vérification doit être faite AVANT toute tentative d'extraction
            if not exploitable_base64 or len(exploitable_base64) == 0:
                # Aucune image exploitable : rejeter immédiatement
                doc_eval.exploitable = False
                doc_eval.red_flag = True
                doc_eval.erreurs.append("Document non exploitable (échec contrôle qualité - aucune page exploitable)")
                # IMPORTANT: Mettre les métriques à None pour exclure ce document des calculs de précision
                doc_eval.precision_document = None
                doc_eval.taux_completion_document = None
                doc_eval.score_qualite_document = None
                doc_eval.champs_evalues = None
                
                # Récupérer la raison du rejet depuis le check qualité
                rejection_reason = "Aucune page exploitable"
                if doc_eval.qualite_check:
                    rejection_reason = doc_eval.qualite_check.commentaire_systeme or rejection_reason
                    if doc_eval.qualite_check.red_flag:
                        rejection_reason += f" (red_flag: {doc_eval.qualite_check.categorie_red_flag})"
                
                logger.warning(
                    f"🚫 Document rejeté par contrôle qualité: {document_info.document_id} - "
                    f"Raison: {rejection_reason}"
                )
                # RETOUR IMMÉDIAT : ne pas continuer vers l'extraction
                return doc_eval
            
            # Vérification supplémentaire : s'assurer que doc_eval.exploitable est cohérent
            if not doc_eval.exploitable:
                # Si exploitable_base64 n'est pas vide mais doc_eval.exploitable est False,
                # c'est une incohérence - corriger et rejeter quand même par sécurité
                doc_eval.exploitable = False
                doc_eval.red_flag = True
                doc_eval.erreurs.append("Document non exploitable (incohérence détectée dans le contrôle qualité)")
                # IMPORTANT: Mettre les métriques à None pour exclure ce document des calculs de précision
                doc_eval.precision_document = None
                doc_eval.taux_completion_document = None
                doc_eval.score_qualite_document = None
                doc_eval.champs_evalues = None
                logger.error(
                    f"🚫 ERREUR: Incohérence détectée pour {document_info.document_id} - "
                    f"exploitable_base64={len(exploitable_base64)} mais doc_eval.exploitable=False. "
                    f"Rejet par sécurité."
                )
                # RETOUR IMMÉDIAT : ne pas continuer vers l'extraction
                return doc_eval
            
            # Étape 3: Extraction des données avec images base64 déjà préparées
            # VÉRIFICATION FINALE DE SÉCURITÉ : s'assurer qu'on a bien des images exploitables
            # avant d'appeler le modèle (double protection)
            if not exploitable_base64 or len(exploitable_base64) == 0 or not doc_eval.exploitable:
                doc_eval.exploitable = False
                doc_eval.red_flag = True
                doc_eval.erreurs.append("Document non exploitable (vérification finale avant extraction)")
                # IMPORTANT: Mettre les métriques à None pour exclure ce document des calculs de précision
                doc_eval.precision_document = None
                doc_eval.taux_completion_document = None
                doc_eval.score_qualite_document = None
                doc_eval.champs_evalues = None
                logger.error(
                    f"🚫 ERREUR CRITIQUE: Tentative d'extraction bloquée pour {document_info.document_id} - "
                    f"exploitable_base64={len(exploitable_base64) if exploitable_base64 else 0}, "
                    f"doc_eval.exploitable={doc_eval.exploitable}"
                )
                return doc_eval
            
            # Ajouter le type de document au contexte pour adapter le prompt
            context_with_type = context.copy()
            context_with_type['type_document'] = document_info.type_document
            if hasattr(document_info, 'document_column'):
                context_with_type['document_column'] = document_info.document_column
            
            logger.debug(f"Extraction en cours avec {len(exploitable_base64)}/{len(pages_base64)} pages exploitables...")
            donnees_extraites = self.extract_from_base64_images(exploitable_base64, context_with_type)
            doc_eval.donnees_extraites = donnees_extraites
            
            # Étape 3: Évaluation vs vérité terrain (si disponible)
            # Note: ground_truth a déjà été assigné plus haut, mais on évalue ici
            if ground_truth and donnees_extraites:
                # Passer le type de document et la campagne pour filtrer les champs attendus
                document_type = document_info.type_document if hasattr(document_info, 'type_document') else None
                document_column = document_info.document_column if hasattr(document_info, 'document_column') else None
                campaign_name = context.get('campagne_id') or context.get('campaign_name')
                
                evaluation_results = self.metrics_evaluator.evaluate_document(
                    donnees_extraites,
                    ground_truth,
                    document_type=document_type,
                    document_column=document_column,
                    campaign_name=campaign_name
                )
                
                doc_eval.champs_evalues = evaluation_results['champs_evalues']
                doc_eval.precision_document = evaluation_results['precision_document']
                doc_eval.taux_completion_document = evaluation_results['taux_completion_document']
                doc_eval.score_qualite_document = evaluation_results['score_qualite_document']
                
                # Log détaillé pour les documents partiels avec précision=0%
                if doc_eval.precision_document == 0.0 and doc_eval.taux_completion_document == 1.0:
                    # Afficher les valeurs extraites vs attendues pour debug
                    if doc_eval.champs_evalues:
                        for field_name, field_eval in doc_eval.champs_evalues.items():
                            if field_eval.get('attendu') is not None:
                                # Pour les documents numero_serie uniquement, ajouter les valeurs de références et gencode du CSV
                                if document_info.type_document == 'numero_serie' and field_name == 'numero_serie':
                                    csv_raw = ground_truth.get('_csv_raw', {}) if ground_truth else {}
                                    references_csv = csv_raw.get('references') if csv_raw.get('references') is not None else 'N/A'
                                    gencode_csv = csv_raw.get('gencode') if csv_raw.get('gencode') is not None else 'N/A'
                                    logger.warning(
                                        f"  ⚠️  {field_name}: extrait='{field_eval.get('extrait')}', "
                                        f"attendu='{field_eval.get('attendu')}' | "
                                        f"CSV Références='{references_csv}' | "
                                        f"CSV Gencode='{gencode_csv}'"
                                    )
                                else:
                                    # Pour les autres documents (factures, etc.), log simple
                                    logger.warning(
                                        f"  ⚠️  {field_name}: extrait='{field_eval.get('extrait')}', "
                                        f"attendu='{field_eval.get('attendu')}'"
                                    )
                
                # Gérer le cas où precision_document ou taux_completion_document sont None
                precision_str = f"{doc_eval.precision_document:.2%}" if doc_eval.precision_document is not None else "N/A"
                completion_str = f"{doc_eval.taux_completion_document:.2%}" if doc_eval.taux_completion_document is not None else "N/A"
                logger.info(
                    f"✓ Extraction réussie: précision={precision_str}, "
                    f"complétion={completion_str}"
                )
            else:
                logger.info(f"✓ Extraction réussie (pas de vérité terrain)")
            
        except Exception as e:
            logger.error(f"✗ Erreur traitement {document_info.document_id}: {e}")
            doc_eval.erreurs.append(str(e))
            self.errors.append({
                "document_id": document_info.document_id,
                "error": str(e)
            })
        
        # Temps de traitement
        end_time = time.time()
        doc_eval.temps_traitement_ms = int((end_time - start_time) * 1000)
        
        # Coût (à calculer selon le modèle)
        # Gérer le cas où nombre_pages est None ou invalide
        num_pages = document_info.nombre_pages if (document_info.nombre_pages is not None and document_info.nombre_pages > 0) else 1
        doc_eval.cout_inference = self.estimate_cost(num_pages)
        
        return doc_eval
    
    @abstractmethod
    def estimate_cost(self, num_pages: int) -> float:
        """
        Estime le coût d'inférence pour un document
        À implémenter par chaque modèle
        
        Args:
            num_pages: Nombre de pages du document
        
        Returns:
            Coût estimé en euros
        """
        pass
    
    def process_campaign(
        self,
        documents: List[DocumentInfo],
        ground_truths: Dict[str, Dict],
        context: Dict,
        resume: bool = True
    ) -> CampagneEvaluation:
        """
        Traite une campagne complète avec support de reprise
        
        Args:
            documents: Liste de DocumentInfo
            ground_truths: Dict {document_id: ground_truth_data}
            context: Contexte de la campagne
            resume: Si True, charge les résultats existants et reprend depuis l'arrêt
        
        Returns:
            CampagneEvaluation avec résultats agrégés
        """
        # Charger les résultats existants si reprise activée
        existing_results = {}
        if resume:
            existing_results = self.load_existing_results()
            if existing_results:
                logger.info(f"🔄 Mode reprise activé: {len(existing_results)} documents déjà traités")
        
        # Filtrer les documents déjà traités
        documents_to_process = []
        document_evaluations = list(existing_results.values())  # Démarrer avec les existants
        existing_doc_ids = set(existing_results.keys())
        
        for doc_info in documents:
            doc_id = doc_info.document_id
            if doc_id in existing_doc_ids:
                logger.debug(f"⏭️  Document déjà traité: {doc_id}")
            else:
                documents_to_process.append(doc_info)
        
        total_docs = len(documents)
        remaining_docs = len(documents_to_process)
        logger.info(f"Début traitement campagne: {total_docs} documents au total")
        if existing_results:
            logger.info(f"  → {len(existing_results)} déjà traités, {remaining_docs} restants à traiter")
        
        # NOUVELLE LOGIQUE : Grouper par participation et valider TOUS les documents avant traitement
        # Si un seul document d'une participation échoue le contrôle qualité, rejeter toute la participation
        participations_dict = {}
        for doc_info in documents_to_process:
            part_id = doc_info.participation_id
            if part_id not in participations_dict:
                participations_dict[part_id] = []
            participations_dict[part_id].append(doc_info)
        
        logger.info(f"📋 {len(participations_dict)} participations à traiter")
        
        # Fonction pour valider une participation complète (contrôle qualité sur tous les documents)
        def validate_participation(docs: List[DocumentInfo]) -> Tuple[bool, List[DocumentInfo]]:
            """
            Valide tous les documents d'une participation.
            Retourne (tous_valides, documents_valides)
            Si un seul document échoue, toute la participation est rejetée.
            """
            valid_docs = []
            part_id = docs[0].participation_id if docs else "unknown"
            logger.info(f"🔍 Validation participation: {part_id} ({len(docs)} documents)")
            
            # Logger les seuils utilisés pour le contrôle qualité
            logger.debug(
                f"  📊 Seuils contrôle qualité: "
                f"netteté_standard={self.quality_controller.min_sharpness}, "
                f"netteté_préprocessé={max(self.quality_controller.min_sharpness * 0.7, 20)}, "
                f"contraste_standard={self.quality_controller.min_contrast}, "
                f"contraste_préprocessé={max(self.quality_controller.min_contrast * 0.7, 15)}"
            )
            
            for doc_idx, doc_info in enumerate(docs, 1):
                logger.debug(f"  📄 Document {doc_idx}/{len(docs)}: {doc_info.document_id}")
                
                # Faire uniquement le contrôle qualité (sans extraction)
                try:
                    # IMPORTANT: Pour le contrôle qualité, utiliser TOUJOURS les images originales
                    # (sans réduction), même pour DSPy. La réduction sera faite plus tard dans process_document.
                    # Cela évite que la réduction artificielle (200px) fasse échouer le contrôle qualité.
                    pages_base64 = []
                    pages_base64_mapping = []
                    
                    for page_path in doc_info.pages_png:
                        try:
                            is_pdf = page_path.lower().endswith('.pdf')
                            if is_pdf:
                                # Toujours utiliser dpi=300 pour le contrôle qualité (images originales)
                                pdf_images_b64 = encode_file_to_base64(page_path, is_pdf=True, dpi=300)
                                pages_base64.extend(pdf_images_b64)
                                # Garder trace : chaque page base64 correspond au même fichier PDF
                                for img_b64 in pdf_images_b64:
                                    pages_base64_mapping.append(page_path)
                            else:
                                # Toujours utiliser les images originales pour le contrôle qualité
                                # Utiliser max_dimension 3072 pour préserver la qualité
                                img_list = encode_file_to_base64(page_path, is_pdf=False, max_dimension=3072)
                                pages_base64.extend(img_list)
                                for img_b64 in img_list:
                                    pages_base64_mapping.append(page_path)
                        except Exception as e:
                            logger.error(
                                f"✗ Participation {part_id} rejetée - Erreur preprocessing {page_path}: {e}"
                            )
                            return False, []  # Erreur de preprocessing = participation rejetée
                    
                    logger.debug(f"    → {len(pages_base64)} pages préprocessées pour contrôle qualité (images originales)")
                    
                    # Contrôle qualité sur toutes les pages (images originales)
                    exploitable_base64 = []
                    quality_checks = []
                    empty_pages_indices = []  # Pages vides détectées
                    
                    for page_idx, (img_b64, original_path) in enumerate(zip(pages_base64, pages_base64_mapping), 1):
                        check = self.quality_controller.check_image_quality_from_base64(img_b64, original_path)
                        quality_checks.append(check)
                        
                        # Détecter les pages vides : netteté très basse ET contraste très bas
                        # Les pages vides ont naturellement des scores très bas car il n'y a pas de contenu
                        is_empty_page = (
                            check.score_nettete is not None and check.score_nettete < 5.0 and
                            check.score_contraste is not None and check.score_contraste < 20.0
                        )
                        
                        if is_empty_page:
                            empty_pages_indices.append(page_idx - 1)  # 0-indexed
                            logger.info(
                                f"      📄 Page {page_idx} détectée comme vide (netteté={check.score_nettete}, "
                                f"contraste={check.score_contraste}) - IGNORÉE dans la validation"
                            )
                            # Les pages vides sont considérées comme "exploitables" pour la validation
                            # car elles ne doivent pas faire échouer le document
                            exploitable_base64.append(img_b64)
                            continue
                        
                        # Logger les métriques pour chaque page non-vide
                        logger.debug(
                            f"      Page {page_idx}: résolution={check.resolution}, "
                            f"netteté={check.score_nettete}, contraste={check.score_contraste}, "
                            f"exploitable={check.exploitable}"
                        )
                        
                        if check.exploitable:
                            exploitable_base64.append(img_b64)
                        else:
                            # Logger les détails du rejet avec les seuils
                            min_sharpness_preprocessed = max(self.quality_controller.min_sharpness * 0.7, 20)
                            min_contrast_preprocessed = max(self.quality_controller.min_contrast * 0.7, 15)
                            
                            logger.warning(
                                f"    ⚠️  Page {page_idx} rejetée: {Path(original_path).name} - "
                                f"Raison: {check.commentaire_systeme or 'Non exploitable'}"
                            )
                            logger.warning(
                                f"      Métriques: netteté={check.score_nettete} (seuil={min_sharpness_preprocessed}), "
                                f"contraste={check.score_contraste} (seuil={min_contrast_preprocessed}), "
                                f"résolution={check.resolution}"
                            )
                            if check.problemes_techniques:
                                logger.warning(f"      Problèmes techniques: {', '.join(check.problemes_techniques)}")
                    
                    # TOUTES les pages NON-VIDES doivent être exploitables
                    # Les pages vides sont ignorées dans la validation
                    non_empty_pages_count = len(pages_base64) - len(empty_pages_indices)
                    non_empty_exploitable_count = len(exploitable_base64) - len(empty_pages_indices)
                    
                    if non_empty_pages_count == 0:
                        # Toutes les pages sont vides - rejeter le document
                        logger.warning(
                            f"✗ Participation {part_id} REJETÉE - "
                            f"Document {doc_info.document_id} : toutes les pages sont vides"
                        )
                        return False, []
                    elif non_empty_exploitable_count == non_empty_pages_count and non_empty_exploitable_count > 0:
                        valid_docs.append(doc_info)
                        empty_info = f" ({len(empty_pages_indices)} page(s) vide(s) ignorée(s))" if empty_pages_indices else ""
                        logger.info(
                            f"    ✓ Document {doc_info.document_id} validé "
                            f"({non_empty_exploitable_count}/{non_empty_pages_count} pages non-vides OK{empty_info})"
                        )
                    else:
                        logger.warning(
                            f"✗ Participation {part_id} REJETÉE - "
                            f"Document {doc_info.document_id} a échoué le contrôle qualité: "
                            f"{non_empty_exploitable_count}/{non_empty_pages_count} pages non-vides exploitables"
                        )
                        # Logger les détails de tous les checks qui ont échoué (sauf pages vides)
                        for idx, check in enumerate(quality_checks):
                            if idx not in empty_pages_indices and not check.exploitable:
                                logger.warning(
                                    f"      Page {idx+1} rejetée: {check.commentaire_systeme or 'Non exploitable'} "
                                    f"(résolution={check.resolution}, "
                                    f"netteté={check.score_nettete}, "
                                    f"contraste={check.score_contraste})"
                                )
                        return False, []  # Un seul document échoue = participation rejetée
                        
                except Exception as e:
                    logger.error(
                        f"✗ Participation {part_id} REJETÉE - "
                        f"Erreur validation {doc_info.document_id}: {e}",
                        exc_info=True
                    )
                    return False, []  # Erreur = participation rejetée
            
            # Tous les documents sont valides
            logger.info(f"✓ Participation {part_id} VALIDÉE: tous les {len(valid_docs)} documents passent le contrôle qualité")
            return True, valid_docs
        
        # Fonction pour traiter un document individuellement
        def process_single_document(doc_info: DocumentInfo, idx: int) -> DocumentEvaluation:
            """Traite un document et le sauvegarde"""
            logger.info(f"[{len(existing_results) + idx}/{total_docs}] {doc_info.document_id}")
            
            ground_truth = ground_truths.get(doc_info.document_id)
            
            doc_eval = self.process_document(doc_info, ground_truth, context)
            
            # Sauvegarder progressivement (thread-safe)
            if resume and self.output_dir:
                detailed_path = Path(self.output_dir) / "detailed_results.jsonl"
                detailed_path.parent.mkdir(parents=True, exist_ok=True)
                with self.save_lock:  # Thread-safe
                    with open(detailed_path, 'a', encoding='utf-8') as f:
                        detail = self._format_result_detail(doc_eval)
                        f.write(json.dumps(detail, ensure_ascii=False) + '\n')
                logger.debug(f"💾 Document sauvegardé: {doc_eval.document_id}")
            
            return doc_eval
        
        # NOUVELLE LOGIQUE : Valider chaque participation avant traitement
        # Traiter uniquement les participations où TOUS les documents passent le contrôle qualité
        # Si target_validated_documents est défini, continuer jusqu'à atteindre ce nombre
        validated_documents = []
        rejected_participations = []
        processed_participations = set()
        target_validated = context.get('target_validated_documents', None)
        
        if target_validated:
            logger.info(f"🎯 Objectif: {target_validated} documents validés par campagne")
        
        for part_id, docs in participations_dict.items():
            # Si on a atteint le nombre cible de documents validés, arrêter
            if target_validated and len(validated_documents) >= target_validated:
                logger.info(f"✓ Objectif atteint: {len(validated_documents)} documents validés (cible: {target_validated})")
                break
            
            processed_participations.add(part_id)
            is_valid, valid_docs = validate_participation(docs)
            
            if is_valid and len(valid_docs) == len(docs):
                # Tous les documents sont valides, ajouter au traitement
                validated_documents.extend(valid_docs)
                logger.info(f"✓ Participation validée: {part_id} ({len(valid_docs)} documents) - Total validés: {len(validated_documents)}/{target_validated if target_validated else 'N/A'}")
            else:
                # Participation rejetée : créer des DocumentEvaluation rejetés sans envoyer au modèle
                rejected_participations.append(part_id)
                logger.warning(f"✗ Participation rejetée: {part_id} ({len(docs)} documents non traités)")
                
                for doc_info in docs:
                    # Créer un DocumentEvaluation rejeté sans extraction
                    # Gérer le cas où nombre_pages est None ou invalide
                    num_pages_safe = doc_info.nombre_pages if (doc_info.nombre_pages is not None and doc_info.nombre_pages > 0) else 1
                    doc_eval = DocumentEvaluation(
                        document_id=doc_info.document_id,
                        participation_id=doc_info.participation_id,
                        campagne_id=doc_info.campagne_id,
                        type_document=doc_info.type_document,
                        nombre_pages=num_pages_safe,
                        pages_traitees=doc_info.pages_png,
                        exploitable=False,
                        red_flag=True,
                        modele_utilise=self.model_name,
                        precision_document=None,
                        taux_completion_document=None,
                        score_qualite_document=None,
                        champs_evalues=None,
                        erreurs=["Participation rejetée: un ou plusieurs documents ont échoué le contrôle qualité"]
                    )
                    
                    # Ajouter le ground truth si disponible
                    if doc_info.document_id in ground_truths:
                        doc_eval.donnees_verite_terrain = ground_truths[doc_info.document_id]
                    
                    document_evaluations.append(doc_eval)
        
        # Si on n'a pas atteint le nombre cible, continuer avec les participations restantes
        if target_validated and len(validated_documents) < target_validated:
            remaining_participations = [(pid, docs) for pid, docs in participations_dict.items() 
                                       if pid not in processed_participations]
            
            if remaining_participations:
                logger.info(f"📊 Objectif: {target_validated} documents validés, actuellement: {len(validated_documents)}")
                logger.info(f"   Continuation de la validation avec {len(remaining_participations)} participations restantes...")
                
                # Continuer avec les participations restantes
                for part_id, docs in remaining_participations:
                    if len(validated_documents) >= target_validated:
                        break
                    
                    processed_participations.add(part_id)
                    is_valid, valid_docs = validate_participation(docs)
                    
                    if is_valid and len(valid_docs) == len(docs):
                        validated_documents.extend(valid_docs)
                        logger.info(f"✓ Participation validée: {part_id} ({len(valid_docs)} documents) - Total validés: {len(validated_documents)}/{target_validated}")
                    else:
                        rejected_participations.append(part_id)
                        logger.warning(f"✗ Participation rejetée: {part_id} ({len(docs)} documents non traités)")
                        
                        for doc_info in docs:
                            # Gérer le cas où nombre_pages est None ou invalide
                            num_pages_safe = doc_info.nombre_pages if (doc_info.nombre_pages is not None and doc_info.nombre_pages > 0) else 1
                            doc_eval = DocumentEvaluation(
                                document_id=doc_info.document_id,
                                participation_id=doc_info.participation_id,
                                campagne_id=doc_info.campagne_id,
                                type_document=doc_info.type_document,
                                nombre_pages=num_pages_safe,
                                pages_traitees=doc_info.pages_png,
                                exploitable=False,
                                red_flag=True,
                                modele_utilise=self.model_name,
                                precision_document=None,
                                taux_completion_document=None,
                                score_qualite_document=None,
                                champs_evalues=None,
                                erreurs=["Participation rejetée: un ou plusieurs documents ont échoué le contrôle qualité"]
                            )
                            
                            if doc_info.document_id in ground_truths:
                                doc_eval.donnees_verite_terrain = ground_truths[doc_info.document_id]
                            
                            document_evaluations.append(doc_eval)
                
                if len(validated_documents) < target_validated:
                    logger.warning(f"⚠️  Impossible d'atteindre l'objectif de {target_validated} documents validés. Seulement {len(validated_documents)} documents validés disponibles.")
        
        logger.info("="*70)
        logger.info(f"📊 RÉSUMÉ VALIDATION PAR PARTICIPATION")
        logger.info("="*70)
        logger.info(f"  ✓ Participations validées: {len(participations_dict) - len(rejected_participations)}/{len(participations_dict)}")
        logger.info(f"  ✗ Participations rejetées: {len(rejected_participations)}/{len(participations_dict)}")
        logger.info(f"  📄 Documents validés: {len(validated_documents)}")
        logger.info(f"  📄 Documents rejetés: {sum(len(participations_dict[pid]) for pid in rejected_participations)}")
        if rejected_participations:
            logger.info(f"  🚫 Participations rejetées: {', '.join(rejected_participations[:5])}" + 
                       (f" et {len(rejected_participations) - 5} autres" if len(rejected_participations) > 5 else ""))
        logger.info("="*70)
        
        # Traiter uniquement les documents validés
        # Si target_validated est défini, continuer jusqu'à avoir ce nombre de documents exploitables
        if validated_documents:
        # Traiter les documents avec parallélisation
            use_parallel = self.max_workers > 1 and len(validated_documents) > 1
        
        if use_parallel:
            logger.info(f"🚀 Traitement parallèle activé: {self.max_workers} workers")
            
            # Calculer le délai entre requêtes pour respecter le rate limiting
            delay_between_requests = 60.0 / self.max_requests_per_minute
            
            with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
                # Soumettre toutes les tâches
                future_to_doc = {
                    executor.submit(process_single_document, doc_info, idx + 1): (doc_info, idx + 1)
                    for idx, doc_info in enumerate(validated_documents)
                }
                
                # Collecter les résultats au fur et à mesure
                processed_count = 0
                exploitable_count = 0
                for future in as_completed(future_to_doc):
                    try:
                        doc_eval = future.result()
                        document_evaluations.append(doc_eval)
                        processed_count += 1
                        
                        # Compter les documents exploitables ET évalués (avec extraction réussie)
                        # Un document est considéré comme "exploitable et évalué" si :
                        # 1. Il est exploitable (passe le contrôle qualité)
                        # 2. L'extraction a réussi (donnees_extraites n'est pas None)
                        # 3. L'évaluation a été effectuée (champs_evalues n'est pas None ou precision_document n'est pas None)
                        is_fully_processed = (
                            doc_eval.exploitable and 
                            doc_eval.donnees_extraites is not None and
                            (doc_eval.champs_evalues is not None or doc_eval.precision_document is not None)
                        )
                        
                        if is_fully_processed:
                            exploitable_count += 1
                        
                        # Si on a atteint l'objectif de documents exploitables ET évalués, arrêter
                        if target_validated and exploitable_count >= target_validated:
                            logger.info(f"✓ Objectif atteint: {exploitable_count} documents exploitables (cible: {target_validated})")
                            # Annuler les tâches restantes
                            for f in future_to_doc:
                                if not f.done():
                                    f.cancel()
                            break
                        
                        # Rate limiting : ajouter un petit délai pour éviter de saturer l'API
                        if processed_count < len(validated_documents):
                            time.sleep(delay_between_requests / self.max_workers)
                        
                    except Exception as e:
                        doc_info, idx = future_to_doc[future]
                        logger.error(f"✗ Erreur traitement {doc_info.document_id}: {e}")
                        self.errors.append({
                            "document_id": doc_info.document_id,
                            "error": str(e)
                        })
        else:
            # Traitement séquentiel (mode original)
            logger.info("📝 Traitement séquentiel")
            exploitable_count = 0
            for idx, doc_info in enumerate(validated_documents, 1):
                # Si on a atteint l'objectif, arrêter
                if target_validated and exploitable_count >= target_validated:
                    logger.info(f"✓ Objectif atteint: {exploitable_count} documents exploitables (cible: {target_validated})")
                    break
                
                doc_eval = process_single_document(doc_info, idx)
                document_evaluations.append(doc_eval)
                
                # Compter les documents exploitables ET évalués (avec extraction réussie)
                # Un document est considéré comme "exploitable et évalué" si :
                # 1. Il est exploitable (passe le contrôle qualité)
                # 2. L'extraction a réussi (donnees_extraites n'est pas None)
                # 3. L'évaluation a été effectuée (champs_evalues n'est pas None ou precision_document n'est pas None)
                is_fully_processed = (
                    doc_eval.exploitable and 
                    doc_eval.donnees_extraites is not None and
                    (doc_eval.champs_evalues is not None or doc_eval.precision_document is not None)
                )
                
                if is_fully_processed:
                    exploitable_count += 1
                
                # Rate limiting (optimisé : délai réduit car parallélisation gère déjà le rate limiting)
                if idx < len(validated_documents):
                    # En mode séquentiel, respecter strictement le rate limit
                    # En mode parallèle, le délai est déjà géré par delay_between_requests
                    if self.max_workers == 1:
                        time.sleep(60.0 / self.max_requests_per_minute)
                    # En mode parallèle, pas besoin de délai supplémentaire ici
            
            if target_validated and exploitable_count < target_validated:
                logger.warning(f"⚠️  Seulement {exploitable_count} documents exploitables après traitement de {len(validated_documents)} documents validés.")
                logger.info(f"   Objectif: {target_validated} documents exploitables. Continuation de la validation de nouvelles participations...")
                
                # Continuer à valider et traiter jusqu'à avoir 40 documents exploitables
                remaining_participations = [(pid, docs) for pid, docs in participations_dict.items() 
                                           if pid not in processed_participations]
                
                for part_id, docs in remaining_participations:
                    if exploitable_count >= target_validated:
                        break
                    
                    processed_participations.add(part_id)
                    is_valid, valid_docs = validate_participation(docs)
                    
                    if is_valid and len(valid_docs) == len(docs):
                        # Traiter ces nouveaux documents validés
                        logger.info(f"✓ Nouvelle participation validée: {part_id} ({len(valid_docs)} documents) - Traitement...")
                        for doc_info in valid_docs:
                            if exploitable_count >= target_validated:
                                break
                            
                            doc_eval = process_single_document(doc_info, len(document_evaluations) + 1)
                            document_evaluations.append(doc_eval)
                            
                            # Compter les documents exploitables ET évalués (avec extraction réussie)
                            is_fully_processed = (
                                doc_eval.exploitable and 
                                doc_eval.donnees_extraites is not None and
                                (doc_eval.champs_evalues is not None or doc_eval.precision_document is not None)
                            )
                            
                            if is_fully_processed:
                                exploitable_count += 1
                                logger.info(f"  ✓ Document exploitable et évalué: {doc_info.document_id} - Total: {exploitable_count}/{target_validated}")
                            
                            # Rate limiting (optimisé : délai réduit en mode parallèle)
                            if self.max_workers == 1:
                                time.sleep(60.0 / self.max_requests_per_minute)
                            # En mode parallèle, le rate limiting est géré globalement
                    else:
                        rejected_participations.append(part_id)
                        logger.warning(f"✗ Participation rejetée: {part_id}")
                        
                        for doc_info in docs:
                            # Gérer le cas où nombre_pages est None ou invalide
                            num_pages_safe = doc_info.nombre_pages if (doc_info.nombre_pages is not None and doc_info.nombre_pages > 0) else 1
                            doc_eval = DocumentEvaluation(
                                document_id=doc_info.document_id,
                                participation_id=doc_info.participation_id,
                                campagne_id=doc_info.campagne_id,
                                type_document=doc_info.type_document,
                                nombre_pages=num_pages_safe,
                                pages_traitees=doc_info.pages_png,
                                exploitable=False,
                                red_flag=True,
                                modele_utilise=self.model_name,
                                precision_document=None,
                                taux_completion_document=None,
                                score_qualite_document=None,
                                champs_evalues=None,
                                erreurs=["Participation rejetée: un ou plusieurs documents ont échoué le contrôle qualité"]
                            )
                            
                            if doc_info.document_id in ground_truths:
                                doc_eval.donnees_verite_terrain = ground_truths[doc_info.document_id]
                            
                            document_evaluations.append(doc_eval)
                
                if exploitable_count < target_validated:
                    logger.warning(f"⚠️  Impossible d'atteindre l'objectif de {target_validated} documents exploitables. Seulement {exploitable_count} documents exploitables disponibles.")
        
        if not validated_documents:
            logger.warning("⚠️  Aucun document validé à traiter")
        
        # Agréger par participation pour les métriques finales
        participations_results_dict = {}
        for doc_eval in document_evaluations:
            part_id = doc_eval.participation_id
            if part_id not in participations_results_dict:
                participations_results_dict[part_id] = []
            participations_results_dict[part_id].append(doc_eval)
        
        participation_evaluations = []
        for part_id, docs in participations_results_dict.items():
            part_metrics = self.metrics_evaluator.aggregate_participation(docs)
            
            part_eval = ParticipationEvaluation(
                participation_id=part_id,
                campagne_id=context['campagne_id'],
                nombre_documents=len(docs),
                documents=docs,
                **part_metrics
            )
            participation_evaluations.append(part_eval)
        
        # Agréger au niveau campagne
        campaign_metrics = self.metrics_evaluator.aggregate_campaign(
            participation_evaluations,
            document_evaluations
        )
        
        campagne_eval = CampagneEvaluation(
            campagne_id=context['campagne_id'],
            nom_campagne=context.get('nom_campagne', context['campagne_id']),
            modele_utilise=self.model_name,
            nombre_participations=len(participations_results_dict),
            nombre_documents_total=len(documents),
            resultats_documents=document_evaluations,  # Inclure tous les résultats
            **campaign_metrics
        )
        
        logger.info(f"Campagne terminée:")
        logger.info(f"  - Documents traités: {len(document_evaluations)}/{len(documents)}")
        logger.info(f"  - Précision globale: {campagne_eval.precision_globale:.2%}")
        logger.info(f"  - Taux exploitabilité: {campagne_eval.taux_exploitabilite:.2%}")
        logger.info(f"  - Coût total: {campagne_eval.cout_total_inference:.4f}€")
        
        return campagne_eval
    
    def load_existing_results(self) -> Dict[str, DocumentEvaluation]:
        """
        Charge les résultats existants depuis detailed_results.jsonl ou campaign_summary.json
        Permet de reprendre une évaluation interrompue
        
        Returns:
            Dict {document_id: DocumentEvaluation} des documents déjà traités
        """
        if not self.output_dir:
            return {}
        
        output_path = Path(self.output_dir)
        existing_results = {}
        
        # Essayer de charger depuis detailed_results.jsonl (format ligne par ligne)
        detailed_path = output_path / "detailed_results.jsonl"
        if detailed_path.exists() and detailed_path.stat().st_size > 0:
            try:
                logger.info(f"📂 Chargement des résultats existants depuis {detailed_path}")
                with open(detailed_path, 'r', encoding='utf-8') as f:
                    for line in f:
                        if line.strip():
                            try:
                                data = json.loads(line)
                                doc_id = data.get('document_id')
                                if doc_id:
                                    # Convertir le dict en DocumentEvaluation (gérer les champs optionnels)
                                    # Filtrer les None pour éviter les erreurs Pydantic
                                    doc_data = {k: v for k, v in data.items() if v is not None or k in ['exploitable', 'red_flag']}
                                    existing_results[doc_id] = DocumentEvaluation(**doc_data)
                            except Exception as e:
                                logger.warning(f"⚠️  Erreur parsing ligne dans {detailed_path}: {e}")
                                continue
                logger.info(f"✓ {len(existing_results)} résultats existants chargés")
            except Exception as e:
                logger.warning(f"⚠️  Erreur lors du chargement des résultats existants: {e}")
        
        # Si pas de JSONL, essayer depuis campaign_summary.json
        if not existing_results:
            summary_path = output_path / "campaign_summary.json"
            if summary_path.exists():
                try:
                    logger.info(f"📂 Chargement des résultats existants depuis {summary_path}")
                    with open(summary_path, 'r', encoding='utf-8') as f:
                        summary_data = json.load(f)
                        for doc_data in summary_data.get('resultats_documents', []):
                            doc_id = doc_data.get('document_id')
                            if doc_id:
                                existing_results[doc_id] = DocumentEvaluation(**doc_data)
                    logger.info(f"✓ {len(existing_results)} résultats existants chargés")
                except Exception as e:
                    logger.warning(f"⚠️  Erreur lors du chargement du résumé: {e}")
        
        return existing_results
    
    def save_results(self, campagne_eval: CampagneEvaluation, append: bool = False):
        """
        Sauvegarde les résultats dans le dossier de sortie
        
        Args:
            campagne_eval: Résultats de la campagne à sauvegarder
            append: Si True, ajoute aux résultats existants (pour reprise).
                   Si False et que detailed_results.jsonl existe déjà, le recrée complètement.
        """
        if not self.output_dir:
            return
        
        output_path = Path(self.output_dir)
        output_path.mkdir(parents=True, exist_ok=True)
        
        # Sauvegarder le résumé (toujours écrasé pour avoir le résumé complet)
        # Note: output_dir pointe déjà vers results/<model>[/_dspy]/<campaign>
        summary_path = output_path / "campaign_summary.json"
        save_json(campagne_eval.dict(), summary_path)
        logger.info(f"💾 Résumé sauvegardé: {summary_path}")
        
        # Sauvegarder les résultats détaillés
        detailed_path = output_path / "detailed_results.jsonl"
        
        if append:
            # Mode append : ajouter uniquement les nouveaux résultats
            # (les anciens sont déjà dans le fichier)
            logger.info(f"💾 Ajout des résultats détaillés: {detailed_path} (mode append)")
            with open(detailed_path, 'a', encoding='utf-8') as f:
                for result in campagne_eval.resultats_documents:
                    detail = self._format_result_detail(result)
                    f.write(json.dumps(detail, ensure_ascii=False) + '\n')
        else:
            # Mode write : réécrire complètement le fichier avec tous les résultats
            logger.info(f"💾 Sauvegarde complète des résultats détaillés: {detailed_path} (mode write)")
            with open(detailed_path, 'w', encoding='utf-8') as f:
                for result in campagne_eval.resultats_documents:
                    detail = self._format_result_detail(result)
                    f.write(json.dumps(detail, ensure_ascii=False) + '\n')
        
        logger.info(f"✅ {len(campagne_eval.resultats_documents)} résultats détaillés sauvegardés")
    
    def _format_result_detail(self, result: DocumentEvaluation) -> Dict:
        """Formate un résultat document pour la sauvegarde"""
        return {
            'document_id': result.document_id,
            'participation_id': result.participation_id,
            'type_document': result.type_document,
            'exploitable': result.exploitable,
            'red_flag': result.red_flag,
            'precision_document': result.precision_document,
            'taux_completion_document': result.taux_completion_document,
            'score_qualite_document': getattr(result, 'score_qualite_document', None),
            'donnees_extraites': result.donnees_extraites.dict() if result.donnees_extraites else None,
            'donnees_verite_terrain': result.donnees_verite_terrain,
            'champs_evalues': result.champs_evalues,
            'erreurs': result.erreurs,
            'temps_traitement_ms': result.temps_traitement_ms,
            'cout_inference': result.cout_inference,
            'nombre_pages': result.nombre_pages if hasattr(result, 'nombre_pages') else None,
            'source_type': getattr(result, 'source_type', None),
            'original_filename': getattr(result, 'original_filename', None),
        }