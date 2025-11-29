# src/fraud/detector.py

from typing import List, Dict, Any, Optional
from datetime import datetime

from src.common.pydantic_schemas import DocumentEvaluation
from src.common.utils import load_yaml_config

from .schemas import FraudDetectionResult, FraudFeatures
from .features import build_fraud_features_for_document


class FraudDetector:
    """
    Détecteur de fraude basé sur :
      - les signaux du pipeline (DocumentEvaluation -> FraudFeatures)
      - des règles métiers définies dans un YAML
      - des signaux externes (IBAN, heuristique visuelle, etc.)
    """

    def __init__(
        self,
        seuil_review: float = 0.5,
        seuil_rejet: float = 0.8,
        config: Optional[Dict[str, Any]] = None,
        config_path: Optional[str] = None,
    ) -> None:
        # Charger éventuellement une config YAML
        if config is None and config_path is not None:
            try:
                config = load_yaml_config(config_path)
            except Exception:
                config = None

        if config is None:
            config = self._default_config()

        self.config = config

        # Seuils issus de la config, avec fallback sur les arguments
        thresholds = config.get("thresholds")
        if thresholds is not None:
            self.seuil_review = thresholds.get("review", seuil_review)
            self.seuil_rejet = thresholds.get("reject", seuil_rejet)
        else:
            # Supporte aussi un schéma "risk_thresholds" (low/medium/high)
            risk_thresholds = config.get("risk_thresholds", {})
            self.seuil_review = risk_thresholds.get("medium", seuil_review)
            self.seuil_rejet = risk_thresholds.get("high", seuil_rejet)

    # ------------------------------------------------------------------ #
    #  API principale
    # ------------------------------------------------------------------ #

    def evaluate_document(
        self,
        doc_eval: DocumentEvaluation,
        warnings: Optional[List[str]] = None,
        external_signals: Optional[Dict[str, Any]] = None,
    ) -> FraudDetectionResult:
        """
        Calcule la probabilité de fraude pour un document.

        - doc_eval : résultat du pipeline d'extraction/évaluation
        - warnings : éventuels warnings texte (optionnel)
        - external_signals : signaux externes (IBAN, visuel, etc.)
        """

        warnings = warnings or []
        external_signals = external_signals or {}

        # 1) Features intermédiaires à partir du pipeline
        features = build_fraud_features_for_document(doc_eval, warnings=warnings)

        # 2) Récupérer les champs extraits (dict) pour les règles métiers
        extracted_fields: Dict[str, Any] = {}
        if doc_eval.donnees_extraites is not None:
            try:
                extracted_fields = doc_eval.donnees_extraites.dict()
            except Exception:
                extracted_fields = getattr(
                    doc_eval.donnees_extraites, "_original_data", {}
                ) or {}

        campagne_id = getattr(doc_eval, "campagne_id", None)

        # 3) Scoring heuristique global
        score, raisons = self._compute_score(
            features,
            extracted_fields=extracted_fields,
            external_signals=external_signals,
            campagne_id=campagne_id,
        )

        # 4) Décision
        niveau_risque, decision = self._decision(score)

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

    # ------------------------------------------------------------------ #
    #  Scoring détaillé
    # ------------------------------------------------------------------ #

    def _compute_score(
        self,
        f: FraudFeatures,
        extracted_fields: Optional[Dict[str, Any]] = None,
        external_signals: Optional[Dict[str, Any]] = None,
        campagne_id: Optional[str] = None,
    ) -> tuple[float, List[str]]:
        """
        Transforme :
          - les features du pipeline (f)
          - les champs extraits (extracted_fields)
          - les signaux externes (IBAN, visuel, etc.)
          - la campagne courante

        en un score de fraude + liste de raisons textuelles.
        """

        external_signals = external_signals or {}
        extracted_fields = extracted_fields or {}

        cfg_w = self.config.get("weights", {})
        cfg_crit = self.config.get("critical_fields", [])
        cfg_enseigne_kw = self.config.get("enseigne_suspicious_keywords", [])
        cfg_ref_kw = self.config.get("references_suspicious_keywords", [])
        cfg_date = (
            self.config.get("date_rules")
            or self.config.get("date_range", {})
        )
        cfg_campaigns = self.config.get("campaigns", {})
        cfg_enseigne_allowed = self.config.get("enseigne_allowed_map", {})
        cfg_enseigne_profiles = self.config.get("enseigne_profiles", {})

        score = float(cfg_w.get("base", 0.1))
        raisons: List[str] = [f"Score de base {score:.2f}"]

        # ---------- 1) Signaux pipeline (techniques) ----------

        if getattr(f, "has_red_flag", False):
            incr = float(cfg_w.get("red_flag", 0.5))
            score += incr
            if getattr(f, "red_flag_value", None):
                raisons.append(
                    f"Red flag explicite: {f.red_flag_value} (+{incr:.2f})"
                )
            else:
                raisons.append(f"Red flag booléen (+{incr:.2f})")

        if not getattr(f, "exploitable", True):
            incr = float(cfg_w.get("non_exploitable", 0.2))
            score += incr
            raisons.append(
                f"Document marqué non exploitable (+{incr:.2f})"
            )

        if getattr(f, "score_qualite_document", None) is not None:
            if f.score_qualite_document < 0.5:
                incr = float(cfg_w.get("low_quality", 0.2))
                score += incr
                raisons.append(
                    f"Score de qualité document faible ({f.score_qualite_document:.2f}) (+{incr:.2f})"
                )

        if getattr(f, "nb_erreurs", 0) >= 1:
            per_err = float(cfg_w.get("error_per", 0.05))
            max_bonus = float(cfg_w.get("error_max_bonus", 0.15))
            bonus = min(max_bonus, f.nb_erreurs * per_err)
            score += bonus
            raisons.append(
                f"{f.nb_erreurs} erreurs dans le pipeline (+{bonus:.2f})"
            )

        for p in getattr(f, "suspicious_patterns", []) or []:
            incr = float(cfg_w.get("suspicious_pattern", 0.1))
            score += incr
            raisons.append(f"Pattern suspect: {p} (+{incr:.2f})")

        # ---------- 2) Règles métier sur le contenu ----------

        # 2.1 Enseigne "suspecte" (contient faux/fake/test/bidon/etc.)
        enseigne_raw = extracted_fields.get("enseigne", "")
        enseigne = str(enseigne_raw or "").lower().strip()
        if enseigne and cfg_enseigne_kw:
            for kw in cfg_enseigne_kw:
                if kw.lower() in enseigne:
                    incr = float(cfg_w.get("enseigne_suspicious", 0.4))
                    score += incr
                    raisons.append(
                        f"Enseigne suspecte ('{enseigne_raw}') (+{incr:.2f})"
                    )
                    break

        # 2.2 Champs critiques vides
        empty_critical_weight = float(cfg_w.get("empty_critical_field", 0.15))
        for field_name in cfg_crit:
            val = extracted_fields.get(field_name)
            if val is None:
                is_empty = True
            elif isinstance(val, str):
                is_empty = (val.strip() == "")
            else:
                is_empty = False

            if is_empty:
                score += empty_critical_weight
                raisons.append(
                    f"Champ critique '{field_name}' vide (+{empty_critical_weight:.2f})"
                )

        # 2.3 Références / libellés produits contenant des mots "test"/"fake"/etc.
        refs = str(extracted_fields.get("references", "") or "").lower()
        if refs and cfg_ref_kw:
            if any(kw.lower() in refs for kw in cfg_ref_kw):
                incr = float(cfg_w.get("references_suspicious", 0.3))
                score += incr
                raisons.append(
                    f"Références produit suspectes ({refs}) (+{incr:.2f})"
                )

        # 2.4 Date d'achat hors intervalle ou invalide
        date_str = extracted_fields.get("date_achat")
        if date_str:
            try:
                d = datetime.fromisoformat(str(date_str))
                min_year = int(cfg_date.get("min_year", 2020))
                max_year = int(cfg_date.get("max_year", 2030))
                if d.year < min_year or d.year > max_year:
                    incr = float(cfg_w.get("date_out_of_range", 0.3))
                    score += incr
                    raisons.append(
                        f"Date d'achat hors intervalle [{min_year};{max_year}] (+{incr:.2f})"
                    )
            except Exception:
                incr = float(cfg_w.get("invalid_date_format", 0.2))
                score += incr
                raisons.append(
                    f"Format de date d'achat invalide: '{date_str}' (+{incr:.2f})"
                )

        # ---------- 3) IBAN (signaux externes) ----------

        iban_present = external_signals.get("iban_present")
        iban_valid = external_signals.get("iban_valid")

        if iban_present:
            if iban_valid is False:
                incr = float(cfg_w.get("iban_invalid", 0.4))
                score += incr
                raisons.append("IBAN invalide selon OpenIBAN (+{:.2f})".format(incr))
            elif iban_valid is None:
                incr = float(cfg_w.get("iban_unknown", 0.1))
                score += incr
                raisons.append("IBAN non vérifiable (+{:.2f})".format(incr))

        # ---------- 4) Heuristique visuelle ----------

        vis = external_signals.get("ai_visual_suspicion")
        if isinstance(vis, (int, float)):
            vis = float(vis)
            if vis >= 0.6:
                incr = float(cfg_w.get("ai_visual_high", 0.3))
                score += incr
                raisons.append(
                    f"Aspect visuel très propre/synthétique (score={vis:.2f}) (+{incr:.2f})"
                )
        # ======================================================
        # 5) Téléphone / Email / Immatriculation
        # ======================================================

        # Téléphone
        phone_present = external_signals.get("phone_present")
        phone_valid = external_signals.get("phone_valid")

        if phone_present:
            if phone_valid is False:
                incr = float(cfg_w.get("phone_invalid", 0.3))
                score += incr
                raisons.append(
                    f"Numéro de téléphone invalide (+{incr:.2f})"
                )
            elif phone_valid is None:
                incr = float(cfg_w.get("phone_unknown", 0.1))
                score += incr
                raisons.append(
                    f"Numéro de téléphone non vérifiable (+{incr:.2f})"
                )

        # Email
        email_present = external_signals.get("email_present")
        if email_present:
            disposable = external_signals.get("email_disposable")
            if disposable is True:
                incr = float(cfg_w.get("email_disposable", 0.3))
                score += incr
                raisons.append(
                    f"Adresse e-mail jetable détectée (+{incr:.2f})"
                )

            format_valid = external_signals.get("email_format_valid")
            dns_valid = external_signals.get("email_dns_valid")

            if format_valid is False or dns_valid is False:
                incr = float(cfg_w.get("email_invalid", 0.2))
                score += incr
                raisons.append(
                    f"Adresse e-mail invalide ou domaine MX invalide (+{incr:.2f})"
                )

        # Immatriculation
        plate_present = external_signals.get("plate_present")
        plate_valid = external_signals.get("plate_valid")

        if plate_present:
            if plate_valid is False:
                incr = float(cfg_w.get("plate_invalid", 0.4))
                score += incr
                raisons.append(
                    f"Immatriculation véhicule invalide (+{incr:.2f})"
                )
            elif plate_valid is None:
                incr = float(cfg_w.get("plate_unknown", 0.1))
                score += incr
                raisons.append(
                    f"Immatriculation véhicule non vérifiable (+{incr:.2f})"
                )

        # ---------- 6) Cohérence campagne / enseigne ----------

        if enseigne and campagne_id:
            camp_key = str(campagne_id).lower()
            allowed_list = cfg_enseigne_allowed.get(camp_key)

            # fallback : si pas dans enseigne_allowed_map, on regarde dans campaigns
            if not allowed_list:
                camp_cfg = cfg_campaigns.get(camp_key) or cfg_campaigns.get(
                    str(campagne_id)
                )
                if camp_cfg:
                    allowed_list = camp_cfg.get("allowed_enseignes", [])

            if allowed_list:
                allowed_norm = [a.strip().lower() for a in allowed_list]
                if enseigne not in allowed_norm:
                    incr = float(
                        cfg_w.get("enseigne_incompatible_campaign", 0.4)
                    )
                    score += incr

                    msg = (
                        f"Enseigne extraite '{enseigne_raw}' incohérente "
                        f"avec la campagne '{campagne_id}' (+{incr:.2f})"
                    )

                    profile = cfg_enseigne_profiles.get(camp_key)
                    if profile:
                        seg = profile.get("segment")
                        expected = profile.get("expected_products") or []
                        if seg or expected:
                            msg += " – campagne attendue sur segment"
                            if seg:
                                msg += f" '{seg}'"
                            if expected:
                                msg += (
                                    f", produits typiques: "
                                    f"{', '.join(expected[:3])}..."
                                )
                    raisons.append(msg)

        # Clamp final
        score = max(0.0, min(1.0, float(score)))
        return score, raisons

    # ------------------------------------------------------------------ #
    #  Décision métier
    # ------------------------------------------------------------------ #

    def _decision(self, score: float) -> tuple[str, str]:
        if score < 0.2:
            return "low", "ACCEPTER"
        if score < self.seuil_review:
            return "medium", "ACCEPTER"
        if score < self.seuil_rejet:
            return "high", "VERIFICATION_HUMAINE"
        return "critical", "REJETER"

    # ------------------------------------------------------------------ #
    #  Config par défaut (si pas de YAML)
    # ------------------------------------------------------------------ #

    @staticmethod
    def _default_config() -> Dict[str, Any]:
        return {
            "thresholds": {
                "review": 0.5,
                "reject": 0.8,
            },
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
                "enseigne_suspicious": 0.40,
                "enseigne_incompatible_campaign": 0.40,
            },
            "critical_fields": [
                "date_achat",
                "numero_facture",
                "adresse",
                "code_postal",
                "ville",
            ],
            "enseigne_suspicious_keywords": [
                "faux",
                "fake",
                "test",
                "bidon",
            ],
            "references_suspicious_keywords": [
                "test",
                "fake",
                "demo",
            ],
            "date_range": {
                "min_year": 2020,
                "max_year": 2025,
            },
        }
