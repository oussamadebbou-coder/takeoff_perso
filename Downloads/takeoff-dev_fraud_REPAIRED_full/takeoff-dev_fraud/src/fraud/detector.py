from typing import List, Dict, Any, Optional, Tuple
from datetime import datetime

from src.common.pydantic_schemas import DocumentEvaluation
from src.common.utils import load_yaml_config

from .schemas import FraudDetectionResult, FraudFeatures
from .features import build_fraud_features_for_document


class FraudDetector:
    """
    Détecteur de fraude = SCORING PUR.
    - ne fait AUCUN appel API
    - ne fait AUCUN await
    - lit juste external_signals + extracted_fields + YAML
    """

    def __init__(
        self,
        seuil_review: float = 0.5,
        seuil_rejet: float = 0.8,
        config: Optional[Dict[str, Any]] = None,
        config_path: Optional[str] = None,
    ) -> None:
        if config is None and config_path is not None:
            try:
                config = load_yaml_config(config_path)
            except Exception:
                config = None

        self.config = config or self._default_config()

        # seuils de décision (ancienne logique)
        thresholds = self.config.get("thresholds", {})
        self.seuil_review = float(thresholds.get("review", seuil_review))
        self.seuil_rejet = float(thresholds.get("reject", seuil_rejet))

        # risk levels (low/medium/high)
        self.risk_thresholds = self.config.get("risk_thresholds", {"low": 0.0, "medium": 0.30, "high": 0.60})

    def evaluate_document(
        self,
        doc_eval: DocumentEvaluation,
        warnings: Optional[List[str]] = None,
        external_signals: Optional[Dict[str, Any]] = None,
    ) -> FraudDetectionResult:
        warnings = warnings or []
        external_signals = external_signals or {}

        features = build_fraud_features_for_document(doc_eval, warnings=warnings)

        extracted_fields: Dict[str, Any] = {}
        if getattr(doc_eval, "donnees_extraites", None) is not None:
            try:
                extracted_fields = doc_eval.donnees_extraites.dict()
            except Exception:
                extracted_fields = getattr(doc_eval.donnees_extraites, "_original_data", {}) or {}

        campagne_id = getattr(doc_eval, "campagne_id", None)

        score, raisons = self._compute_score(
            features,
            extracted_fields=extracted_fields,
            external_signals=external_signals,
            campagne_id=campagne_id,
        )

        niveau_risque = self._risk_level(score)
        decision = self._decision(score)

        return FraudDetectionResult(
            document_id=doc_eval.document_id,
            participation_id=doc_eval.participation_id,
            type_document=doc_eval.type_document,
            fraude_score=score,
            niveau_risque=niveau_risque,
            decision_recommandee=decision,
            raisons=raisons,
            features=features,
            external_signals=external_signals,
        )

    def _compute_score(
        self,
        f: FraudFeatures,
        extracted_fields: Optional[Dict[str, Any]] = None,
        external_signals: Optional[Dict[str, Any]] = None,
        campagne_id: Optional[str] = None,
    ) -> Tuple[float, List[str]]:
        external_signals = external_signals or {}
        extracted_fields = extracted_fields or {}

        cfg_w = self.config.get("weights", {}) or {}
        cfg_crit = [x for x in (self.config.get("critical_fields", []) or []) if x]
        cfg_enseigne_kw = self.config.get("enseigne_suspicious_keywords", []) or []
        cfg_ref_kw = self.config.get("references_suspicious_keywords", []) or []
        cfg_date = self.config.get("date_rules") or self.config.get("date_range", {}) or {}
        cfg_campaigns = self.config.get("campaigns", {}) or {}
        cfg_enseigne_allowed = self.config.get("enseigne_allowed_map", {}) or {}
        cfg_enseigne_profiles = self.config.get("enseigne_profiles", {}) or {}

        score = float(cfg_w.get("base", 0.10))
        raisons: List[str] = [f"Score de base {score:.2f}"]

        # 1) signaux pipeline
        if getattr(f, "has_red_flag", False):
            incr = float(cfg_w.get("red_flag", 0.50))
            score += incr
            if getattr(f, "red_flag_value", None):
                raisons.append(f"Red flag: {f.red_flag_value} (+{incr:.2f})")
            else:
                raisons.append(f"Red flag détecté (+{incr:.2f})")

        if not getattr(f, "exploitable", True):
            incr = float(cfg_w.get("non_exploitable", 0.20))
            score += incr
            raisons.append(f"Document non exploitable (+{incr:.2f})")

        if getattr(f, "score_qualite_document", None) is not None and f.score_qualite_document < 0.5:
            incr = float(cfg_w.get("low_quality", 0.20))
            score += incr
            raisons.append(f"Qualité faible ({f.score_qualite_document:.2f}) (+{incr:.2f})")

        if getattr(f, "nb_erreurs", 0) >= 1:
            per_err = float(cfg_w.get("error_per", 0.05))
            max_bonus = float(cfg_w.get("error_max_bonus", 0.15))
            bonus = min(max_bonus, int(f.nb_erreurs) * per_err)
            score += bonus
            raisons.append(f"{f.nb_erreurs} erreurs pipeline (+{bonus:.2f})")

        for p in getattr(f, "suspicious_patterns", []) or []:
            incr = float(cfg_w.get("suspicious_pattern", 0.10))
            score += incr
            raisons.append(f"Pattern suspect: {p} (+{incr:.2f})")

        # 2) enseigne suspecte
        enseigne_raw = extracted_fields.get("enseigne", "")
        enseigne = str(enseigne_raw or "").lower().strip()
        if enseigne:
            for kw in cfg_enseigne_kw:
                if kw.lower() in enseigne:
                    incr = float(cfg_w.get("enseigne_suspicious", 0.25))
                    score += incr
                    raisons.append(f"Enseigne suspecte ('{enseigne_raw}') (+{incr:.2f})")
                    break

        # 3) champs critiques vides
        empty_weight = float(cfg_w.get("empty_critical_field", 0.15))
        for field_name in cfg_crit:
            val = extracted_fields.get(field_name)
            is_empty = (val is None) or (isinstance(val, str) and val.strip() == "")
            if is_empty:
                score += empty_weight
                raisons.append(f"Champ critique '{field_name}' vide (+{empty_weight:.2f})")

        # 4) refs suspectes
        refs = str(extracted_fields.get("references", "") or "").lower()
        if refs and cfg_ref_kw and any(kw.lower() in refs for kw in cfg_ref_kw):
            incr = float(cfg_w.get("references_suspicious", 0.30))
            score += incr
            raisons.append(f"Références produit suspectes (+{incr:.2f})")

        # 5) date achat
        date_str = extracted_fields.get("date_achat")
        if date_str:
            try:
                d = datetime.fromisoformat(str(date_str))
                min_year = int(cfg_date.get("min_year", 2020))
                max_year = int(cfg_date.get("max_year", 2030))
                if d.year < min_year or d.year > max_year:
                    incr = float(cfg_w.get("date_out_of_range", 0.30))
                    score += incr
                    raisons.append(f"Date d'achat hors intervalle [{min_year};{max_year}] (+{incr:.2f})")
            except Exception:
                incr = float(cfg_w.get("invalid_date_format", 0.20))
                score += incr
                raisons.append(f"Format date_achat invalide ('{date_str}') (+{incr:.2f})")

        # 6) IBAN signaux
        if external_signals.get("iban_present") is True:
            if external_signals.get("iban_valid") is False:
                incr = float(cfg_w.get("iban_invalid", 0.40))
                score += incr
                raisons.append(f"IBAN invalide (+{incr:.2f})")
            elif external_signals.get("iban_valid") is None:
                incr = float(cfg_w.get("iban_unknown", 0.10))
                score += incr
                raisons.append(f"IBAN non vérifiable (+{incr:.2f})")

        # 7) heuristique visuelle
        vis = external_signals.get("ai_visual_suspicion")
        if isinstance(vis, (int, float)) and float(vis) >= 0.6:
            incr = float(cfg_w.get("ai_visual_high", 0.30))
            score += incr
            raisons.append(f"Aspect visuel très propre/synthétique (score={float(vis):.2f}) (+{incr:.2f})")

        # 8) téléphone/email/plaque
        if external_signals.get("phone_present") is True:
            if external_signals.get("phone_valid") is False:
                incr = float(cfg_w.get("phone_invalid", 0.30))
                score += incr
                raisons.append(f"Numéro de téléphone invalide (+{incr:.2f})")
            elif external_signals.get("phone_valid") is None:
                incr = float(cfg_w.get("phone_unknown", 0.10))
                score += incr
                raisons.append(f"Numéro de téléphone non vérifiable (+{incr:.2f})")

        if external_signals.get("email_present") is True:
            if external_signals.get("email_disposable") is True:
                incr = float(cfg_w.get("email_disposable", 0.30))
                score += incr
                raisons.append(f"E-mail jetable détecté (+{incr:.2f})")
            if external_signals.get("email_format_valid") is False or external_signals.get("email_dns_valid") is False:
                incr = float(cfg_w.get("email_invalid", 0.20))
                score += incr
                raisons.append(f"E-mail invalide / MX invalide (+{incr:.2f})")

        if external_signals.get("plate_present") is True:
            if external_signals.get("plate_valid") is False:
                incr = float(cfg_w.get("plate_invalid", 0.40))
                score += incr
                raisons.append(f"Immatriculation invalide (+{incr:.2f})")
            elif external_signals.get("plate_valid") is None:
                incr = float(cfg_w.get("plate_unknown", 0.10))
                score += incr
                raisons.append(f"Immatriculation non vérifiable (+{incr:.2f})")

        # 9) doublons / quasi-doublons
        dup_supported = external_signals.get("duplicate_supported", False)
        dup_distance = external_signals.get("duplicate_distance")
        if dup_supported and isinstance(dup_distance, int):
            strong_max = int(self.config.get("duplicate", {}).get("strong_distance_max", 2))
            weak_max = int(self.config.get("duplicate", {}).get("weak_distance_max", 6))

            if dup_distance <= strong_max:
                incr = float(cfg_w.get("duplicate_detected", 0.25))
                score += incr
                raisons.append(f"Quasi-doublon détecté (dHash distance={dup_distance}) (+{incr:.2f})")
            elif dup_distance <= weak_max:
                incr = float(cfg_w.get("duplicate_suspected", 0.10))
                score += incr
                raisons.append(f"Similarité élevée (dHash distance={dup_distance}) (+{incr:.2f})")

        # 10) cohérence campagne/enseigne
        if enseigne and campagne_id:
            camp_key = str(campagne_id).lower()
            allowed_list = cfg_enseigne_allowed.get(camp_key)

            if not allowed_list:
                camp_cfg = cfg_campaigns.get(camp_key) or cfg_campaigns.get(str(campagne_id))
                if camp_cfg:
                    allowed_list = camp_cfg.get("allowed_enseignes", [])

            if allowed_list:
                allowed_norm = [str(a).strip().lower() for a in allowed_list]
                if enseigne not in allowed_norm:
                    incr = float(cfg_w.get("enseigne_incompatible_campaign", 0.40))
                    score += incr

                    msg = f"Enseigne '{enseigne_raw}' incohérente avec campagne '{campagne_id}' (+{incr:.2f})"
                    profile = cfg_enseigne_profiles.get(camp_key)
                    if profile:
                        seg = profile.get("segment")
                        expected = profile.get("expected_products") or []
                        if seg or expected:
                            msg += " – attendu: "
                            if seg:
                                msg += f"segment '{seg}'"
                            if expected:
                                msg += f", ex: {', '.join(expected[:3])}..."
                    raisons.append(msg)

        score = max(0.0, min(1.0, float(score)))
        return score, raisons

    def _risk_level(self, score: float) -> str:
        t = self.risk_thresholds or {}
        medium = float(t.get("medium", 0.30))
        high = float(t.get("high", 0.60))
        if score < medium:
            return "low" if score < float(t.get("low", 0.0)) else "medium"
        if score < high:
            return "high"
        return "high"

    def _decision(self, score: float) -> str:
        if score < self.seuil_review:
            return "ACCEPTER"
        if score < self.seuil_rejet:
            return "VERIFICATION_HUMAINE"
        return "REJETER"

    @staticmethod
    def _default_config() -> Dict[str, Any]:
        return {
            "risk_thresholds": {"low": 0.0, "medium": 0.30, "high": 0.60},
            "thresholds": {"review": 0.5, "reject": 0.8},
            "weights": {
                "base": 0.10,
                "red_flag": 0.50,
                "non_exploitable": 0.20,
                "low_quality": 0.20,
                "error_per": 0.05,
                "error_max_bonus": 0.15,
                "suspicious_pattern": 0.10,
                "empty_critical_field": 0.15,
                "references_suspicious": 0.30,
                "date_out_of_range": 0.30,
                "invalid_date_format": 0.20,
                "iban_invalid": 0.40,
                "iban_unknown": 0.10,
                "ai_visual_high": 0.30,
                "enseigne_suspicious": 0.25,
                "enseigne_incompatible_campaign": 0.40,
                "phone_invalid": 0.30,
                "phone_unknown": 0.10,
                "email_disposable": 0.30,
                "email_invalid": 0.20,
                "plate_invalid": 0.40,
                "plate_unknown": 0.10,
                "duplicate_detected": 0.25,
                "duplicate_suspected": 0.10,
            },
            "critical_fields": ["civilite", "prenom", "nom", "adresse", "code_postal", "ville", "pays", "date_achat", "numero_facture", "iban"],
            "enseigne_suspicious_keywords": ["test", "fake", "inconnu", "demo"],
            "references_suspicious_keywords": ["test", "fake", "demo"],
            "date_rules": {"min_year": 2020, "max_year": 2025},
            "duplicate": {"max_history": 5000, "strong_distance_max": 2, "weak_distance_max": 6},
        }
