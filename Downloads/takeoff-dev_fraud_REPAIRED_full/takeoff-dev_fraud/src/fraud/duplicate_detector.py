from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime
from typing import Optional, Dict, Any, List, Tuple

import io
from PIL import Image
import imagehash

try:
    import fitz  # PyMuPDF
except Exception:
    fitz = None


@dataclass
class HistoricalDocument:
    document_id: str
    participation_id: Optional[str]
    campagne_id: Optional[str]
    type_document: Optional[str]
    created_at: datetime

    dhash: str  # hex string
    dhash_size: int
    source_path: Optional[str] = None


class DuplicateDetectorInMemory:
    """
    Détection de quasi-doublons basée uniquement sur dHash (image).
    - distance = Hamming(dhash)
    - on considère "quasi-doublon" si distance <= threshold_distance (ex: 3)
    """

    def __init__(self, max_history: int = 5000, dhash_size: int = 8, threshold_distance: int = 3):
        self.max_history = max_history
        self.dhash_size = dhash_size
        self.threshold_distance = threshold_distance
        self._history: List[HistoricalDocument] = []

    # -------------------------
    # Public API
    # -------------------------
    def compute_duplicate_signals(
        self,
        doc_eval: Any,
        extracted_fields: Optional[Dict[str, Any]] = None,  # conservé pour compat, mais non utilisé
    ) -> Dict[str, Any]:
        doc_path = getattr(doc_eval, "document_path", None)

        # si pas de fichier, pas de signal
        if not doc_path:
            return self._empty()

        try:
            dhash_hex = self._compute_dhash_from_path(doc_path)
        except Exception as e:
            return {
                **self._empty(),
                "duplicate_supported": True,
                "duplicate_error": str(e),
            }

        current = HistoricalDocument(
            document_id=str(getattr(doc_eval, "document_id", "")),
            participation_id=getattr(doc_eval, "participation_id", None),
            campagne_id=getattr(doc_eval, "campagne_id", None),
            type_document=getattr(doc_eval, "type_document", None),
            created_at=datetime.utcnow(),
            dhash=dhash_hex,
            dhash_size=self.dhash_size,
            source_path=str(doc_path),
        )

        best_distance: Optional[int] = None
        best_match: Optional[HistoricalDocument] = None

        # scan O(n) (OK tant que max_history raisonnable)
        for past in self._history:
            dist = self._hamming_hex(current.dhash, past.dhash)
            if best_distance is None or dist < best_distance:
                best_distance = dist
                best_match = past
                if best_distance == 0:
                    break  # match parfait

        self._add_to_history(current)

        # pas de match avant (1er doc)
        if best_distance is None:
            return {
                **self._empty(),
                "duplicate_supported": True,
                "duplicate_hash": dhash_hex,
                "duplicate_distance": None,
                "duplicate_score": 0.0,
            }

        # score simple: 1.0 si distance 0 ; décroît jusqu’au seuil
        # tu peux changer la courbe si tu veux
        if best_distance <= self.threshold_distance:
            duplicate_score = 1.0 - (best_distance / max(1, self.threshold_distance))
        else:
            duplicate_score = 0.0

        return {
            "duplicate_supported": True,
            "duplicate_hash": dhash_hex,
            "duplicate_distance": int(best_distance),
            "duplicate_score": round(float(duplicate_score), 4),
            "duplicate_document_id": best_match.document_id if best_match else None,
            "duplicate_participation_id": best_match.participation_id if best_match else None,
            "duplicate_campaign_id": best_match.campagne_id if best_match else None,
        }

    # -------------------------
    # Internals
    # -------------------------
    def _empty(self) -> Dict[str, Any]:
        return {
            "duplicate_supported": True,
            "duplicate_score": 0.0,
            "duplicate_document_id": None,
            "duplicate_participation_id": None,
            "duplicate_campaign_id": None,
        }

    def _add_to_history(self, doc: HistoricalDocument) -> None:
        self._history.append(doc)
        if len(self._history) > self.max_history:
            overflow = len(self._history) - self.max_history
            if overflow > 0:
                self._history = self._history[overflow:]

    def _compute_dhash_from_path(self, path: str) -> str:
        p = str(path).lower()
        if p.endswith(".pdf"):
            img = self._pdf_first_page_to_image(path)
        else:
            img = Image.open(path)

        img = img.convert("RGB")
        h = imagehash.dhash(img, hash_size=self.dhash_size)
        return str(h)  # hex

    def _pdf_first_page_to_image(self, pdf_path: str) -> Image.Image:
        if fitz is None:
            raise RuntimeError("PyMuPDF (fitz) not installed, cannot convert PDF to image")

        doc = fitz.open(pdf_path)
        if doc.page_count == 0:
            raise ValueError("PDF vide")

        page = doc.load_page(0)

        # zoom modéré (évite images énormes)
        mat = fitz.Matrix(2.0, 2.0)
        pix = page.get_pixmap(matrix=mat, alpha=False)
        doc.close()

        img_bytes = pix.tobytes("png")
        return Image.open(io.BytesIO(img_bytes))

    @staticmethod
    def _hamming_hex(h1: str, h2: str) -> int:
        # imagehash stocke en hex -> convert to int then xor then count bits
        i1 = int(h1, 16)
        i2 = int(h2, 16)
        return (i1 ^ i2).bit_count()
