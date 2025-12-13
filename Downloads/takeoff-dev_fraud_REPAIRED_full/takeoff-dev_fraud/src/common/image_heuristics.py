# src/common/image_heuristics.py

import io
from typing import Optional

import numpy as np

try:
    import cv2
except ImportError:
    cv2 = None

from PIL import Image


class ImageHeuristicsError(Exception):
    """Erreur lors de l'analyse heuristique de l'image."""
    pass


def _load_image_as_gray(image_bytes: bytes) -> np.ndarray:
    if not image_bytes:
        raise ImageHeuristicsError("Image vide")

    try:
        img = Image.open(io.BytesIO(image_bytes)).convert("L")  # niveaux de gris
    except Exception as e:
        raise ImageHeuristicsError(f"Impossible de charger l'image: {e}")

    return np.array(img)


def compute_visual_ai_suspicion(image_bytes: bytes) -> Optional[float]:
    """
    Retourne un score heuristique ∈ [0,1] indiquant si l'image "ressemble"
    plutôt à un rendu synthétique propre qu'à un scan/photo.

    0.0 = très probablement scan/photo
    1.0 = très probablement rendu synthétique

    ⚠️ Ce n'est PAS un classifieur parfait, juste un indicateur.
    """
    if cv2 is None:
        # OpenCV non dispo -> pas de score visuel
        return None

    gray = _load_image_as_gray(image_bytes)

    # Netteté (variance du Laplacien)
    lap = cv2.Laplacian(gray, cv2.CV_64F)
    sharpness = lap.var()

    # Bruit approx : écart-type de la différence avec un flou léger
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    high_freq = gray.astype(float) - blurred.astype(float)
    noise_level = high_freq.std()

    # Homogénéité globale (écart-type global)
    global_std = gray.std()

    # Normalisations grossières (à ajuster avec de vrais exemples)
    sharp_norm = min(sharpness / 500.0, 1.0)      # >500 = très net
    noise_norm = min(noise_level / 30.0, 1.0)     # >30 = très bruité
    global_norm = min(global_std / 50.0, 1.0)     # >50 = très contrasté

    # IA-like : fort sharp_norm, faible noise_norm, faible global_norm
    ai_like = (
        0.5 * sharp_norm
        + 0.25 * (1.0 - noise_norm)
        + 0.25 * (1.0 - global_norm)
    )

    ai_like = max(0.0, min(1.0, float(ai_like)))
    return ai_like
