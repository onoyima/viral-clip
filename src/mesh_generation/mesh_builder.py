"""3D mesh generation from image + depth map."""

import numpy as np
import cv2
from pathlib import Path
from PIL import Image
from loguru import logger

from src.utils.config import Config


class MeshBuilder:
    """Builds 3D mesh from image and depth map."""

    def __init__(self, config: Config):
        self.config = config

    def build_mesh(self, image_path: str, depth_path: str, output_path: Path) -> str:
        """Build 3D mesh from image and depth map.

        Creates a point cloud and triangulates it into a mesh.

        Args:
            image_path: Transparent product image
            depth_path: Depth map
            output_path: Output .obj file path

        Returns:
            Path to generated mesh
        """
        logger.info(f"Building 3D mesh from: {image_path} + {depth_path}")

        # Load images
        img = cv2.imread(image_path, cv2.IMREAD_UNCHANGED)
        depth = cv2.imread(depth_path, cv2.IMREAD_GRAYSCALE)

        if img is None or depth is None:
            raise ValueError("Could not load image or depth map")

        # Resize depth to match image if needed
        if img.shape[:2] != depth.shape[:2]:
            depth = cv2.resize(depth, (img.shape[1], img.shape[0]))

        # Extract alpha mask
        if img.shape[2] == 4:
            alpha = img[:, :, 3]
            rgb = img[:, :, :3]
        else:
            alpha = np.ones(img.shape[:2], dtype=np.uint8) * 255
            rgb = img

        # Generate point cloud
        vertices, colors, faces = self._generate_mesh(rgb, depth, alpha)

        # Save as OBJ
        self._save_obj(output_path, vertices, colors, faces)

        logger.info(f"Mesh saved: {output_path} ({len(vertices)} vertices, {len(faces)} faces)")
        return str(output_path)

    def _generate_mesh(self, rgb: np.ndarray, depth: np.ndarray, 
                       alpha: np.ndarray, subsample: int = 2):
        """Generate mesh from image data.

        Args:
            rgb: RGB image
            depth: Depth map
            alpha: Alpha mask
            subsample: Subsample factor for performance

        Returns:
            vertices, colors, faces
        """
        h, w = depth.shape

        # Subsample for performance
        if subsample > 1:
            rgb = rgb[::subsample, ::subsample]
            depth = depth[::subsample, ::subsample]
            alpha = alpha[::subsample, ::subsample]
            h, w = depth.shape

        # Create vertex grid
        vertices = []
        colors = []
        vertex_map = np.full((h, w), -1, dtype=np.int32)

        # Depth scaling
        depth_scale = 2.0  # Adjust for depth intensity
        depth_normalized = depth.astype(np.float32) / 255.0

        for y in range(h):
            for x in range(w):
                if alpha[y, x] > 128:  # Only use foreground pixels
                    # Normalize coordinates to [-1, 1]
                    nx = (x / w) * 2 - 1
                    ny = (y / h) * 2 - 1
                    nz = depth_normalized[y, x] * depth_scale

                    vertices.append([nx, ny, nz])

                    # Color (BGR to RGB)
                    b, g, r = rgb[y, x]
                    colors.append([r / 255.0, g / 255.0, b / 255.0])

                    vertex_map[y, x] = len(vertices) - 1

        vertices = np.array(vertices)
        colors = np.array(colors)

        # Generate faces by triangulating grid
        faces = []
        for y in range(h - 1):
            for x in range(w - 1):
                v0 = vertex_map[y, x]
                v1 = vertex_map[y, x + 1]
                v2 = vertex_map[y + 1, x]
                v3 = vertex_map[y + 1, x + 1]

                # Create two triangles if all vertices exist
                if v0 >= 0 and v1 >= 0 and v2 >= 0:
                    faces.append([v0, v1, v2])
                if v1 >= 0 and v2 >= 0 and v3 >= 0:
                    faces.append([v1, v3, v2])

        faces = np.array(faces)

        return vertices, colors, faces

    def _save_obj(self, path: Path, vertices: np.ndarray, 
                  colors: np.ndarray, faces: np.ndarray):
        """Save mesh as Wavefront OBJ file."""
        with open(path, 'w') as f:
            f.write("# Product 3D Mesh\n")
            f.write(f"# Vertices: {len(vertices)}\n")
            f.write(f"# Faces: {len(faces)}\n\n")

            # Write vertices with colors
            for v, c in zip(vertices, colors):
                f.write(f"v {v[0]:.6f} {v[1]:.6f} {v[2]:.6f} {c[0]:.6f} {c[1]:.6f} {c[2]:.6f}\n")

            # Write faces (OBJ uses 1-based indexing)
            for face in faces:
                f.write(f"f {face[0]+1} {face[1]+1} {face[2]+1}\n")

    def build_mesh_trimesh(self, image_path: str, depth_path: str, output_path: Path) -> str:
        """Alternative mesh generation using trimesh library."""
        try:
            import trimesh
        except ImportError:
            logger.warning("trimesh not available, using built-in generator")
            return self.build_mesh(image_path, depth_path, output_path)

        logger.info(f"Building mesh with trimesh: {image_path}")

        img = cv2.imread(image_path, cv2.IMREAD_UNCHANGED)
        depth = cv2.imread(depth_path, cv2.IMREAD_GRAYSCALE)

        if img.shape[:2] != depth.shape[:2]:
            depth = cv2.resize(depth, (img.shape[1], img.shape[0]))

        h, w = depth.shape

        # Create point cloud
        points = []
        colors = []

        depth_norm = depth.astype(np.float32) / 255.0

        for y in range(0, h, 2):
            for x in range(0, w, 2):
                if img.shape[2] == 4 and img[y, x, 3] < 128:
                    continue

                nx = (x / w) * 2 - 1
                ny = (y / h) * 2 - 1
                nz = depth_norm[y, x] * 2.0

                points.append([nx, ny, nz])

                b, g, r = img[y, x, :3]
                colors.append([r / 255.0, g / 255.0, b / 255.0])

        points = np.array(points)
        colors = np.array(colors)

        # Create mesh from point cloud
        cloud = trimesh.points.PointCloud(points, colors=colors)

        # Convex hull as simple mesh
        if len(points) > 3:
            mesh = trimesh.convex.convex_hull(cloud)
            mesh.export(str(output_path))
        else:
            # Fallback to built-in
            return self.build_mesh(image_path, depth_path, output_path)

        logger.info(f"Trimesh mesh saved: {output_path}")
        return str(output_path)
