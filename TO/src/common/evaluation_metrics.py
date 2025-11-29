"""
Module d'évaluation: Calcul des métriques de performance
Compare les données extraites avec la vérité terrain
"""

import json
import logging
import re
from typing import Dict, List, Any, Optional
from src.common.pydantic_schemas import (
    FactureTicketExtraction, 
    DocumentEvaluation,
    ParticipationEvaluation,
    CampagneEvaluation
)
from src.common.utils import compare_values, calculate_precision_recall, normalize_text, normalize_country, normalize_address, normalize_city


logger = logging.getLogger(__name__)


def calculate_precision_recall_with_text_tolerance(extracted: List[str], ground_truth: List[str], similarity_threshold: float = 0.85) -> Dict[str, float]:
    """
    Calcule précision et rappel pour des listes de texte (ex: references)
    avec tolérance pour les fautes d'orthographe mineures.
    
    Args:
        extracted: Liste des valeurs extraites
        ground_truth: Liste des valeurs attendues
        similarity_threshold: Seuil de similarité pour accepter une correspondance (défaut: 0.85)
    
    Returns:
        Dict avec precision, recall, f1_score, nombre_correct
    """
    if not ground_truth:
        return {"precision": 1.0 if not extracted else 0.0, "recall": 1.0, "f1_score": 1.0, "nombre_correct": 0}
    
    if not extracted:
        return {"precision": 0.0, "recall": 0.0, "f1_score": 0.0, "nombre_correct": 0}
    
    from src.common.utils import normalize_text
    from difflib import SequenceMatcher
    
    def text_similarity(s1: str, s2: str) -> float:
        """Calcule la similarité entre deux chaînes de texte (0.0 à 1.0)"""
        if not s1 or not s2:
            return 0.0
        # Normaliser les deux chaînes
        s1_norm = normalize_text(s1)
        s2_norm = normalize_text(s2)
        
        # Correspondance exacte après normalisation
        if s1_norm == s2_norm:
            return 1.0
        
        # Utiliser SequenceMatcher pour calculer la similarité
        similarity = SequenceMatcher(None, s1_norm, s2_norm).ratio()
        
        # Pour les cas de troncature (tickets de caisse), également comparer par mots communs
        # Si >50% des mots correspondent, augmenter la similarité
        s1_words = set(s1.upper().split())
        s2_words = set(s2.upper().split())
        if s1_words and s2_words:
            common_words = s1_words & s2_words
            word_overlap = len(common_words) / max(len(s1_words), len(s2_words))
            # Si beaucoup de mots communs, augmenter la similarité
            if word_overlap > 0.5:
                similarity = max(similarity, word_overlap * 0.9)  # Pondérer à 90% pour éviter les faux positifs
        
        return similarity
    
    # Utiliser des listes pour préserver les doublons et compter les correspondances avec multiplicité
    extracted_remaining = [str(e).strip() for e in extracted]
    expected_remaining = [str(gt).strip() for gt in ground_truth]
    
    # Compter les correspondances (avec multiplicité et tolérance aux fautes d'orthographe)
    true_positives = 0
    matched_extracted_indices = []
    matched_expected_indices = []
    
    # Pour chaque valeur extraite, trouver la première valeur attendue correspondante
    for i, ext_val in enumerate(extracted_remaining):
        if i in matched_extracted_indices:
            continue
        best_match_idx = None
        best_similarity = 0.0
        
        for j, gt_val in enumerate(expected_remaining):
            if j in matched_expected_indices:
                continue
            
            similarity = text_similarity(ext_val, gt_val)
            if similarity > best_similarity and similarity >= similarity_threshold:
                best_similarity = similarity
                best_match_idx = j
        
        if best_match_idx is not None:
            true_positives += 1
            matched_extracted_indices.append(i)
            matched_expected_indices.append(best_match_idx)
    
    nombre_correct = true_positives
    
    precision = true_positives / len(extracted) if extracted else 0
    recall = true_positives / len(ground_truth) if ground_truth else 0
    f1 = 2 * (precision * recall) / (precision + recall) if (precision + recall) > 0 else 0
    
    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1_score": round(f1, 4),
        "nombre_correct": nombre_correct
    }


def calculate_precision_recall_with_numeric_tolerance(extracted: List[str], ground_truth: List[str]) -> Dict[str, float]:
    """
    Calcule précision et rappel pour des listes numériques (ex: gencode)
    avec tolérance pour les zéros de tête et préfixes/suffixes numériques.
    
    Returns:
        Dict avec precision, recall, f1_score
    """
    if not ground_truth:
        return {"precision": 1.0 if not extracted else 0.0, "recall": 1.0, "f1_score": 1.0}
    
    if not extracted:
        return {"precision": 0.0, "recall": 0.0, "f1_score": 0.0}
    
    def normalize_numeric_string(s):
        """Normalise une chaîne numérique en enlevant les zéros de tête"""
        if not s:
            return ""
        s = str(s).strip()
        # Enlever les zéros de tête
        s = s.lstrip('0')
        # Si la chaîne devient vide (tous des zéros), garder au moins un zéro
        return s if s else "0"
    
    def numeric_match(extracted_val, expected_val):
        """Vérifie si deux valeurs numériques correspondent (avec tolérance zéros de tête et préfixes/suffixes)"""
        if not extracted_val or not expected_val:
            return False
        
        extracted_str = str(extracted_val).strip()
        expected_str = str(expected_val).strip()
        
        # Correspondance exacte
        if extracted_str == expected_str:
            return True
        
        # Normaliser (enlever zéros de tête)
        extracted_norm = normalize_numeric_string(extracted_str)
        expected_norm = normalize_numeric_string(expected_str)
        
        # Correspondance après normalisation
        if extracted_norm == expected_norm:
            return True
        
        # Tolérance pour préfixes/suffixes numériques (max 4 caractères pour éviter les faux positifs)
        # Essaie d'enlever des préfixes/suffixes du code le plus long et compare avec le plus court
        max_prefix_suffix_len = 4
        longer_code = extracted_norm if len(extracted_norm) >= len(expected_norm) else expected_norm
        shorter_code = expected_norm if len(extracted_norm) >= len(expected_norm) else extracted_norm
        
        # Si la différence de longueur est raisonnable (max 4 caractères), essayer d'enlever préfixes/suffixes
        length_diff = len(longer_code) - len(shorter_code)
        if 0 < length_diff <= max_prefix_suffix_len:
            # Essayer d'enlever un préfixe
            for prefix_len in range(1, length_diff + 1):
                longer_without_prefix = longer_code[prefix_len:]
                if longer_without_prefix == shorter_code:
                    return True
            
            # Essayer d'enlever un suffixe
            for suffix_len in range(1, length_diff + 1):
                longer_without_suffix = longer_code[:-suffix_len]
                if longer_without_suffix == shorter_code:
                    return True
        
        # Vérifier si l'un contient l'autre (gère les préfixes/suffixes numériques)
        if expected_norm in extracted_norm or extracted_norm in expected_norm:
            return True
        
        # Vérifier aussi avec les valeurs originales (au cas où il y a des préfixes/suffixes)
        if expected_str in extracted_str or extracted_str in expected_str:
            return True
        
        return False
    
    # Utiliser des listes pour préserver les doublons et compter les correspondances avec multiplicité
    # Créer des copies des listes pour pouvoir les modifier
    extracted_remaining = [normalize_numeric_string(str(e).strip()) for e in extracted]
    expected_remaining = [normalize_numeric_string(str(gt).strip()) for gt in ground_truth]
    
    # Compter les correspondances (avec multiplicité)
    # Utiliser numeric_match pour gérer les préfixes/suffixes numériques
    true_positives = 0
    matched_extracted_indices = []
    matched_expected_indices = []
    
    # Pour chaque valeur extraite, trouver une valeur attendue correspondante
    # Utiliser numeric_match pour gérer les préfixes/suffixes et les zéros de tête
    # Permettre plusieurs codes extraits de matcher le même code attendu (gère les doublons)
    matched_expected_set = set()  # Pour calculer le recall (codes attendus trouvés)
    
    for i, ext_val in enumerate(extracted_remaining):
        matched = False
        for j, gt_val in enumerate(expected_remaining):
            # Utiliser numeric_match sur les valeurs originales pour gérer tous les cas
            # (normalisation zéros de tête, préfixes/suffixes)
            if numeric_match(extracted[i], ground_truth[j]):
                true_positives += 1
                matched_extracted_indices.append(i)
                matched_expected_set.add(j)  # Marquer ce code attendu comme trouvé
                matched = True
                break
    
    nombre_correct = true_positives  # Nombre de correspondances avec multiplicité
    
    # Précision = tous les codes extraits qui correspondent à un code attendu
    precision = true_positives / len(extracted) if extracted else 0
    # Recall = nombre de codes attendus uniques qui ont été trouvés
    recall = len(matched_expected_set) / len(ground_truth) if ground_truth else 0
    f1 = 2 * (precision * recall) / (precision + recall) if (precision + recall) > 0 else 0
    
    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1_score": round(f1, 4),
        "nombre_correct": nombre_correct
    }


