
# app/main.py

from pathlib import Path
from uuid import uuid4
from typing import Any, Dict, Optional, List
from src.common.iban import validate_iban_with_openiban, IbanValidationError

from fastapi import FastAPI, UploadFile, File, Form, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from src.common.image_heuristics import compute_visual_ai_suspicion
from src.common.pydantic_schemas import DocumentInfo, DocumentEvaluation
from src.common.utils import load_yaml_config
from src.common.quality_control import QualityController
from src.common.evaluation_metrics import MetricsEvaluator
from src.models.gemini_pro_2_5 import GeminiPro25Extractor

from src.fraud.detector import FraudDetector
from src.fraud.schemas import FraudDetectionResult

from src.common.contact_checks import (
    validate_phone_with_numvalidate,
    PhoneValidationError,
    check_email_with_disify,
    EmailValidationError,
    check_plate_with_immat_api,
    PlateValidationError,
)


# ============================================================
#  Application FastAPI
# ============================================================

app = FastAPI(
    title="TakeOff Fraud Detection API",
    version="1.0.0",
    description=(
        "API de détection de fraude documentaire + routes historiques "
        "(create_operation / create_participation / create_feedback)."
    ),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
    allow_credentials=True,
)

# ============================================================
#  Initialisation du pipeline (QC + extraction + fraude)
# ============================================================

BASE_UPLOAD_DIR = Path("uploads")
BASE_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

# Chargement des configs (doivent exister dans config/)
models_config = load_yaml_config("config/models_config.yaml")
eval_config = load_yaml_config("config/evaluation_config.yaml")

quality_controller = QualityController(
    config=eval_config["quality_control"],
    red_flags_dir="results/api_red_flags",
    use_llm_check=False,
)

metrics_evaluator = MetricsEvaluator(eval_config["evaluation"])

extractor = GeminiPro25Extractor(
    model_config=models_config,
    quality_controller=quality_controller,
    metrics_evaluator=metrics_evaluator,
    output_dir="results/api",
)

fraud_detector = FraudDetector(
    seuil_review=0.5,
    seuil_rejet=0.8,
)

# ============================================================
#  Stockage en mémoire pour les routes historiques
# ============================================================

OPERATIONS: Dict[str, Dict[str, Any]] = {}
CODE_TO_UUID: Dict[str, str] = {}
FEEDBACKS: Dict[str, Any] = {}


# ============================================================
#  Modèles pour les anciennes routes
# ============================================================

class FieldDef(BaseModel):
    field: str
    type: str
    is_mandatory: bool = False


class DocDef(BaseModel):
    doc: str
    is_original: bool
    is_cut: bool
    is_multiple: bool
    is_mandatory: bool
    fields: List[FieldDef]


class CreateOperationIn(BaseModel):
    code: str
    label: str
    docs: List[DocDef]


class CreateOperationOut(BaseModel):
    uuid_operation: str


class CreateFeedbackIn(BaseModel):
    uuid_operation: str
    uuid_participation: str
    feedback: str
    status: Optional[str] = None
    note: Optional[str] = None


# ============================================================
#  Modèle de réponse pour la route de fraude
# ============================================================

class FraudDetectionResponse(BaseModel):
    document_id: str
    participation_id: Optional[str] = None
    campagne_id: Optional[str] = None
    type_document: Optional[str] = None

    fraud_score: float
    risk_level: str
    decision: str
    reasons: List[str]

    extracted_fields: Optional[Dict[str, Any]] = None
    fraud_details: FraudDetectionResult


# ============================================================
#  Helpers
# ============================================================

async def process_uploaded_document_to_doc_eval(
    file: UploadFile,
    type_document: str,
    campagne_id: str,
    participation_id: Optional[str] = None,
) -> DocumentEvaluation:
    """Sauvegarde le fichier, construit un DocumentInfo et lance le pipeline complet."""
    if not file.filename:
        raise HTTPException(status_code=400, detail="Aucun fichier fourni")

    suffix = Path(file.filename).suffix or ".bin"
    doc_uuid = str(uuid4())
    temp_path = BASE_UPLOAD_DIR / f"{doc_uuid}{suffix}"

    content = await file.read()
    with temp_path.open("wb") as f:
        f.write(content)

    if participation_id is None:
        participation_id = f"api-{doc_uuid}"

    doc_info = DocumentInfo(
        document_id=doc_uuid,
        png_paths=[str(temp_path)],          # ⬅️ IMPORTANT
        participation_id=participation_id,
        campagne_id=campagne_id,
        type_document=type_document,
        nombre_pages=1,
        original_path=str(temp_path),        # optionnel mais propre
    )


    context = {
        "campagne_id": campagne_id,
        "nom_campagne": campagne_id,
    }

    doc_eval = extractor.process_document(
        document_info=doc_info,
        ground_truth=None,
        context=context,
    )
    return doc_eval


# ============================================================
#  Routes communes
# ============================================================

@app.get("/health")
def health():
    return {"status": "ok"}


# ============================================================
#  Ancienne route : create_operation
# ============================================================

