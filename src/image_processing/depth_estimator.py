"""Depth estimation using MiDaS or ZoeDepth."""

import torch
import numpy as np
from pathlib import Path
from PIL import Image
import cv2
from loguru import logger

from src.utils.config import Config


class DepthEstimator:
    """Estimates depth from single image for 3D reconstruction."""

    def __init__(self, config: Config):
        self.config = config
        self.model = None
        self.transform = None
        self.device = self._get_device()
        self._load_model()

    def _get_device(self) -> str:
        """Get compute device."""
        if self.config.device == "auto":
            return "cuda" if torch.cuda.is_available() else "cpu"
        return self.config.device

    def _load_model(self):
        """Load MiDaS depth estimation model."""
        logger.info("Loading MiDaS depth estimation model...")

        try:
            # Use Intel's MiDaS (lightweight, fast)
            self.model = torch.hub.load("intel-isl/MiDaS", "MiDaS_small")
            self.model.to(self.device)
            self.model.eval()

            # Load transforms
            midas_transforms = torch.hub.load("intel-isl/MiDaS", "transforms")
            self.transform = midas_transforms.small_transform

            logger.info("MiDaS model loaded")
        except Exception as e:
            logger.error(f"Failed to load MiDaS: {e}")
            raise RuntimeError("Could not load depth estimation model")

    def estimate_depth(self, image_path: str, output_path: Path) -> str:
        """Estimate depth map from image.

        Args:
            image_path: Input image path
            output_path: Output depth map path

        Returns:
            Path to depth map
        """
        logger.info(f"Estimating depth for: {image_path}")

        # Load image
        img = cv2.imread(image_path)
        img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)

        # Transform and predict
        input_batch = self.transform(img).to(self.device)

        with torch.no_grad():
            prediction = self.model(input_batch)
            prediction = torch.nn.functional.interpolate(
                prediction.unsqueeze(1),
                size=img.shape[:2],
                mode="bicubic",
                align_corners=False,
            ).squeeze()

        # Convert to numpy
        depth = prediction.cpu().numpy()

        # Normalize to 0-255
        depth = cv2.normalize(depth, None, 0, 255, cv2.NORM_MINMAX, dtype=cv2.CV_8U)

        # Save
        cv2.imwrite(str(output_path), depth)

        logger.info(f"Depth map saved: {output_path}")
        return str(output_path)

    def estimate_depth_simple(self, image_path: str, output_path: Path) -> str:
        """Simple depth estimation using edge detection as fallback."""
        import cv2

        logger.info(f"Using simple depth estimation for: {image_path}")

        img = cv2.imread(image_path)
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

        # Use gradient magnitude as proxy for depth variation
        sobelx = cv2.Sobel(gray, cv2.CV_64F, 1, 0, ksize=3)
        sobely = cv2.Sobel(gray, cv2.CV_64F, 0, 1, ksize=3)
        gradient = np.sqrt(sobelx**2 + sobely**2)

        # Normalize
        depth = cv2.normalize(gradient, None, 0, 255, cv2.NORM_MINMAX, dtype=cv2.CV_8U)

        # Invert (darker = closer)
        depth = 255 - depth

        # Gaussian blur for smoothness
        depth = cv2.GaussianBlur(depth, (15, 15), 0)

        cv2.imwrite(str(output_path), depth)

        logger.info(f"Simple depth map saved: {output_path}")
        return str(output_path)
