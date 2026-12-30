"""Choose a webcam exposure from test photos and keep it."""

from __future__ import annotations

import logging

import numpy as np

from carveracontroller.addons.auto_stock_probing.webcam import Webcam

# Exposure times are 2**value seconds: -5 is about 31 ms, -10 about 1 ms.
BRIGHTEST = -5
DARKEST = -10
START = -7
# A pixel is blown out when any colour channel reaches this value.
BLOWN_OUT_LEVEL = 250
# Glare on the bare metal bed is never fully avoidable. On photos of the bed this limit
# separates a usable exposure (up to 7 % blown out) from the next brighter one (from 12 %).
MAX_BLOWN_OUT = 0.10

logger = logging.getLogger(__name__)


def blown_out_share(photo: np.ndarray) -> float:
    """Return the share of pixels, 0 to 1, that are too bright to show any detail."""
    return float((photo.max(axis=2) >= BLOWN_OUT_LEVEL).mean())


def lock_exposure(camera: Webcam) -> int:
    """Set the brightest exposure that keeps blown-out pixels below MAX_BLOWN_OUT, and return it.

    Brightest, because short exposures show stripes under flickering light.
    Raises WebcamError when the camera has no exposure control.
    """

    def is_usable(exposure: int) -> bool:
        camera.set_exposure(exposure)
        share = blown_out_share(camera.take_photo())
        logger.debug(f"Exposure {exposure}: {share:.1%} blown out")
        return share < MAX_BLOWN_OUT

    exposure = START
    if is_usable(exposure):
        while exposure < BRIGHTEST:
            if not is_usable(exposure + 1):
                camera.set_exposure(exposure)
                break
            exposure += 1
    else:
        while exposure > DARKEST:
            exposure -= 1
            if is_usable(exposure):
                break
        else:
            logger.warning(f"Too much glare even at the darkest exposure, {DARKEST}")
    logger.info(f"Webcam exposure locked at {exposure}")
    return exposure
