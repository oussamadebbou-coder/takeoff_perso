
from uuid import uuid4
from pathlib import Path
from typing import Any, Dict, Optional, List

from fastapi import FastAPI, UploadFile, File, Form, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from src.common.iban import validate_iban_with_openiban, IbanValidationError
from src.common.image_heuristics import compute_visual_ai_suspicion
from src.common.pydantic_schemas import DocumentInfo, DocumentEvaluation
from src.common.utils import load_yaml_config
from src.common.quality_control import QualityController
from src.common.evaluation_metrics import MetricsEvaluator
from src.common.contact_checks import (
    validate_phone_with_numvalidate,
    PhoneValidationError,
    check_email_with_disify,
    EmailValidationError,
    check_plate_with_immat_api,
    PlateValidationError,
)
from src.common.siret import validate_siret, SiretValidationError
from src.common.synthid_service import SynthIDService

from src.models.gemini_pro_2_5 import GeminiPro25Extractor

from src.fraud.detector import FraudDetector
from src.fraud.schemas import FraudDetectionResult
from src.fraud.duplicate_detector import DuplicateDetectorInMemory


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

BASE_UPLOAD_DIR = Path("uploads")
BASE_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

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

synthid_service = SynthIDService(config_path="config/synthid_config.yaml")

duplicate_detector = DuplicateDetectorInMemory(max_history=5000)


OPERATIONS: Dict[str, Dict[str, Any]] = {}
CODE_TO_UUID: Dict[str, str] = {}
FEEDBACKS: Dict[str, Any] = {}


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


class OperationInfo(BaseModel):
    uuid_operation: str
    payload: Dict[str, Any]


class CreateFeedbackIn(BaseModel):
    uuid_operation: str
    uuid_participation: str
    feedback: str
    status: Optional[str] = None
    note: Optional[str] = None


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


async def process_uploaded_document_to_doc_eval(
    file: UploadFile,
    type_document: str,
    campagne_id: str,
    participation_id: Optional[str] = None,
) -> DocumentEvaluation:
    """
    1. Sauvegarde le fichier uploadé dans uploads/
    2. Appelle l'extracteur GeminiPro25 via OpenRouter
    3. Construit un DocumentEvaluation avec donnees_extraites peuplé
    """
    if not file.filename:
        raise HTTPException(status_code=400, detail="Aucun fichier fourni")

    # 1) Sauvegarde du fichier
    suffix = Path(file.filename).suffix or ".bin"
    document_id = str(uuid4())
    doc_uuid = str(uuid4())
    temp_path = BASE_UPLOAD_DIR / f"{doc_uuid}{suffix}"

    content = await file.read()
    with temp_path.open("wb") as f:
        f.write(content)

    if participation_id is None:
        participation_id = f"api-{doc_uuid}"

    # 2) Contexte minimal pour le prompt (campagne)
    context = {
        "campagne_id": campagne_id,
        "nom_campagne": campagne_id,
        "type_document": type_document,
    }

    # 3) Appel de l'extracteur LLM (Gemini Pro 2.5 via OpenRouter)
    extraction = None
    try:
        # Document simple = une seule image / un seul PDF
        extraction = extractor.extract_from_single_image(
            image_path=str(temp_path),
            context=context,
        )
    except Exception as e:
        # On loggue mais on ne casse pas la route : la fraude fonctionnera
        # avec extracted_fields = null et l'erreur sera remontée plus loin
        import logging
        logging.getLogger(__name__).error(
            f"Erreur lors de l'extraction LLM: {e}"
        )
        extraction = None

    # 4) Construction du DocumentEvaluation
    doc_eval = DocumentEvaluation(
        document_id=document_id,
        participation_id=participation_id,
        campagne_id=campagne_id,
        type_document=type_document,
        donnees_extraites=extraction,    # ⬅️ ICI maintenant on la passe
        document_path=str(temp_path),
    )

    return doc_eval



@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/create_operation", response_model=CreateOperationOut)
def create_operation(op: CreateOperationIn):
    uuid_operation = str(uuid4())
    OPERATIONS[uuid_operation] = {
        "uuid_operation": uuid_operation,
        "payload": op.model_dump(),
    }
    CODE_TO_UUID[op.code] = uuid_operation
    return CreateOperationOut(uuid_operation=uuid_operation)


@app.get("/operations", response_model=List[OperationInfo])
def list_operations() -> List[OperationInfo]:
    return [
        OperationInfo(
            uuid_operation=uuid_op,
            payload=op.get("payload", {}),
        )
        for uuid_op, op in OPERATIONS.items()
    ]


