
# src/fraud/schemas.py

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class FraudFeatures(BaseModel):
    """Features intermédiaires utilisés pour le scoring de fraude."""

    exploitable: bool = True
    has_red_flag: bool = False
    red_flag_value: Optional[str] = None

    precision_document: Optional[float] = None
    taux_completion_document: Optional[float] = None
    score_qualite_document: Optional[float] = None

    nb_erreurs: int = 0
    contains_qc_error: bool = False
    contains_human_review_warning: bool = False

    suspicious_patterns: List[str] = Field(default_factory=list)
    raw_errors: List[str] = Field(default_factory=list)
    raw_warnings: List[str] = Field(default_factory=list)


class FraudDetectionResult(BaseModel):
    """Résultat de la détection de fraude pour un document."""

    document_id: str
    participation_id: Optional[str] = None
    type_document: Optional[str] = None

    fraude_score: float = Field(..., ge=0.0, le=1.0)
    niveau_risque: str
    decision_recommandee: str

    raisons: List[str]

    features: FraudFeatures
    external_signals: Dict[str, Any] = Field(default_factory=dict)