@app.post("/create_operation", response_model=CreateOperationOut)
def create_operation(op: CreateOperationIn):
    uuid_operation = str(uuid4())
    OPERATIONS[uuid_operation] = {
        "uuid_operation": uuid_operation,
        "payload": op.model_dump(),
    }
    CODE_TO_UUID[op.code] = uuid_operation
    return CreateOperationOut(uuid_operation=uuid_operation)


# ============================================================
#  Ancienne route : create_participation (branchée sur pipeline)
# ============================================================

@app.post("/create_participation")
async def create_participation(
    uuid_operation: str = Form(...),
    uuid_participant: str = Form(...),
    doc_type: str = Form(...),
    document: UploadFile = File(...),
    enable_normalization: bool = Form(True),  # conservé pour compatibilité
):
    # Vérifier l'opération
    operation = OPERATIONS.get(uuid_operation)
    if not operation:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"uuid_operation inconnu: {uuid_operation}",
        )

    op_payload = operation["payload"]

    # Vérifier que le doc_type existe dans l'opération
    doc_def = None
    for doc in op_payload.get("docs", []):
        if doc.get("doc") == doc_type:
            doc_def = doc
            break

    if doc_def is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"doc_type '{doc_type}' introuvable dans l'opération",
        )

    # Lancer le pipeline réel : QC + extraction + évaluation
    campagne_id = op_payload["code"]
    doc_eval = await process_uploaded_document_to_doc_eval(
        file=document,
        type_document=doc_type,
        campagne_id=campagne_id,
        participation_id=uuid_participant,
    )

    # Extraire les champs
    extracted_dict: Optional[Dict[str, Any]] = None
    if doc_eval.donnees_extraites is not None:
        try:
            extracted_dict = doc_eval.donnees_extraites.dict()
        except Exception:
            extracted_dict = getattr(doc_eval.donnees_extraites, "_original_data", {}) or {}

    # Réponse structurée (compatible avec l'esprit de l'API historique)
    fake_uuid_document = doc_eval.document_id

    return {
        "ExtractedFields": {
            "participation": {
                "operation": {
                    "code": op_payload["code"],
                    "label": op_payload["label"],
                    "uuid_operation": uuid_operation,
                },
                "participation_link_document": {
                    "uuid_document": fake_uuid_document,
                    "doc_type": doc_type,
                    "filename": document.filename,
                },
                "extracted": {
                    "document_type": doc_type,
                    "fields": extracted_dict or {},
                },
                "status": {
                    "is_exploitable": bool(doc_eval.exploitable),
                    "has_errors": bool(doc_eval.erreurs),
                },
                "errors": {
                    "red_flags": [e for e in (doc_eval.erreurs or []) if "red_flag" in e.lower()],
                    "warnings": [e for e in (doc_eval.erreurs or []) if "warning" in e.lower()],
                    "quality_check": {
                        "passed": bool(doc_eval.exploitable),
                        "red_flag": bool(doc_eval.red_flag),
                        "categorie": None,
                        "commentaire": "Contrôle qualité géré par le pipeline d'évaluation.",
                    },
                },
            }
        }
    }


# ============================================================
#  Ancienne route : create_feedback
# ============================================================

@app.post("/create_feedback")
def create_feedback(payload: CreateFeedbackIn):
    if payload.uuid_operation not in OPERATIONS:
        raise HTTPException(
            status_code=404,
            detail=f"uuid_operation inconnu : {payload.uuid_operation}",
        )

    feedback_id = f"feedback_{uuid4()}"
    FEEDBACKS[feedback_id] = {
        "feedback_id": feedback_id,
        "uuid_operation": payload.uuid_operation,
        "uuid_participation": payload.uuid_participation,
        "feedback": payload.feedback,
        "status": payload.status,
        "note": payload.note,
    }

    return {
        "feedback_id": feedback_id,
        "message": "Feedback enregistré.",
    }