@app.post("/create_participation")
async def create_participation(
    uuid_operation: str = Form(...),
    uuid_participant: str = Form(...),
    doc_type: str = Form(...),
    document: UploadFile = File(...),
    enable_normalization: bool = Form(True),
):
    operation = OPERATIONS.get(uuid_operation)
    if not operation:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"uuid_operation inconnu: {uuid_operation}",
        )

    op_payload = operation["payload"]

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

    campagne_id = op_payload["code"]
    doc_eval = await process_uploaded_document_to_doc_eval(
        file=document,
        type_document=doc_type,
        campagne_id=campagne_id,
        participation_id=uuid_participant,
    )

    extracted_dict: Optional[Dict[str, Any]] = None
    if doc_eval.donnees_extraites is not None:
        try:
            extracted_dict = doc_eval.donnees_extraites.dict()
        except Exception:
            extracted_dict = getattr(doc_eval.donnees_extraites, "_original_data", {}) or {}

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
                    "is_exploitable": bool(getattr(doc_eval, "exploitable", True)),
                    "has_errors": bool(getattr(doc_eval, "erreurs", [])),
                },
                "errors": {
                    "red_flags": [],
                    "warnings": [],
                    "quality_check": {
                        "passed": bool(getattr(doc_eval, "exploitable", True)),
                        "red_flag": bool(getattr(doc_eval, "red_flag", False)),
                        "categorie": None,
                        "commentaire": "Contrôle qualité géré par le pipeline d'évaluation.",
                    },
                },
            }
        }
    }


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


@app.post("/fraud_detection", response_model=FraudDetectionResponse)
async def fraud_detection(
    config_path: str = "config/fraud_rules.yaml",
    file: UploadFile = File(...),
    type_document: str = Form("facture"),
    participation_id: Optional[str] = Form(None),
    campagne_id: Optional[str] = Form("api_fraud"),
):
    try:
        doc_eval = await process_uploaded_document_to_doc_eval(
            file=file,
            type_document=type_document,
            campagne_id=campagne_id,
            participation_id=participation_id,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur extraction: {e}")

    extracted_dict = None
    if getattr(doc_eval, "donnees_extraites", None) is not None:
        try:
            extracted_dict = doc_eval.donnees_extraites.dict()
        except Exception:
            extracted_dict = getattr(
                doc_eval.donnees_extraites,
                "_original_data",
                {},
            ) or {}

    external_signals: Dict[str, Any] = {}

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

    try:
        await file.seek(0)
        img_bytes = await file.read()
        if img_bytes:
            vis = compute_visual_ai_suspicion(img_bytes)
            if vis is not None:
                external_signals["ai_visual_suspicion"] = vis
    except Exception as e:
        external_signals["ai_visual_error"] = str(e)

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

    external_signals["phone_raw"] = telephone
    external_signals["email_raw"] = email
    external_signals["plate_raw"] = immatriculation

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

    if immatriculation:
        try:
            plate_info = await check_plate_with_immat_api(str(immatriculation))
            external_signals["plate_present"] = True
            external_signals["plate_valid"] = True
            external_signals["plate_brand"] = plate_info.get("brand")
            external_signals["plate_model"] = plate_info.get("model")
            external_signals["plate_year"] = plate_info.get("year")
        except PlateValidationError as e:
            external_signals["plate_present"] = True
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

    siret_value = None
    if extracted_dict:
        siret_value = (
            extracted_dict.get("siret")
            or extracted_dict.get("siren_siret")
            or extracted_dict.get("siren")
        )
    external_signals["siret_raw"] = siret_value
    if siret_value:
        try:
            siret_norm = validate_siret(str(siret_value))
            external_signals["siret_present"] = True
            external_signals["siret_valid"] = True
            external_signals["siret_normalized"] = siret_norm
        except SiretValidationError as e:
            external_signals["siret_present"] = True
            external_signals["siret_valid"] = False
            external_signals["siret_error"] = str(e)
    else:
        external_signals["siret_present"] = False

    try:
        synthid_paths = []
        doc_path = getattr(doc_eval, "document_path", None)
        if doc_path:
            synthid_paths.append(doc_path)
        if synthid_paths and synthid_service.is_enabled():
            synth_result = synthid_service.analyze_images(synthid_paths)
            external_signals.update(synth_result.to_external_signals())
        else:
            external_signals.setdefault("synthid_supported", False)
    except Exception as e:
        external_signals["synthid_supported"] = False
        external_signals["synthid_error"] = str(e)

    try:
        dup_signals = duplicate_detector.compute_duplicate_signals(
            doc_eval=doc_eval,
            extracted_fields=extracted_dict or {},
        )
        external_signals.update(dup_signals)
    except Exception as e:
        external_signals["duplicate_score"] = 0.0
        external_signals["duplicate_error"] = str(e)

    fraud_result: FraudDetectionResult = fraud_detector.evaluate_document(
        doc_eval=doc_eval,
        external_signals=external_signals,
    )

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
