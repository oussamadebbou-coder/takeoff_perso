
# src/fraud/features.py

from typing import List

from src.common.pydantic_schemas import DocumentEvaluation
from .schemas import FraudFeatures


QC_ERRORS = ["non exploitable", "qualité", "quality", "contrôle qualité"]
HUMAN_REVIEW = ["verification humaine", "human_review_required", "HUMAN_REVIEW_REQUIRED"]


def _contains(texts: List[str], keywords: List[str]) -> bool:
    if not texts:
        return False
    combined = " ".join(t.lower() for t in texts if t)
    return any(k.lower() in combined for k in keywords)


def build_fraud_features_for_document(
    doc_eval: DocumentEvaluation,
    warnings: List[str] | None = None,
) -> FraudFeatures:
    """Construit les features de fraude à partir d'un DocumentEvaluation."""

    warnings = warnings or []
    errors = doc_eval.erreurs or []

    suspicious: List[str] = []

    # Pattern: complétion très haute mais précision très basse
    if (
        doc_eval.taux_completion_document is not None
        and doc_eval.precision_document is not None
        and doc_eval.taux_completion_document >= 0.99
        and doc_eval.precision_document <= 0.01
    ):
        suspicious.append("taux_completion=100% mais precision=0%")

    has_red_flag = False
    red_flag_value = None
    if isinstance(doc_eval.red_flag, bool):
        has_red_flag = doc_eval.red_flag
    elif isinstance(doc_eval.red_flag, str) and doc_eval.red_flag.strip():
        has_red_flag = True
        red_flag_value = doc_eval.red_flag

    features = FraudFeatures(
        exploitable=bool(doc_eval.exploitable),
        has_red_flag=has_red_flag,
        red_flag_value=red_flag_value,
        precision_document=doc_eval.precision_document,
        taux_completion_document=doc_eval.taux_completion_document,
        score_qualite_document=getattr(doc_eval, "score_qualite_document", None),
        nb_erreurs=len(errors),
        contains_qc_error=_contains(errors, QC_ERRORS),
        contains_human_review_warning=_contains(warnings, HUMAN_REVIEW),
        suspicious_patterns=suspicious,
        raw_errors=errors,
        raw_warnings=warnings,
    )

    return features