# ------------------------------------------------------
# 📌 ROUTE FRAUD DETECTION (VERSION HEURISTIC ONLY)
# ------------------------------------------------------
@app.post("/fraud_detection", response_model=FraudDetectionResponse)
async def fraud_detection(
    config_path: str = "config/fraud_rules.yaml",
    file: UploadFile = File(...),
    type_document: str = Form("facture"),
    participation_id: Optional[str] = Form(None),
    campagne_id: Optional[str] = Form("api_fraud"),
):
    """
    Route principale de détection de fraude.
    Version : Extraction originale + IBAN + Heuristique image Locale
    """

    # 1) Extraction via ton pipeline
    try:
        doc_eval = await process_uploaded_document_to_doc_eval(
            file=file,
            type_document=type_document,
            campagne_id=campagne_id,
            participation_id=participation_id,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur extraction: {e}")

    # 2) Récupération des champs extraits
    extracted_dict = None
    if doc_eval.donnees_extraites is not None:
        try:
            extracted_dict = doc_eval.donnees_extraites.dict()
        except Exception:
            extracted_dict = getattr(
                doc_eval.donnees_extraites,
                "_original_data",
                {},
            ) or {}

    # 3) Signaux externes
    external_signals: Dict[str, Any] = {}

    # ---- IBAN
    iban = extracted_dict.get("iban") if extracted_dict else None
    if iban:
        try:
            data = await validate_iban_with_openiban(iban)
            external_signals["iban_present"] = True
            external_signals["iban_valid"] = data["valid"]
            external_signals["iban_country"] = data["country"]
            external_signals["iban_bank_name"] = data["bank_name"]
        except IbanValidationError as e:
            external_signals["iban_present"] = True
            external_signals["iban_valid"] = None
            external_signals["iban_error"] = str(e)
        except Exception as e:
            external_signals["iban_present"] = True
            external_signals["iban_valid"] = None
            external_signals["iban_error"] = f"unexpected_error: {e}"
    else:
        external_signals["iban_present"] = False

    # ---- Heuristique image : ai_visual_suspicion
    try:
        await file.seek(0)
        img_bytes = await file.read()
        if img_bytes:
            vis = compute_visual_ai_suspicion(img_bytes)
            if vis is not None:
                external_signals["ai_visual_suspicion"] = vis
    except Exception as e:
        external_signals["ai_visual_error"] = str(e)
    # ---- Téléphone / Email / Immatriculation ----
    telephone = None
    email = None
    immatriculation = None

    if extracted_dict:
        telephone = extracted_dict.get("telephone") or extracted_dict.get("tel")
        email = extracted_dict.get("email") or extracted_dict.get("mail")
        immatriculation = (
            extracted_dict.get("immatriculation")
            or extracted_dict.get("plaque_immatriculation")
            or extracted_dict.get("immatriculation_vehicule")
        )
    # On stocke aussi les valeurs brutes dans les signaux externes
    external_signals["phone_raw"] = telephone
    external_signals["email_raw"] = email
    external_signals["plate_raw"] = immatriculation
    # Téléphone
    if telephone:
        try:
            phone_info = await validate_phone_with_numvalidate(str(telephone))
            external_signals["phone_present"] = True
            external_signals["phone_valid"] = bool(phone_info.get("valid"))
            external_signals["phone_country"] = phone_info.get("countryCode")
        except PhoneValidationError as e:
            external_signals["phone_present"] = True
            external_signals["phone_valid"] = None
            external_signals["phone_error"] = str(e)
        except Exception as e:
            external_signals["phone_present"] = True
            external_signals["phone_valid"] = None
            external_signals["phone_error"] = f"unexpected_error: {e}"
    else:
        external_signals["phone_present"] = False

    # Email
    if email:
        try:
            email_info = await check_email_with_disify(str(email))
            external_signals["email_present"] = True
            external_signals["email_disposable"] = bool(
                email_info.get("disposable", False)
            )
            external_signals["email_format_valid"] = bool(
                email_info.get("format", True)
            )
            external_signals["email_dns_valid"] = bool(
                email_info.get("dns", True)
            )
        except EmailValidationError as e:
            external_signals["email_present"] = True
            external_signals["email_disposable"] = None
            external_signals["email_error"] = str(e)
        except Exception as e:
            external_signals["email_present"] = True
            external_signals["email_disposable"] = None
            external_signals["email_error"] = f"unexpected_error: {e}"
    else:
        external_signals["email_present"] = False

    # Immatriculation
    if immatriculation:
        try:
            plate_info = await check_plate_with_immat_api(str(immatriculation))
            external_signals["plate_present"] = True
            # si l'API répond 200, on considère la plaque comme valide
            external_signals["plate_valid"] = True
            external_signals["plate_brand"] = plate_info.get("brand")
            external_signals["plate_model"] = plate_info.get("model")
            external_signals["plate_year"] = plate_info.get("year")
        except PlateValidationError as e:
            external_signals["plate_present"] = True
            # cas particulier : NOT_FOUND => plaque invalide
            msg = str(e)
            if msg == "NOT_FOUND":
                external_signals["plate_valid"] = False
            else:
                external_signals["plate_valid"] = None
            external_signals["plate_error"] = msg
        except Exception as e:
            external_signals["plate_present"] = True
            external_signals["plate_valid"] = None
            external_signals["plate_error"] = f"unexpected_error: {e}"
    else:
        external_signals["plate_present"] = False

    # 4) Évaluation fraude
    fraud_result: FraudDetectionResult = fraud_detector.evaluate_document(
        doc_eval=doc_eval,
        external_signals=external_signals,
    )

    # 5) Réponse API
    return FraudDetectionResponse(
        document_id=doc_eval.document_id,
        participation_id=doc_eval.participation_id,
        campagne_id=doc_eval.campagne_id,
        type_document=doc_eval.type_document,
        fraud_score=fraud_result.fraude_score,
        risk_level=fraud_result.niveau_risque,
        decision=fraud_result.decision_recommandee,
        reasons=fraud_result.raisons,
        extracted_fields=extracted_dict,
        fraud_details=fraud_result,
    )