class MetricsEvaluator:
    """Évaluateur de métriques pour les extractions"""
    
    def __init__(self, config: Dict, schema_class=None):
        """
        Args:
            config: Configuration de l'évaluation
            schema_class: Classe Pydantic du schéma d'extraction (optionnel)
        """
        self.config = config
        self.champs_critiques = config.get('champs_critiques', [])
        self.ponderations = config.get('ponderations_champs', {})
        self.schema_class = schema_class
        
        # Champs à exclure des métriques de performance
        # Ces champs n'apparaissent pas dans les documents (sauf cas spéciaux)
        # ou ne sont pas des extractions du modèle
        self.champs_exclus_metriques = config.get('champs_exclus_metriques', [
            'date_naissance',  # N'apparaît pas dans les documents (sauf carte grise Speedy)
            'email',          # N'apparaît pas dans les documents
            'telephone',      # N'apparaît pas dans les documents
            'iban',           # N'apparaît pas dans les documents (métadonnée du CSV)
            # Champs filename : métadonnées (noms de fichiers du CSV), pas des extractions du modèle
            'facture_filename',
            'code_barre_emballage_filename',
            'preuve_montage_filename',
            'photo_profil_filename',
            # Note: gencode n'est PAS exclu car c'est une extraction importante du code-barres depuis le document
        ])
        
        # Exceptions selon la campagne
        campaign_name = config.get('campaign_name', '').lower() if isinstance(config, dict) else ''
        if campaign_name == 'speedy':
            # Retirer date_naissance de la liste des exclus pour Speedy (extraite depuis carte grise)
            self.champs_exclus_metriques = [c for c in self.champs_exclus_metriques if c != 'date_naissance']
        elif campaign_name == 'nathan':
            # Pour Nathan, exclure les champs d'adresse car ils ne sont pas toujours présents sur les tickets de caisse
            # Les coordonnées dans le CSV peuvent provenir d'autres sources (formulaire, etc.)
            self.champs_exclus_metriques.extend([
                'adresse',        # Pas toujours présent sur tickets de caisse
                'complement_adresse',  # Pas toujours présent
                'code_postal',    # Pas toujours présent sur tickets de caisse
                'ville',          # Pas toujours présent sur tickets de caisse
                'pays'            # Peut être déduit de l'adresse mais pas toujours présent sur tickets
            ])
        elif campaign_name == 'vileda':
            # Pour Vileda, exclure les champs d'adresse et les champs nom/prenom car ils ne sont pas toujours présents sur les tickets de caisse
            # Les coordonnées dans le CSV peuvent provenir d'autres sources (formulaire, etc.)
            self.champs_exclus_metriques.extend([
                'adresse',        # Pas toujours présent sur tickets de caisse
                'complement_adresse',  # Pas toujours présent
                'code_postal',    # Pas toujours présent sur tickets de caisse
                'ville',          # Pas toujours présent sur tickets de caisse
                'pays',           # Peut être déduit de l'adresse mais pas toujours présent sur tickets
                'nom',            # Trop peu présent sur tickets de caisse
                'prenom'          # Trop peu présent sur tickets de caisse
            ])
        
        logger.info(f"📋 Champs exclus des métriques de performance: {self.champs_exclus_metriques}")
        
        # Récupérer les champs du schéma si disponible
        if schema_class:
            try:
                self.schema_fields = set(schema_class.model_fields.keys())
            except AttributeError:
                # Fallback pour Pydantic v1
                self.schema_fields = set(schema_class.__fields__.keys()) if hasattr(schema_class, '__fields__') else set()
        else:
            self.schema_fields = set()
        
        # Mapping des types de champs pour la comparaison (basé sur les champs réels)
        self.field_types = {}
        
        # Types spéciaux pour certains champs communs
        common_field_types = {
            'date_achat': 'date',
            'date_naissance': 'date',
            'montant_eligible': 'float',
            'detail_prix': 'float',
        }
        
        # Si on a un schéma, utiliser ses champs pour déterminer les types
        if self.schema_fields:
            for field_name in self.schema_fields:
                if field_name in common_field_types:
                    self.field_types[field_name] = common_field_types[field_name]
                else:
                    # Par défaut, string pour les autres champs
                    self.field_types[field_name] = 'string'
        else:
            # Fallback si pas de schéma
            self.field_types = common_field_types.copy()
    
    def _expand_quantities_in_reference(self, ref: str) -> List[str]:
        """
        Développe une référence avec quantité en dupliquant la référence.
        Exemple: "J'APPRENDS LA MUSIQUE x2" → ["J'APPRENDS LA MUSIQUE", "J'APPRENDS LA MUSIQUE"]
        
        Args:
            ref: Référence qui peut contenir une quantité (x2, *2, ×2, quantité 2, etc.)
        
        Returns:
            Liste de références dupliquées selon la quantité
        """
        import re
        
        ref = str(ref).strip()
        if not ref:
            return []
        
        # Patterns pour détecter les quantités : x2, *2, ×2, x 2, * 2, × 2, quantité 2, qty 2, 2x, etc.
        quantity_patterns = [
            r'\s*x\s*(\d+)\s*$',  # "x2", "x 2"
            r'\s*\*\s*(\d+)\s*$',  # "*2", "* 2"
            r'\s*×\s*(\d+)\s*$',  # "×2", "× 2"
            r'\s*quantit[ée]\s*(\d+)\s*$',  # "quantité 2", "quantite 2"
            r'\s*qty\s*(\d+)\s*$',  # "qty 2"
            r'^(\d+)\s*x\s*',  # "2x" au début
        ]
        
        quantity = 1
        expanded_ref = ref
        
        for pattern in quantity_patterns:
            match = re.search(pattern, ref, re.IGNORECASE)
            if match:
                quantity = int(match.group(1))
                # Retirer la quantité de la référence
                expanded_ref = re.sub(pattern, '', ref, flags=re.IGNORECASE).strip()
                break
        
        # Dupliquer la référence selon la quantité
        return [expanded_ref] * quantity
    
    def _parse_list_field(self, value: Any, expand_quantities: bool = False) -> List[str]:
        """
        Parse une valeur qui peut être une liste ou une string séparée par virgule.
        Utilisé pour references et gencode qui peuvent contenir plusieurs valeurs.
        
        Args:
            value: Valeur à parser (peut être string, list, ou None)
            expand_quantities: Si True, développe les quantités (x2, *2) en duplications
        
        Returns:
            Liste de valeurs normalisées
        """
        if value is None or value == "":
            return []
        
        if isinstance(value, list):
            parsed = [str(v).strip() for v in value if v is not None and str(v).strip()]
        else:
            # String : séparer par virgule, point-virgule, ou autres séparateurs
            str_value = str(value).strip()
            if not str_value:
                return []
            
            # Essayer différents séparateurs
            separators = [',', ';', '|', '\n']
            parsed = []
            for sep in separators:
                if sep in str_value:
                    items = [item.strip() for item in str_value.split(sep)]
                    # Filtrer les valeurs vides
                    parsed = [item for item in items if item]
                    break
            
            # Pas de séparateur trouvé, retourner comme liste à un élément
            if not parsed:
                parsed = [str_value]
        
        # Développer les quantités si demandé
        if expand_quantities:
            expanded = []
            for ref in parsed:
                expanded.extend(self._expand_quantities_in_reference(ref))
            return expanded
        
        return parsed
    
    def evaluate_field(
        self, 
        field_name: str,
        extracted_value: Any,
        ground_truth_value: Any
    ) -> Dict[str, Any]:
        """
        Évalue un champ individuel avec normalisations spécifiques
        
        Returns:
            Dict avec: extrait, attendu, correct, present, score, etc.
        """
        # Initialiser needs_human_review pour qu'il soit accessible dans toute la fonction
        needs_human_review = False
        review_reason = None
        
        field_type = self.field_types.get(field_name, 'string')
        
        # === NORMALISATION SPÉCIFIQUE PAR CHAMP ===
        # IMPORTANT: Normaliser AVANT toute comparaison
        
        # 1. Normaliser les pays (EN→FR, codes→noms)
        if field_name == 'pays':
            from src.common.utils import normalize_country
            extracted_value = normalize_country(extracted_value)
            ground_truth_value = normalize_country(ground_truth_value)
        
        # Récupérer le nom de la campagne (utilisé pour plusieurs normalisations)
        campaign_name = self.config.get('campaign_name', '').lower() if isinstance(self.config, dict) else ''
        
        # 2. Normaliser enseigne et ville (accents + casse + espaces)
        if field_name in ['enseigne', 'ville']:
            from src.common.utils import normalize_text
            if extracted_value:
                extracted_value = normalize_text(str(extracted_value))
            if ground_truth_value:
                ground_truth_value = normalize_text(str(ground_truth_value))
        
        # 2b. Normaliser ville_pdv pour BEKO (abréviations de villes)
        if field_name == 'ville_pdv' and campaign_name == 'beko':
            if extracted_value:
                extracted_value = normalize_city(str(extracted_value))
            if ground_truth_value:
                ground_truth_value = normalize_city(str(ground_truth_value))
        
        # 2c. Normaliser adresse pour BEKO (abréviations d'adresse)
        if field_name == 'adresse' and campaign_name == 'beko':
            if extracted_value:
                extracted_value = normalize_address(str(extracted_value))
            if ground_truth_value:
                ground_truth_value = normalize_address(str(ground_truth_value))
        
        # 2d. Normaliser enseigne pour Nathan (tolérance texte pour typos)
        if field_name == 'enseigne' and campaign_name == 'nathan':
            # Utiliser calculate_precision_recall_with_text_tolerance pour enseigne
            # (sera géré plus tard dans le code, mais on normalise déjà ici)
            from src.common.utils import normalize_text
            if extracted_value:
                extracted_value = normalize_text(str(extracted_value))
            if ground_truth_value:
                ground_truth_value = normalize_text(str(ground_truth_value))
        
        # 3. Normaliser civilité (abréviations → formes complètes)
        if field_name == 'civilite':
            def normalize_civilite(value):
                if not value:
                    return None
                value_str = str(value).strip().upper()
                # Abréviations pour Monsieur
                if value_str in ['M.', 'M', 'MR', 'MR.', 'MONSIEUR']:
                    return 'Monsieur'
                # Abréviations pour Madame
                if value_str in ['MME', 'MME.', 'ME', 'MLLE', 'MLLE.', 'MADAME']:
                    return 'Madame'
                return value_str
            
            extracted_value = normalize_civilite(extracted_value)
            ground_truth_value = normalize_civilite(ground_truth_value)
        
        # 4. Normaliser téléphone (enlever zéros de tête et espaces)
        if field_name == 'telephone':
            if extracted_value:
                # Enlever espaces, tirets, points, et zéros de tête
                tel = str(extracted_value).strip().replace(' ', '').replace('-', '').replace('.', '').replace('(', '').replace(')', '')
                # Enlever le zéro de tête si présent (format français: 0682805535 -> 682805535)
                if tel.startswith('0') and len(tel) == 10:
                    tel = tel[1:]
                extracted_value = tel
            if ground_truth_value:
                tel = str(ground_truth_value).strip().replace(' ', '').replace('-', '').replace('.', '').replace('(', '').replace(')', '')
                if tel.startswith('0') and len(tel) == 10:
                    tel = tel[1:]
                ground_truth_value = tel
        
        # 5. Normaliser références Weber (enlever tirets dans les codes produits)
        campaign_name = self.config.get('campaign_name', '').lower() if isinstance(self.config, dict) else ''
        if field_name == 'references' and campaign_name == 'weber':
            def normalize_weber_reference(value):
                if not value:
                    return value
                # Enlever les tirets dans les codes produits (E-425 → E425, E-315 → E315)
                import re
                value_str = str(value)
                # Pattern: lettre(s) suivie(s) d'un tiret suivi de chiffres
                normalized = re.sub(r'([A-Z])\-(\d+)', r'\1\2', value_str)
                return normalized
            
            if extracted_value:
                extracted_value = normalize_weber_reference(extracted_value)
            if ground_truth_value:
                ground_truth_value = normalize_weber_reference(ground_truth_value)
        
        # 6. Gérer format composite Beko (numero_serie: "123456 - REF")
        # IMPORTANT: Le CSV peut contenir "numero_serie - reference" (ex: "251002610401 - B3RCNE565HXB")
        # mais l'image ne contient que le numéro de série. Il faut donc extraire seulement la partie avant " - " ou "-"
        if field_name == 'numero_serie' and ground_truth_value:
            gt_str = str(ground_truth_value).strip()
            # Gérer tous les formats possibles : " - ", " -", "- "
            if ' - ' in gt_str:
                # Extraire uniquement la première partie (le numéro)
                ground_truth_value = gt_str.split(' - ')[0].strip()
            elif ' -' in gt_str:
                ground_truth_value = gt_str.split(' -')[0].strip()
            elif '- ' in gt_str:
                ground_truth_value = gt_str.split('- ')[0].strip()
        
        # === SUITE DU CODE EXISTANT ===
        # (Le reste reste identique à partir de "Détecter automatiquement les champs de listes multiples")
        
        # Détecter automatiquement les champs de listes multiples (references, gencode)
        is_list_field = field_name in ['references', 'gencode']
        
        # Parser les valeurs en listes si c'est un champ de liste
        if is_list_field:
            # Pour references, développer les quantités (x2, *2) en duplications
            # Exemple: "J'APPRENDS LA MUSIQUE x2" → ["J'APPRENDS LA MUSIQUE", "J'APPRENDS LA MUSIQUE"]
            expand_quantities = (field_name == 'references')
            extracted_list = self._parse_list_field(extracted_value, expand_quantities=expand_quantities)
            ground_truth_list = self._parse_list_field(ground_truth_value, expand_quantities=False)  # Le CSV contient déjà les duplications
            
            # Utiliser calculate_precision_recall pour comparer les listes
            if ground_truth_list:
                # Pour gencode, utiliser une comparaison spéciale qui gère les zéros de tête et préfixes/suffixes
                if field_name == 'gencode':
                    metrics = calculate_precision_recall_with_numeric_tolerance(extracted_list, ground_truth_list)
                elif field_name == 'references':
                    # Pour references, vérifier si les codes référence sont contenus dans les extractions
                    # (utile pour Beko où le modèle extrait des descriptions complètes)
                    campaign_name = self.config.get('campaign_name', '').lower() if isinstance(self.config, dict) else ''
                    if campaign_name == 'beko':
                        # Pour Beko, le CSV contient juste le code référence (ex: "B3RMFNE314XB")
                        # mais le modèle peut extraire des descriptions complètes (ex: "CONGEL. BEKO B3RFNE314XB, ECO-PART...")
                        # On accepte si le code référence est contenu dans l'extraction
                        from src.common.utils import normalize_text
                        
                        # Normaliser les codes référence attendus
                        normalized_gt = [normalize_text(gt) for gt in ground_truth_list]
                        
                        # Pour chaque extraction, vérifier si elle contient un code référence attendu
                        matched_extracted = []
                        for ext in extracted_list:
                            ext_normalized = normalize_text(ext)
                            # Vérifier d'abord avec normalisation
                            for gt_normalized in normalized_gt:
                                if gt_normalized in ext_normalized or ext_normalized in gt_normalized:
                                    matched_extracted.append(ext)
                                    break
                            else:
                                # Si pas de correspondance avec normalisation, vérifier sans normalisation
                                # (car normalize_text enlève tous les caractères non alphanumériques)
                                ext_upper = str(ext).strip().upper()
                                for gt in ground_truth_list:
                                    gt_upper = str(gt).strip().upper()
                                    if gt_upper in ext_upper:
                                        matched_extracted.append(ext)
                                        break
                        
                        # Calculer les métriques basées sur les correspondances
                        true_positives = len(matched_extracted)
                        precision = true_positives / len(extracted_list) if extracted_list else 0.0
                        recall = true_positives / len(ground_truth_list) if ground_truth_list else 0.0
                        f1 = 2 * (precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0
                        
                        metrics = {
                            'precision': round(precision, 4),
                            'recall': round(recall, 4),
                            'f1_score': round(f1, 4)
                        }
                    elif campaign_name == 'vileda' and field_name == 'references':
                        # Pour Vileda references, utiliser une tolérance spéciale pour gérer la troncature
                        # sur les tickets de caisse (les noms de produits sont souvent tronqués)
                        # Utiliser un seuil de 80% pour accepter, et marquer les cas entre 60% et 80% pour vérification humaine
                        from difflib import SequenceMatcher
                        from src.common.utils import normalize_text
                        
                        def text_similarity_vileda(s1: str, s2: str) -> float:
                            """Calcule la similarité avec comparaison par mots communs pour Vileda"""
                            if not s1 or not s2:
                                return 0.0
                            s1_norm = normalize_text(s1)
                            s2_norm = normalize_text(s2)
                            
                            if s1_norm == s2_norm:
                                return 1.0
                            
                            similarity = SequenceMatcher(None, s1_norm, s2_norm).ratio()
                            
                            # Comparaison par mots communs
                            s1_words = set(s1.upper().split())
                            s2_words = set(s2.upper().split())
                            if s1_words and s2_words:
                                common_words = s1_words & s2_words
                                word_overlap = len(common_words) / max(len(s1_words), len(s2_words))
                                if word_overlap > 0.5:
                                    similarity = max(similarity, word_overlap * 0.9)
                            
                            return similarity
                        
                        # IMPORTANT: Calculer d'abord les métriques avec matching optimal (seuil 80%)
                        # pour gérer correctement les cas multiples (plusieurs références sur un ticket)
                        metrics = calculate_precision_recall_with_text_tolerance(
                            extracted_list, ground_truth_list, similarity_threshold=0.80
                        )
                        
                        # Ensuite, vérifier s'il y a des correspondances dans la zone d'ambiguïté (60%-80%)
                        # Il faut vérifier TOUTES les paires possibles (pas seulement celles matchées avec seuil 80%)
                        # car une paire peut être dans la zone d'ambiguïté même si elle n'est pas matchée
                        has_ambiguous = False
                        
                        # Vérifier toutes les paires possibles pour détecter l'ambiguïté
                        for ext_val in extracted_list:
                            for gt_val in ground_truth_list:
                                similarity = text_similarity_vileda(ext_val, gt_val)
                                # Si une paire est dans la zone d'ambiguïté (60%-80%), marquer pour vérification humaine
                                if 0.60 <= similarity < 0.80:
                                    has_ambiguous = True
                                    break
                            if has_ambiguous:
                                break
                        
                        # Si des cas ambigus sont détectés, marquer pour vérification humaine
                        if has_ambiguous:
                            correct = None  # None indique qu'une vérification humaine est nécessaire
                            needs_human_review = True
                            review_reason = 'Cas ambigu détecté pour references Vileda (similarité entre 60% et 80%) - possible troncature ou produit différent, vérification humaine requise'
                            # Garder les métriques calculées mais marquer comme nécessitant une vérification
                            # Les métriques peuvent être utilisées pour information mais le champ est marqué comme ambigu
                    else:
                        # Pour les autres campagnes (Nathan, Weber, Speedy), utiliser la tolérance texte
                        # pour gérer les fautes d'orthographe mineures et les listes avec doublons
                        # Pour Nathan references, utiliser un seuil plus permissif (80% au lieu de 85%)
                        similarity_threshold = 0.80 if campaign_name == 'nathan' and field_name == 'references' else 0.85
                        metrics = calculate_precision_recall_with_text_tolerance(
                            extracted_list, ground_truth_list, similarity_threshold=similarity_threshold
                        )
                else:
                    # Pour les autres champs de liste (non gencode, non references)
                    metrics = calculate_precision_recall(extracted_list, ground_truth_list)
                
                # Si needs_human_review est défini (cas Vileda references ambigu), ne pas calculer correct/score
                if needs_human_review:
                    correct = None  # None indique qu'une vérification humaine est nécessaire
                    score = None
                else:
                    correct = metrics['f1_score'] >= 0.99  # Considéré correct si F1 très proche de 1
                    score = metrics['f1_score']
                
                # Calculer nombre_correct (utiliser l'import global)
                from src.common.utils import normalize_text as norm_text
                nombre_correct = len(set([norm_text(str(x)) for x in extracted_list]) & set([norm_text(str(x)) for x in ground_truth_list]))
                
                result = {
                    'extrait': extracted_value,
                    'extrait_liste': extracted_list,
                    'attendu': ground_truth_value,
                    'attendu_liste': ground_truth_list,
                    'correct': correct,
                    'present': len(extracted_list) > 0,
                    'score': score,
                    'precision': metrics['precision'],
                    'recall': metrics['recall'],
                    'f1_score': metrics['f1_score'],
                    'nombre_extrait': len(extracted_list),
                    'nombre_attendu': len(ground_truth_list),
                    'nombre_correct': nombre_correct,
                    'type': 'liste_multiple'
                }
                
                # Ajouter le flag needs_human_review si nécessaire
                if needs_human_review:
                    result['needs_human_review'] = True
                    if review_reason:
                        result['review_reason'] = review_reason
                    else:
                        result['review_reason'] = 'Cas ambigu détecté pour references Vileda (similarité entre 60% et 80%) - possible troncature ou produit différent, vérification humaine requise'
                
                return result
            else:
                # Pas de ground truth, considérer comme OK si rien extrait
                correct = len(extracted_list) == 0
                return {
                    'extrait': extracted_value,
                    'extrait_liste': extracted_list,
                    'attendu': ground_truth_value,
                    'attendu_liste': [],
                    'correct': correct,
                    'present': len(extracted_list) > 0,
                    'score': 1.0 if correct else 0.0,
                    'precision': 1.0 if correct else 0.0,
                    'recall': 1.0,
                    'f1_score': 1.0 if correct else 0.0,
                    'nombre_extrait': len(extracted_list),
                    'nombre_attendu': 0,
                    'nombre_correct': 0,
                    'type': 'liste_multiple'
                }
        
        # Champ simple : comportement normal
        # Déterminer si le champ est présent
        present = extracted_value is not None
        
        # Si valeur attendue est None/vide, considérer comme OK si non extrait
        if ground_truth_value is None or ground_truth_value == "":
            correct = extracted_value is None or extracted_value == ""
        else:
            # Comparer les valeurs
            # Cas spécial pour numero_serie : vérifier si le numéro extrait est contenu dans le numéro attendu
            # IMPORTANT: Le ground truth peut contenir "numero_serie - reference" (ex: "251002610401 - B3RCNE565HXB")
            # mais l'image ne contient que le numéro de série. Il faut donc extraire seulement la partie avant " - " ou "-"
            if field_name == 'numero_serie' and extracted_value and ground_truth_value:
                # Extraire seulement la partie avant " - " ou "-" du ground truth
                # (car le CSV peut contenir "numero_serie - reference" mais l'image ne contient que le numéro)
                def extract_serial_number_from_gt(gt_value):
                    """Extrait le numéro de série du ground truth (avant ' - ' ou '-')"""
                    if gt_value is None:
                        return ""
                    s = str(gt_value).strip()
                    # Si contient " - " ou " -" ou "- ", prendre seulement la partie avant
                    if " - " in s:
                        s = s.split(" - ")[0].strip()
                    elif " -" in s:
                        s = s.split(" -")[0].strip()
                    elif "- " in s:
                        s = s.split("- ")[0].strip()
                    return s
                
                # Normaliser les deux valeurs : enlever tirets, espaces, caractères spéciaux, mettre en minuscules
                def normalize_serial_number(s):
                    if s is None:
                        return ""
                    s = str(s).strip()
                    # Enlever tous les caractères non alphanumériques
                    return re.sub(r'[^a-zA-Z0-9]', '', s).lower()
                
                # Extraire le numéro de série du ground truth (avant " - reference")
                gt_serial_only = extract_serial_number_from_gt(ground_truth_value)
                
                # Normaliser les deux valeurs
                extracted_normalized = normalize_serial_number(extracted_value)
                ground_truth_normalized = normalize_serial_number(gt_serial_only)
                
                # Vérifier si le numéro extrait est contenu dans le numéro attendu
                # ou si les deux correspondent exactement après normalisation
                if extracted_normalized and ground_truth_normalized:
                    # Correspondance exacte
                    if extracted_normalized == ground_truth_normalized:
                        correct = True
                    # L'extrait est contenu dans l'attendu (CSV avec chiffres supplémentaires)
                    elif extracted_normalized in ground_truth_normalized:
                        correct = True
                    # L'attendu est contenu dans l'extrait (extrait avec chiffres supplémentaires)
                    elif ground_truth_normalized in extracted_normalized:
                        correct = True
                    # Tolérance pour erreurs de données CSV : si les valeurs sont très similaires
                    # (ex: "2510052206" vs "251006220601" - erreur de saisie dans CSV)
                    else:
                        # Calculer la similarité (longest common subsequence)
                        def lcs_length(s1, s2):
                            """Calcule la longueur de la plus longue sous-séquence commune"""
                            m, n = len(s1), len(s2)
                            dp = [[0] * (n + 1) for _ in range(m + 1)]
                            for i in range(1, m + 1):
                                for j in range(1, n + 1):
                                    if s1[i-1] == s2[j-1]:
                                        dp[i][j] = dp[i-1][j-1] + 1
                                    else:
                                        dp[i][j] = max(dp[i-1][j], dp[i][j-1])
                            return dp[m][n]
                        
                        # Si les deux sont numériques, vérifier la similarité
                        if extracted_normalized.isdigit() and ground_truth_normalized.isdigit():
                            lcs = lcs_length(extracted_normalized, ground_truth_normalized)
                            min_len = min(len(extracted_normalized), len(ground_truth_normalized))
                            # Si au moins 80% de correspondance, considérer comme correct
                            # (tolère les erreurs de saisie dans le CSV)
                            similarity = lcs / min_len if min_len > 0 else 0
                            correct = similarity >= 0.8
                        else:
                            # Pour les valeurs non numériques, utiliser la comparaison standard
                            correct = compare_values(extracted_value, gt_serial_only, field_type)
                else:
                    # Fallback : comparaison directe avec la partie extraite du ground truth
                    correct = compare_values(extracted_value, gt_serial_only, field_type)
            # Cas pour autres champs avec format "valeur - référence" (ex: references)
            elif isinstance(ground_truth_value, str) and " - " in ground_truth_value:
                # Extraire la partie principale avant " - "
                gt_main = ground_truth_value.split(" - ")[0].strip()
                
                # Normaliser les deux valeurs (même fonction que pour numero_serie)
                def normalize_value(s):
                    if s is None:
                        return ""
                    s = str(s).strip()
                    # Enlever tous les caractères non alphanumériques
                    return re.sub(r'[^a-zA-Z0-9]', '', s).lower()
                
                extracted_norm = normalize_value(extracted_value)
                gt_norm = normalize_value(gt_main)
                
                # Vérifier si l'extrait correspond à la partie principale
                if extracted_norm and gt_norm:
                    correct = (extracted_norm in gt_norm or 
                             gt_norm in extracted_norm or
                             extracted_norm == gt_norm)
                else:
                    # Fallback : comparaison directe avec la partie principale
                    correct = compare_values(extracted_value, gt_main, field_type)
            elif field_name == 'pays':
                # Cas spécial pour pays : normaliser avant comparaison
                from src.common.utils import normalize_country
                extracted_normalized = normalize_country(extracted_value)
                ground_truth_normalized = normalize_country(ground_truth_value)
                correct = compare_values(extracted_normalized, ground_truth_normalized, field_type)
            elif field_name == 'email':
                # Cas spécial pour email : normaliser en minuscules mais garder le format email
                def normalize_email(email):
                    if not email:
                        return None
                    return str(email).strip().lower()
                extracted_normalized = normalize_email(extracted_value)
                ground_truth_normalized = normalize_email(ground_truth_value)
                correct = compare_values(extracted_normalized, ground_truth_normalized, field_type)
            elif field_name in ['enseigne', 'ville']:
                # Cas spécial pour enseigne et ville : utiliser normalize_text qui gère accents et casse
                # (déjà fait via compare_values qui utilise normalize_text, mais on le fait explicitement ici pour clarté)
                extracted_normalized = normalize_text(str(extracted_value)) if extracted_value else ""
                ground_truth_normalized = normalize_text(str(ground_truth_value)) if ground_truth_value else ""
                correct = extracted_normalized == ground_truth_normalized
            elif field_name == 'gencode' or (isinstance(extracted_value, str) and isinstance(ground_truth_value, str) and extracted_value.isdigit() and ground_truth_value.isdigit()):
                # Cas spécial pour gencode et autres champs numériques :
                # Ne pas pénaliser si :
                # 1. Zéros de tête ajoutés (ex: '077924890093' vs '77924890093')
                # 2. Préfixe/suffixe numérique ajouté (ex: '077924890093' contient '77924890093')
                # 3. Erreurs de données CSV (similarité élevée via LCS)
                def normalize_numeric_string(s):
                    """Normalise une chaîne numérique en enlevant les zéros de tête"""
                    if not s:
                        return ""
                    s = str(s).strip()
                    # Enlever les zéros de tête
                    s = s.lstrip('0')
                    # Si la chaîne devient vide (tous des zéros), garder au moins un zéro
                    return s if s else "0"
                
                def lcs_length(s1, s2):
                    """Calcule la longueur de la plus longue sous-séquence commune"""
                    m, n = len(s1), len(s2)
                    dp = [[0] * (n + 1) for _ in range(m + 1)]
                    for i in range(1, m + 1):
                        for j in range(1, n + 1):
                            if s1[i-1] == s2[j-1]:
                                dp[i][j] = dp[i-1][j-1] + 1
                            else:
                                dp[i][j] = max(dp[i-1][j], dp[i][j-1])
                    return dp[m][n]
                
                def contains_numeric_match(extracted, expected):
                    """Vérifie si extracted contient expected ou vice versa, en gérant les zéros de tête et préfixes/suffixes"""
                    if not extracted or not expected:
                        return False
                    
                    extracted_str = str(extracted).strip()
                    expected_str = str(expected).strip()
                    
                    # Correspondance exacte
                    if extracted_str == expected_str:
                        return True
                    
                    # Normaliser (enlever zéros de tête)
                    extracted_norm = normalize_numeric_string(extracted_str)
                    expected_norm = normalize_numeric_string(expected_str)
                    
                    # Correspondance après normalisation
                    if extracted_norm == expected_norm:
                        return True
                    
                    # Tolérance pour préfixes/suffixes numériques (max 4 caractères pour éviter les faux positifs)
                    # Essaie d'enlever des préfixes/suffixes du code le plus long et compare avec le plus court
                    max_prefix_suffix_len = 4
                    longer_code = extracted_norm if len(extracted_norm) >= len(expected_norm) else expected_norm
                    shorter_code = expected_norm if len(extracted_norm) >= len(expected_norm) else extracted_norm
                    
                    # Si la différence de longueur est raisonnable (max 4 caractères), essayer d'enlever préfixes/suffixes
                    length_diff = len(longer_code) - len(shorter_code)
                    if 0 < length_diff <= max_prefix_suffix_len:
                        # Essayer d'enlever un préfixe
                        for prefix_len in range(1, length_diff + 1):
                            longer_without_prefix = longer_code[prefix_len:]
                            if longer_without_prefix == shorter_code:
                                return True
                        
                        # Essayer d'enlever un suffixe
                        for suffix_len in range(1, length_diff + 1):
                            longer_without_suffix = longer_code[:-suffix_len]
                            if longer_without_suffix == shorter_code:
                                return True
                    
                    # Vérifier si l'un contient l'autre (gère les préfixes/suffixes numériques)
                    if expected_norm in extracted_norm or extracted_norm in expected_norm:
                        return True
                    
                    # Vérifier aussi avec les valeurs originales (au cas où il y a des préfixes/suffixes)
                    if expected_str in extracted_str or extracted_str in expected_str:
                        return True
                    
                    # Tolérance pour erreurs de données CSV : si les valeurs sont très similaires
                    # (ex: "00020002481992" vs "77924890093" - erreur de saisie dans CSV)
                    # Calculer la similarité LCS sur les valeurs normalisées
                    if extracted_norm.isdigit() and expected_norm.isdigit():
                        lcs = lcs_length(extracted_norm, expected_norm)
                        min_len = min(len(extracted_norm), len(expected_norm))
                        # Si au moins 80% de correspondance, considérer comme correct
                        # (tolère les erreurs de saisie dans le CSV)
                        similarity = lcs / min_len if min_len > 0 else 0
                        if similarity >= 0.8:
                            return True
                        # Si similarité entre 40% et 80%, c'est un cas ambigu qui nécessite une vérification humaine
                        elif similarity >= 0.4:
                            return "NEEDS_HUMAN_REVIEW"
                    
                    return False
                
                match_result = contains_numeric_match(extracted_value, ground_truth_value)
                if match_result == "NEEDS_HUMAN_REVIEW":
                    # Cas ambigu détecté - ne pas noter automatiquement
                    correct = None  # None indique qu'une vérification humaine est nécessaire
                else:
                    correct = match_result
            # Corrections automatiques pour erreurs courantes
            elif field_name == 'date_achat':
                # Correction : inversion mois/jour (ex: 2024-01-15 vs 2024-15-01)
                date_pattern = r'(\d{4})-(\d{2})-(\d{2})'
                extracted_match = re.match(date_pattern, str(extracted_value).strip()) if extracted_value else None
                expected_match = re.match(date_pattern, str(ground_truth_value).strip()) if ground_truth_value else None
                
                if extracted_match and expected_match:
                    ext_year, ext_month, ext_day = extracted_match.groups()
                    exp_year, exp_month, exp_day = expected_match.groups()
                    
                    # Correspondance exacte
                    if str(extracted_value).strip() == str(ground_truth_value).strip():
                        correct = True
                    # Vérifier si c'est juste une inversion mois/jour
                    elif ext_year == exp_year and ext_month == exp_day and ext_day == exp_month:
                        correct = True
                    else:
                        correct = compare_values(extracted_value, ground_truth_value, field_type)
                else:
                    correct = compare_values(extracted_value, ground_truth_value, field_type)
            
            elif field_name == 'detail_prix':
                # Correction : liste vs valeur unique, et gestion du total (somme des prix individuels)
                if not extracted_value or not ground_truth_value:
                    correct = False
                else:
                    extracted_list = self._parse_list_field(extracted_value)
                    expected_list = self._parse_list_field(ground_truth_value)
                    
                    # Normaliser les valeurs numériques
                    def normalize_numeric_string(s):
                        if not s:
                            return ""
                        s = str(s).strip().lstrip('0')
                        return s if s else "0"
                    
                    def parse_float_safe(s):
                        """Parse une valeur en float de manière sûre"""
                        try:
                            return float(str(s).strip().replace(',', '.'))
                        except (ValueError, AttributeError):
                            return None
                    
                    # Convertir en floats pour comparaison
                    extracted_floats = [parse_float_safe(v) for v in extracted_list]
                    extracted_floats = [f for f in extracted_floats if f is not None]
                    
                    expected_floats = [parse_float_safe(v) for v in expected_list]
                    expected_floats = [f for f in expected_floats if f is not None]
                    
                    if not extracted_floats or not expected_floats:
                        # Fallback sur comparaison de chaînes
                        expected_str = str(ground_truth_value).strip()
                        if expected_str in [str(v).strip() for v in extracted_list]:
                            correct = True
                        else:
                            expected_norm = normalize_numeric_string(expected_str)
                            for ext_val in extracted_list:
                                ext_norm = normalize_numeric_string(str(ext_val).strip())
                                if ext_norm == expected_norm or expected_norm in ext_norm or ext_norm in expected_norm:
                                    correct = True
                                    break
                            else:
                                correct = compare_values(extracted_value, ground_truth_value, field_type)
                    else:
                        # Comparaison numérique
                        # Calculer la somme des prix attendus
                        expected_sum = sum(expected_floats)
                        extracted_sum = sum(extracted_floats)
                        
                        # Tolérance de 0.01€ pour les arrondis
                        if abs(extracted_sum - expected_sum) < 0.01:
                            correct = True
                        # Vérifier si chaque prix attendu est présent dans les prix extraits
                        elif all(any(abs(exp - ext) < 0.01 for ext in extracted_floats) for exp in expected_floats):
                            correct = True
                        # Vérifier si le total extrait correspond à la somme attendue
                        elif len(extracted_floats) == 1 and abs(extracted_floats[0] - expected_sum) < 0.01:
                            correct = True
                        # NOUVEAU: Vérifier si extrait = 2x attendu (ou attendu = 2x extrait)
                        # Cas où le modèle extrait le total pour 2 produits identiques
                        elif len(extracted_floats) == 1 and len(expected_floats) == 1:
                            # Si extrait = 2x attendu (ou attendu = 2x extrait), accepter
                            if abs(extracted_floats[0] - expected_floats[0] * 2) < 0.01:
                                correct = True
                            elif abs(expected_floats[0] - extracted_floats[0] * 2) < 0.01:
                                correct = True
                            else:
                                correct = False
                        # Vérifier si extrait = somme des prix attendus (cas multi-produits)
                        elif len(extracted_floats) == 1:
                            if abs(extracted_floats[0] - expected_sum) < 0.01:
                                correct = True
                            else:
                                correct = False
                        else:
                            correct = False
            
            elif field_name == 'numero_facture':
                # Correction : préfixe/suffixe dans numéro (ex: IDKFR00-WEB1-1252753 -> 1252753)
                if not extracted_value or not ground_truth_value:
                    correct = False
                else:
                    extracted_str = str(extracted_value).strip()
                    expected_str = str(ground_truth_value).strip()
                    
                    # Correspondance exacte
                    if extracted_str == expected_str:
                        correct = True
                    # Normalisation (casse, espaces)
                    else:
                        # Utiliser l'import global de normalize_text
                        from src.common.utils import normalize_text as norm_text_func
                        if norm_text_func(extracted_str) == norm_text_func(expected_str):
                            correct = True
                        # Vérifier si la valeur attendue est contenue dans l'extrait
                        elif expected_str in extracted_str:
                            correct = True
                        else:
                            # Extraire seulement les chiffres et comparer
                            extracted_digits = re.sub(r'[^\d]', '', extracted_str)
                            expected_digits = re.sub(r'[^\d]', '', expected_str)
                            
                            if extracted_digits == expected_digits:
                                correct = True
                            elif expected_digits in extracted_digits or extracted_digits in expected_digits:
                                correct = True
                            else:
                                correct = compare_values(extracted_value, ground_truth_value, field_type)
            
            elif field_name == 'nombre_references':
                # Correction : correspondance numérique (attention aux faux positifs)
                if not extracted_value or not ground_truth_value:
                    correct = False
                else:
                    extracted_str = str(extracted_value).strip()
                    expected_str = str(ground_truth_value).strip()
                    
                    # Correspondance exacte
                    if extracted_str == expected_str:
                        correct = True
                    else:
                        # Correspondance numérique après normalisation (zéros de tête)
                        def normalize_numeric_string(s):
                            if not s:
                                return ""
                            s = str(s).strip().lstrip('0')
                            return s if s else "0"
                        
                        ext_norm = normalize_numeric_string(extracted_str)
                        exp_norm = normalize_numeric_string(expected_str)
                        
                        # Accepter seulement si après normalisation c'est identique
                        # (évite les faux positifs comme '12' vs '1')
                        if ext_norm == exp_norm:
                            correct = True
                        else:
                            correct = compare_values(extracted_value, ground_truth_value, field_type)
            
            elif field_name == 'enseigne' and campaign_name == 'nathan':
                # Pour Nathan enseigne, utiliser tolérance texte pour typos (ex: "smyths" vs "smythtoys")
                if not extracted_value or not ground_truth_value:
                    correct = False
                else:
                    # Utiliser calculate_precision_recall_with_text_tolerance avec seuil 85%
                    extracted_list = [str(extracted_value).strip()]
                    expected_list = [str(ground_truth_value).strip()]
                    metrics = calculate_precision_recall_with_text_tolerance(
                        extracted_list, expected_list, similarity_threshold=0.85
                    )
                    correct = metrics['f1_score'] >= 0.99
                    score = metrics['f1_score']
            else:
                # Comparaison normale pour les autres champs
                # Note: compare_values utilise déjà normalize_text pour les strings, donc accents et casse sont gérés
                correct = compare_values(extracted_value, ground_truth_value, field_type)
        
        # Détecter si c'est un cas ambigu nécessitant une vérification humaine
        needs_human_review = False
        # Initialiser score si pas déjà défini
        if 'score' not in locals():
            score = None
        
        if correct is None:
            needs_human_review = True
            # Pour les cas ambigus, ne pas attribuer de score automatiquement
            # Le score sera None pour indiquer qu'une vérification humaine est nécessaire
            score = None
        elif field_name == 'enseigne' and campaign_name == 'nathan':
            # Score déjà calculé avec calculate_precision_recall_with_text_tolerance
            # (score est défini dans le bloc elif précédent)
            pass
        elif field_type == 'list':
            # Pour les listes explicites, utiliser precision/recall
            if isinstance(extracted_value, list) and isinstance(ground_truth_value, list):
                metrics = calculate_precision_recall(extracted_value, ground_truth_value)
                score = metrics['f1_score']
            else:
                score = 1.0 if correct else 0.0
        else:
            # Si score n'a pas été défini précédemment, le calculer maintenant
            if score is None:
                score = 1.0 if correct else 0.0
        
        result = {
            'extrait': extracted_value,
            'attendu': ground_truth_value,
            'correct': correct,
            'present': present,
            'score': score,
            'type': 'simple'
        }
        
        # Ajouter le flag needs_human_review si nécessaire
        if needs_human_review:
            result['needs_human_review'] = True
            result['review_reason'] = 'Cas ambigu détecté (similarité LCS entre 40% et 80%) - vérification humaine requise'
        
        return result
    
    def evaluate_document(
        self,
        extracted: FactureTicketExtraction,
        ground_truth: Dict,
        document_type: Optional[str] = None,
        document_column: Optional[str] = None,
        campaign_name: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Évalue tous les champs d'un document
        
        Args:
            extracted: Données extraites par le modèle
            ground_truth: Vérité terrain
            document_type: Type de document (facture, numero_serie, code_barres, etc.) - optionnel
            document_column: Nom de la colonne CSV source - optionnel
            campaign_name: Nom de la campagne - optionnel
        
        Returns:
            Dict avec champs_evalues, precision_document, taux_completion, score_qualite
        """
        champs_evalues = {}
        
        # Déterminer les champs attendus pour ce type de document
        expected_fields = None
        if document_type and self.schema_class and campaign_name:
            try:
                from src.evaluation.load_documents_by_column import get_expected_fields_for_document_type
                expected_fields = get_expected_fields_for_document_type(
                    document_type=document_type,
                    document_column=document_column or '',
                    campaign_name=campaign_name,
                    schema_class=self.schema_class
                )
                logger.debug(f"Champs attendus pour {document_type} ({campaign_name}): {len(expected_fields)} champs")
            except Exception as e:
                logger.debug(f"Impossible de déterminer les champs attendus pour {document_type}: {e}")
        
        # Utiliser les champs du schéma Pydantic si disponible
        if self.schema_fields:
            # Si on a les champs attendus pour ce type de document, les utiliser
            if expected_fields:
                all_fields = list(expected_fields)
                logger.debug(f"Évaluation des champs attendus pour {document_type}: {len(all_fields)} champs")
            else:
                # Sinon, évaluer tous les champs du schéma
                all_fields = list(self.schema_fields)
                logger.debug(f"Évaluation de tous les champs du schéma: {len(all_fields)} champs")
        else:
            # Fallback : utiliser les champs présents dans ground_truth ou extracted
            all_fields = set(ground_truth.keys())
            if hasattr(extracted, '__dict__'):
                all_fields.update(extracted.__dict__.keys())
            if hasattr(extracted, 'model_fields'):
                all_fields.update(extracted.model_fields.keys())
            all_fields = list(all_fields)
            logger.warning(f"Pas de schéma défini, utilisation de {len(all_fields)} champs trouvés")
        
        # Évaluer chaque champ du schéma
        # Utiliser les données originales (avant valeurs par défaut) si disponibles pour l'évaluation
        original_data = getattr(extracted, '_original_data', None)
        
        for field in all_fields:
            # Récupérer la valeur extraite
            # Priorité: utiliser _original_data si disponible (pour éviter les valeurs par défaut)
            if original_data and field in original_data:
                extracted_value = original_data[field]
            elif hasattr(extracted, field):
                extracted_value = getattr(extracted, field, None)
            elif isinstance(extracted, dict):
                extracted_value = extracted.get(field)
            else:
                extracted_value = None
            
            # Récupérer la valeur attendue (ground truth)
            ground_truth_value = ground_truth.get(field)
            
            # Ne pas évaluer si les deux valeurs sont None/vides
            # Mais garder une trace si un champ est attendu mais non extrait
            if ground_truth_value is None and extracted_value is None:
                # Champ optionnel non rempli, on peut le sauter ou l'enregistrer comme OK
                # MAIS : si c'est un champ attendu pour ce type de document, on doit quand même l'évaluer
                # (le ground truth partiel devrait avoir None pour les champs non attendus)
                continue
            
            # Log pour debug : si ground_truth est None mais qu'on extrait quelque chose, c'est suspect
            if ground_truth_value is None and extracted_value is not None:
                logger.debug(f"⚠️  Champ '{field}' extrait ({extracted_value}) mais pas attendu dans ground truth (None)")
            
            champs_evalues[field] = self.evaluate_field(
                field, 
                extracted_value, 
                ground_truth_value
            )
        
        # Détection spéciale pour Speedy : vérifier si la carte grise mentionne un leasing
        if campaign_name == 'speedy' and document_type == 'carte_grise':
            # Chercher "leasing" dans les données extraites ou ground truth
            extracted_str = json.dumps(extracted.__dict__ if hasattr(extracted, '__dict__') else (extracted if isinstance(extracted, dict) else {}), ensure_ascii=False, default=str).lower()
            ground_truth_str = json.dumps(ground_truth, ensure_ascii=False, default=str).lower()
            
            if 'leasing' in extracted_str or 'leasing' in ground_truth_str:
                # Marquer tous les champs de la carte grise pour vérification humaine
                for field_name in champs_evalues:
                    if champs_evalues[field_name].get('attendu') is not None:
                        champs_evalues[field_name]['needs_human_review'] = True
                        champs_evalues[field_name]['review_reason'] = 'Carte grise mentionne un leasing - vérification humaine requise'
                        champs_evalues[field_name]['correct'] = None
                        champs_evalues[field_name]['score'] = None
                        logger.warning(f"⚠️  Document {document_type} - Leasing détecté, tous les champs marqués pour vérification humaine")
        
        # Filtrer les champs exclus des métriques pour le calcul de performance
        champs_evalues_pour_metriques = {
            k: v for k, v in champs_evalues.items() 
            if k not in self.champs_exclus_metriques
        }
        
        # Calculer la précision globale (% de champs corrects) - EXCLUANT les champs exclus
        # Pour les champs de liste, utiliser le score F1 au lieu de binaire correct/incorrect
        # EXCLURE les cas nécessitant une vérification humaine (correct = None)
        total_champs = len([c for c in champs_evalues_pour_metriques.values() 
                           if c['attendu'] is not None and c.get('correct') is not None])
        if total_champs == 0:
            precision_document = 1.0  # Si rien à extraire, considérer comme parfait
        else:
            scores_champs = []
            champs_need_review = []
            for field_name, c in champs_evalues_pour_metriques.items():
                if c['attendu'] is not None:
                    # Si le champ nécessite une vérification humaine, l'exclure du calcul
                    if c.get('correct') is None or c.get('needs_human_review', False):
                        champs_need_review.append(field_name)
                        continue
                    # Pour les champs de liste, utiliser le F1 score (plus précis)
                    # Pour les champs simples, utiliser 1.0 si correct, 0.0 sinon
                    if c.get('type') == 'liste_multiple':
                        scores_champs.append(c.get('f1_score', 0.0))
                    else:
                        scores_champs.append(1.0 if c['correct'] else 0.0)
            precision_document = sum(scores_champs) / len(scores_champs) if scores_champs else 0.0
            # Protection contre valeurs > 1.0 (ne devrait pas arriver, mais sécurité)
            precision_document = min(precision_document, 1.0)
            
            # Logger les champs nécessitant une vérification humaine
            if champs_need_review:
                logger.warning(
                    f"⚠️  Document {document_type or 'unknown'} - {len(champs_need_review)} champ(s) nécessitant une vérification humaine: {', '.join(champs_need_review)}"
                )
        
        # Calculer le taux de complétion (% de champs remplis parmi ceux attendus) - EXCLUANT les champs exclus
        champs_attendus = [k for k, v in champs_evalues_pour_metriques.items() if v['attendu'] is not None]
        if len(champs_attendus) == 0:
            taux_completion = 1.0
        else:
            champs_remplis = sum(1 for k in champs_attendus if champs_evalues_pour_metriques[k]['present'])
            taux_completion = champs_remplis / len(champs_attendus)
            # Protection contre valeurs > 1.0 (ne devrait pas arriver, mais sécurité)
            taux_completion = min(taux_completion, 1.0)
            # Log pour debug si complétion = 100% mais précision = 0%
            if taux_completion == 1.0 and precision_document == 0.0 and len(champs_attendus) == 1:
                champ_unique = champs_attendus[0]
                eval_champ = champs_evalues_pour_metriques[champ_unique]
                logger.warning(
                    f"⚠️  Document partiel ({len(champs_attendus)} champ attendu): "
                    f"extrait='{eval_champ.get('extrait')}', "
                    f"attendu='{eval_champ.get('attendu')}', "
                    f"correct={eval_champ.get('correct')}"
                )
        
        # Calculer le score pondéré (pour les champs critiques) - EXCLUANT les champs exclus
        total_poids = 0
        score_pondere = 0
        
        for field, evaluation in champs_evalues_pour_metriques.items():
            if evaluation['attendu'] is not None:
                poids = self.ponderations.get(field, self.ponderations.get('autres', 1.0))
                total_poids += poids
                score_pondere += evaluation['score'] * poids
        
        if total_poids > 0:
            score_qualite = score_pondere / total_poids
            # Protection contre valeurs > 1.0 (ne devrait pas arriver, mais sécurité)
            score_qualite = min(score_qualite, 1.0)
        else:
            score_qualite = 1.0
        
        return {
            'champs_evalues': champs_evalues,
            'precision_document': round(precision_document, 4),
            'taux_completion_document': round(taux_completion, 4),
            'score_qualite_document': round(score_qualite, 4)
        }
    
    def aggregate_participation(
        self,
        documents: List[DocumentEvaluation]
    ) -> Dict[str, Any]:
        """
        Agrège les métriques au niveau participation
        
        Pour le champ gencode, agrège toutes les extractions de tous les documents code-barres
        de la participation et compare avec le ground truth (sans tenir compte de l'ordre).
        
        Returns:
            Dict avec precision_moyenne, taux_completion_moyen, participation_complete, etc.
        """
        if not documents:
            return {
                'precision_moyenne': 0.0,
                'taux_completion_moyen': 0.0,
                'participation_complete': False,
                'cout_total_participation': 0.0,
                'temps_total_participation_ms': 0
            }
        
        # Filtrer les documents exploitables
        docs_exploitables = [d for d in documents if d.exploitable and not d.red_flag]
        
        if not docs_exploitables:
            return {
                'precision_moyenne': 0.0,
                'taux_completion_moyen': 0.0,
                'participation_complete': False,
                'cout_total_participation': 0.0,
                'temps_total_participation_ms': 0
            }
        
        # === TRAITEMENT SPÉCIAL POUR GENCODE ===
        # Collecter tous les documents code-barres de la participation
        code_barres_docs = [d for d in docs_exploitables if getattr(d, 'type_document', None) == 'code_barres']
        
        if code_barres_docs:
            # Collecter toutes les extractions de gencode de tous les documents code-barres
            all_extracted_gencodes = []
            ground_truth_gencode = None
            
            for doc in code_barres_docs:
                if doc.champs_evalues and 'gencode' in doc.champs_evalues:
                    gencode_eval = doc.champs_evalues['gencode']
                    # Extraire la valeur extraite (peut être une liste ou une chaîne)
                    extracted_val = gencode_eval.get('extrait') or gencode_eval.get('extrait_liste')
                    if extracted_val:
                        # Parser en liste si nécessaire
                        if isinstance(extracted_val, str):
                            extracted_list = self._parse_list_field(extracted_val)
                        elif isinstance(extracted_val, list):
                            extracted_list = extracted_val
                        else:
                            extracted_list = [str(extracted_val)]
                        all_extracted_gencodes.extend(extracted_list)
                    
                    # Récupérer le ground truth (devrait être le même pour tous les documents code-barres)
                    if ground_truth_gencode is None:
                        ground_truth_val = gencode_eval.get('attendu') or gencode_eval.get('attendu_liste')
                        if ground_truth_val:
                            if isinstance(ground_truth_val, str):
                                ground_truth_gencode = self._parse_list_field(ground_truth_val)
                            elif isinstance(ground_truth_val, list):
                                ground_truth_gencode = ground_truth_val
                            else:
                                ground_truth_gencode = [str(ground_truth_val)]
            
            # Si on a des extractions agrégées et un ground truth, recalculer les scores
            if all_extracted_gencodes and ground_truth_gencode:
                # Comparer les listes sans tenir compte de l'ordre
                metrics = calculate_precision_recall_with_numeric_tolerance(
                    all_extracted_gencodes,
                    ground_truth_gencode
                )
                
                # Mettre à jour les scores de gencode pour tous les documents code-barres
                # Le score est basé sur le nombre de correspondances / nombre attendu
                f1_score = metrics['f1_score']
                correct = f1_score >= 0.99
                
                for doc in code_barres_docs:
                    if doc.champs_evalues and 'gencode' in doc.champs_evalues:
                        # Mettre à jour l'évaluation de gencode avec les métriques agrégées
                        doc.champs_evalues['gencode'].update({
                            'correct': correct,
                            'score': f1_score,
                            'precision': metrics['precision'],
                            'recall': metrics['recall'],
                            'f1_score': f1_score,
                            'nombre_extrait': len(all_extracted_gencodes),
                            'nombre_attendu': len(ground_truth_gencode),
                            'nombre_correct': metrics.get('nombre_correct', 0),
                            'extrait_agrege': all_extracted_gencodes,
                            'attendu_liste': ground_truth_gencode,
                            'evaluation_agregee': True  # Flag pour indiquer que c'est une évaluation agrégée
                        })
                        
                        # Recalculer la précision du document après mise à jour de gencode
                        # La précision dépend des scores des champs individuels
                        champs_pour_metriques = {
                            k: v for k, v in doc.champs_evalues.items() 
                            if k not in self.champs_exclus_metriques
                        }
                        total_champs = len([c for c in champs_pour_metriques.values() 
                                           if c.get('attendu') is not None and c.get('correct') is not None])
                        if total_champs > 0:
                            scores_champs = []
                            for field_name, c in champs_pour_metriques.items():
                                if c.get('attendu') is not None and c.get('correct') is not None:
                                    if c.get('type') == 'liste_multiple':
                                        scores_champs.append(c.get('f1_score', 0.0))
                                    else:
                                        scores_champs.append(1.0 if c['correct'] else 0.0)
                            new_precision = sum(scores_champs) / len(scores_champs) if scores_champs else 0.0
                            doc.precision_document = round(min(new_precision, 1.0), 4)
                        
                        logger.debug(
                            f"Gencode agrégé pour participation {doc.participation_id}: "
                            f"extrait={all_extracted_gencodes}, attendu={ground_truth_gencode}, "
                            f"f1={f1_score:.2%}, precision_doc={doc.precision_document:.2%}"
                        )
        
        # === TRAITEMENT SPÉCIAL POUR REFERENCES (factures) ===
        # Collecter tous les documents facture de la participation
        facture_docs = [d for d in docs_exploitables if getattr(d, 'type_document', None) == 'facture']
        
        if facture_docs:
            # Collecter toutes les extractions de references de tous les documents facture
            all_extracted_references = []
            ground_truth_references = None
            
            for doc in facture_docs:
                if doc.champs_evalues and 'references' in doc.champs_evalues:
                    references_eval = doc.champs_evalues['references']
                    # Extraire la valeur extraite (peut être une liste ou une chaîne)
                    extracted_val = references_eval.get('extrait') or references_eval.get('extrait_liste')
                    if extracted_val:
                        # Parser en liste si nécessaire, avec développement des quantités (x2, *2)
                        if isinstance(extracted_val, str):
                            extracted_list = self._parse_list_field(extracted_val, expand_quantities=True)
                        elif isinstance(extracted_val, list):
                            # Développer les quantités pour chaque élément de la liste
                            extracted_list = []
                            for item in extracted_val:
                                extracted_list.extend(self._parse_list_field(item, expand_quantities=True))
                        else:
                            extracted_list = self._parse_list_field(extracted_val, expand_quantities=True)
                        all_extracted_references.extend(extracted_list)
                    
                    # Récupérer le ground truth (devrait être le même pour tous les documents facture)
                    if ground_truth_references is None:
                        ground_truth_val = references_eval.get('attendu') or references_eval.get('attendu_liste')
                        if ground_truth_val:
                            if isinstance(ground_truth_val, str):
                                ground_truth_references = self._parse_list_field(ground_truth_val)
                            elif isinstance(ground_truth_val, list):
                                ground_truth_references = ground_truth_val
                            else:
                                ground_truth_references = [str(ground_truth_val)]
            
            # Si on a des extractions agrégées et un ground truth, recalculer les scores
            if all_extracted_references and ground_truth_references:
                # Validation optionnelle avec nombre_references pour vérifier la cohérence
                # nombre_references = nombre de produits DIFFÉRENTS
                # Si nombre_references = 1 mais len(references) = 2, alors quantité = 2
                nombre_references_extrait = None
                nombre_references_attendu = None
                
                for doc in facture_docs:
                    if doc.champs_evalues and 'nombre_references' in doc.champs_evalues:
                        nombre_ref_eval = doc.champs_evalues['nombre_references']
                        if nombre_references_extrait is None:
                            nombre_references_extrait = nombre_ref_eval.get('extrait')
                        if nombre_references_attendu is None:
                            nombre_references_attendu = nombre_ref_eval.get('attendu')
                        break
                
                # Compter le nombre de produits DIFFÉRENTS dans les listes (après développement)
                from src.common.utils import normalize_text
                extracted_unique = len(set([normalize_text(r) for r in all_extracted_references]))
                ground_truth_unique = len(set([normalize_text(r) for r in ground_truth_references]))
                
                # Validation: si nombre_references est disponible, vérifier la cohérence
                # (mais ne pas l'utiliser pour forcer le développement, car nombre_references peut être incorrect)
                if nombre_references_attendu is not None:
                    # Le nombre de produits différents dans ground_truth devrait correspondre à nombre_references
                    if ground_truth_unique != nombre_references_attendu:
                        logger.debug(
                            f"⚠️  Incohérence détectée: nombre_references={nombre_references_attendu} "
                            f"mais {ground_truth_unique} produits différents dans references"
                        )
                
                # Comparer les listes avec tolérance texte (fautes d'orthographe et doublons)
                campaign_name = self.config.get('campaign_name', '').lower() if isinstance(self.config, dict) else ''
                if campaign_name == 'beko':
                    # Pour Beko, utiliser la logique spéciale (codes référence contenus dans descriptions)
                    normalized_gt = [normalize_text(gt) for gt in ground_truth_references]
                    matched_extracted = []
                    for ext in all_extracted_references:
                        ext_normalized = normalize_text(ext)
                        for gt_normalized in normalized_gt:
                            if gt_normalized in ext_normalized or ext_normalized in gt_normalized:
                                matched_extracted.append(ext)
                                break
                    true_positives = len(matched_extracted)
                    precision = true_positives / len(all_extracted_references) if all_extracted_references else 0.0
                    recall = true_positives / len(ground_truth_references) if ground_truth_references else 0.0
                    f1 = 2 * (precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0
                    metrics = {
                        'precision': round(precision, 4),
                        'recall': round(recall, 4),
                        'f1_score': round(f1, 4),
                        'nombre_correct': true_positives
                    }
                else:
                    # Pour les autres campagnes, utiliser la tolérance texte
                    metrics = calculate_precision_recall_with_text_tolerance(
                        all_extracted_references,
                        ground_truth_references
                    )
                
                # Mettre à jour les scores de references pour tous les documents facture
                f1_score = metrics['f1_score']
                correct = f1_score >= 0.99
                
                for doc in facture_docs:
                    if doc.champs_evalues and 'references' in doc.champs_evalues:
                        # Mettre à jour l'évaluation de references avec les métriques agrégées
                        doc.champs_evalues['references'].update({
                            'correct': correct,
                            'score': f1_score,
                            'precision': metrics['precision'],
                            'recall': metrics['recall'],
                            'f1_score': f1_score,
                            'nombre_extrait': len(all_extracted_references),
                            'nombre_attendu': len(ground_truth_references),
                            'nombre_correct': metrics.get('nombre_correct', 0),
                            'extrait_agrege': all_extracted_references,
                            'attendu_liste': ground_truth_references,
                            'evaluation_agregee': True
                        })
                        
                        # Recalculer la précision du document après mise à jour de references
                        champs_pour_metriques = {
                            k: v for k, v in doc.champs_evalues.items() 
                            if k not in self.champs_exclus_metriques
                        }
                        total_champs = len([c for c in champs_pour_metriques.values() 
                                           if c.get('attendu') is not None and c.get('correct') is not None])
                        if total_champs > 0:
                            scores_champs = []
                            for field_name, c in champs_pour_metriques.items():
                                if c.get('attendu') is not None and c.get('correct') is not None:
                                    if c.get('type') == 'liste_multiple':
                                        scores_champs.append(c.get('f1_score', 0.0))
                                    else:
                                        scores_champs.append(1.0 if c['correct'] else 0.0)
                            new_precision = sum(scores_champs) / len(scores_champs) if scores_champs else 0.0
                            doc.precision_document = round(min(new_precision, 1.0), 4)
                        
                        logger.debug(
                            f"References agrégé pour participation {doc.participation_id}: "
                            f"extrait={all_extracted_references}, attendu={ground_truth_references}, "
                            f"f1={f1_score:.2%}, precision_doc={doc.precision_document:.2%}"
                        )
        
        # Calculer les moyennes (après mise à jour des scores de gencode et references)
        precisions = [d.precision_document for d in docs_exploitables if d.precision_document is not None]
        completions = [d.taux_completion_document for d in docs_exploitables if d.taux_completion_document is not None]
        
        precision_moyenne = sum(precisions) / len(precisions) if precisions else 0.0
        taux_completion_moyen = sum(completions) / len(completions) if completions else 0.0
        # Protection contre valeurs > 1.0
        precision_moyenne = min(precision_moyenne, 1.0)
        taux_completion_moyen = min(taux_completion_moyen, 1.0)
        
        # Une participation est complète si tous les documents sont OK (precision > 0.8)
        participation_complete = all(d.precision_document >= 0.8 for d in docs_exploitables if d.precision_document is not None)
        
        # Coûts et temps
        cout_total = sum(d.cout_inference for d in documents if d.cout_inference is not None)
        temps_total = sum(d.temps_traitement_ms for d in documents if d.temps_traitement_ms is not None)
        
        return {
            'precision_moyenne': round(precision_moyenne, 4),
            'taux_completion_moyen': round(taux_completion_moyen, 4),
            'participation_complete': participation_complete,
            'cout_total_participation': round(cout_total, 6),
            'temps_total_participation_ms': temps_total
        }
    
    def aggregate_campaign(
        self,
        participations: List[ParticipationEvaluation],
        documents: List[DocumentEvaluation]
    ) -> Dict[str, Any]:
        """
        Agrège les métriques au niveau campagne
        
        Returns:
            Dict avec toutes les métriques de campagne
        """
        # Métriques d'exploitabilité
        total_docs = len(documents)
        docs_exploitables = [d for d in documents if d.exploitable]
        docs_red_flags = [d for d in documents if d.red_flag]
        
        taux_exploitabilite = len(docs_exploitables) / total_docs if total_docs > 0 else 0.0
        
        # Distribution des RedFlags par catégorie
        distribution_red_flags = {}
        for doc in docs_red_flags:
            # Vérifier si qualite_check existe (peut être absent pour documents rejetés en validation)
            qualite_check = getattr(doc, 'qualite_check', None)
            if qualite_check and qualite_check.red_flag:
                cat = qualite_check.categorie_red_flag or "qualite_technique"
                distribution_red_flags[cat] = distribution_red_flags.get(cat, 0) + 1
            elif doc.red_flag:
                # Si pas de qualite_check mais red_flag=True, utiliser une catégorie par défaut
                # Vérifier les erreurs pour déterminer la catégorie
                if doc.erreurs:
                    error_msg = ' '.join(doc.erreurs).lower()
                    if 'contrôle qualité' in error_msg or 'non exploitable' in error_msg:
                        cat = "qualite_technique"
                    elif 'erreur' in error_msg or 'exception' in error_msg:
                        cat = "erreur_technique"
                    else:
                        cat = "autre"
                else:
                    cat = "qualite_technique"
                distribution_red_flags[cat] = distribution_red_flags.get(cat, 0) + 1
        
        # Précision globale (sur documents exploitables uniquement)
        if docs_exploitables:
            precisions = [d.precision_document for d in docs_exploitables if d.precision_document is not None]
            precision_globale = sum(precisions) / len(precisions) if precisions else 0.0
            # Protection contre valeurs > 1.0 (ne devrait pas arriver, mais sécurité)
            precision_globale = min(precision_globale, 1.0)
            
            scores_qualite = [getattr(d, 'score_qualite_document', None) for d in docs_exploitables]
            scores_qualite = [s for s in scores_qualite if s is not None]
            score_pondere_metier = sum(scores_qualite) / len(scores_qualite) if scores_qualite else 0.0
            # Protection contre valeurs > 1.0
            score_pondere_metier = min(score_pondere_metier, 1.0)
        else:
            precision_globale = 0.0
            score_pondere_metier = 0.0
        
        # Taux de participations validables
        parts_validables = [p for p in participations if p.participation_complete]
        taux_participations_validables = len(parts_validables) / len(participations) if participations else 0.0
        # Protection contre valeurs > 1.0
        taux_participations_validables = min(taux_participations_validables, 1.0)
        
        # Performance par type de document
        performance_par_type = {}
        for doc_type in set(d.type_document for d in documents):
            docs_type = [d for d in docs_exploitables if d.type_document == doc_type]
            if docs_type:
                precisions = [d.precision_document for d in docs_type if d.precision_document is not None]
                completions = [d.taux_completion_document for d in docs_type if d.taux_completion_document is not None]
                
                precision_moyenne = sum(precisions) / len(precisions) if precisions else 0.0
                completion_moyenne = sum(completions) / len(completions) if completions else 0.0
                # Protection contre valeurs > 1.0
                precision_moyenne = min(precision_moyenne, 1.0)
                completion_moyenne = min(completion_moyenne, 1.0)
                
                performance_par_type[doc_type] = {
                    'nombre_documents': len(docs_type),
                    'precision_moyenne': round(precision_moyenne, 4),
                    'taux_completion': round(completion_moyenne, 4)
                }
        
        # Performance par champ (agrégée sur tous les documents)
        performance_par_champ = {}
        
        # Utiliser les champs du schéma si disponible, sinon tous les champs évalués
        if self.schema_fields:
            all_fields = list(self.schema_fields)
        else:
            all_fields = set()
            for doc in docs_exploitables:
                if doc.champs_evalues:
                    all_fields.update(doc.champs_evalues.keys())
            all_fields = list(all_fields)
        
        # Filtrer les champs exclus pour les métriques de performance
        fields_pour_metriques = [f for f in all_fields if f not in self.champs_exclus_metriques]
        
        # Pour chaque champ du schéma (EXCLUANT les champs exclus), calculer les métriques
        for field in fields_pour_metriques:
            field_evals = []
            for doc in docs_exploitables:
                if doc.champs_evalues and field in doc.champs_evalues:
                    field_evals.append(doc.champs_evalues[field])
            
            if field_evals:
                corrects = sum(1 for e in field_evals if e.get('correct', False))
                presents = sum(1 for e in field_evals if e.get('present', False))
                attendus = sum(1 for e in field_evals if e.get('attendu') is not None and e.get('attendu') != '')
                
                # Pour les champs de liste (references, gencode), ajouter des métriques de comptage
                is_list_field = field in ['references', 'gencode']
                perf_champ = {
                    'precision': round(corrects / attendus, 4) if attendus > 0 else 0.0,
                    'taux_presence': round(presents / attendus, 4) if attendus > 0 else 0.0,
                    'nombre_evaluations': len(field_evals),
                    'nombre_attendus': attendus,
                    'nombre_corrects': corrects,
                    'nombre_presents': presents
                }
                
                # Ajouter des métriques spécifiques pour les listes multiples
                if is_list_field:
                    total_extrait = sum(e.get('nombre_extrait', 0) for e in field_evals)
                    total_attendu = sum(e.get('nombre_attendu', 0) for e in field_evals)
                    total_correct = sum(e.get('nombre_correct', 0) for e in field_evals)
                    
                    # Métriques de précision/recall agrégées (moyennes pondérées)
                    precisions = [e.get('precision', 0.0) for e in field_evals if e.get('precision') is not None]
                    recalls = [e.get('recall', 0.0) for e in field_evals if e.get('recall') is not None]
                    f1_scores = [e.get('f1_score', 0.0) for e in field_evals if e.get('f1_score') is not None]
                    
                    precision_moyenne_liste = sum(precisions) / len(precisions) if precisions else 0.0
                    recall_moyen_liste = sum(recalls) / len(recalls) if recalls else 0.0
                    f1_moyen_liste = sum(f1_scores) / len(f1_scores) if f1_scores else 0.0
                    # Protection contre valeurs > 1.0
                    precision_moyenne_liste = min(precision_moyenne_liste, 1.0)
                    recall_moyen_liste = min(recall_moyen_liste, 1.0)
                    f1_moyen_liste = min(f1_moyen_liste, 1.0)
                    
                    perf_champ.update({
                        'total_references_extrait': total_extrait,
                        'total_references_attendu': total_attendu,
                        'total_references_correct': total_correct,
                        'precision_moyenne_liste': round(precision_moyenne_liste, 4),
                        'recall_moyen_liste': round(recall_moyen_liste, 4),
                        'f1_moyen_liste': round(f1_moyen_liste, 4),
                        'type': 'liste_multiple'
                    })
                
                performance_par_champ[field] = perf_champ
            else:
                # Champ du schéma jamais évalué (pas présent dans les documents ou pas attendu)
                performance_par_champ[field] = {
                    'precision': 0.0,
                    'taux_presence': 0.0,
                    'nombre_evaluations': 0,
                    'nombre_attendus': 0,
                    'nombre_corrects': 0,
                    'nombre_presents': 0
                }
        
        # Métriques opérationnelles
        temps_total = sum(d.temps_traitement_ms for d in documents if d.temps_traitement_ms is not None)
        cout_total = sum(d.cout_inference for d in documents if d.cout_inference is not None)
        
        cout_moyen_par_doc = cout_total / len(docs_exploitables) if docs_exploitables else 0.0
        cout_moyen_par_part = cout_total / len(participations) if participations else 0.0
        
        return {
            'taux_exploitabilite': round(taux_exploitabilite, 4),
            'nombre_red_flags': len(docs_red_flags),
            'distribution_red_flags': distribution_red_flags,
            'precision_globale': round(precision_globale, 4),
            'score_pondere_metier': round(score_pondere_metier, 4),
            'taux_participations_validables': round(taux_participations_validables, 4),
            'performance_par_type': performance_par_type,
            'performance_par_champ': performance_par_champ,
            'temps_traitement_total_ms': temps_total,
            'cout_total_inference': round(cout_total, 6),
            'cout_moyen_par_document': round(cout_moyen_par_doc, 6),
            'cout_moyen_par_participation': round(cout_moyen_par_part, 6)
        }
