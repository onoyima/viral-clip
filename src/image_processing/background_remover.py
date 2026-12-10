"""Background removal using rembg (U²Net)."""

import numpy as np
from pathlib import Path
from PIL import Image
from loguru import logger

from src.utils.config import Config


class BackgroundRemover:
    """Removes background from product images using AI."""

    def __init__(self, config: Config):
        self.config = config
        self._check_rembg()

    def _check_rembg(self):
        """Check if rembg is available."""
        try:
            import rembg
            logger.info("rembg available for background removal")
        except ImportError:
            logger.warning("rembg not installed. Install with: pip install rembg[gpu]")
            raise RuntimeError("rembg required. Run: pip install rembg[gpu]")

    def remove_background(self, image_path: str, output_path: Path) -> str:
        """Remove background from image.

        Args:
            image_path: Input image path
            output_path: Output PNG with alpha channel

        Returns:
            Path to transparent image
        """
        from rembg import remove

        logger.info(f"Removing background from: {image_path}")

        # Load image
        input_image = Image.open(image_path)

        # Convert to RGB if necessary
        if input_image.mode in ('RGBA', 'LA', 'P'):
            input_image = input_image.convert('RGB')

        # Remove background
        output_image = remove(input_image)

        # Save with alpha
        output_image.save(output_path, 'PNG')

        logger.info(f"Transparent image saved: {output_path}")
        return str(output_path)

    def remove_background_simple(self, image_path: str, output_path: Path) -> str:
        """Fallback background removal using color thresholding."""
        import cv2

        logger.info(f"Using simple background removal for: {image_path}")

        img = cv2.imread(image_path)
        if img is None:
            raise ValueError(f"Could not load image: {image_path}")

        # Convert to RGB
        img_rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)

        # Create mask using GrabCut
        mask = np.zeros(img.shape[:2], np.uint8)
        bgd_model = np.zeros((1, 65), np.float64)
        fgd_model = np.zeros((1, 65), np.float64)

        # Initial rectangle (assume product is centered)
        height, width = img.shape[:2]
        rect = (int(width*0.1), int(height*0.1), int(width*0.8), int(height*0.8))

        cv2.grabCut(img, mask, rect, bgd_model, fgd_model, 5, cv2.GC_INIT_WITH_RECT)

        # Create binary mask
        mask2 = np.where((mask == 2) | (mask == 0), 0, 1).astype('uint8')

        # Apply mask
        img_rgba = cv2.cvtColor(img_rgb, cv2.COLOR_RGB2RGBA)
        img_rgba[:, :, 3] = mask2 * 255

        # Save
        cv2.imwrite(str(output_path), img_rgba)

        logger.info(f"Simple background removal complete: {output_path}")
        return str(output_path)
