"""3D and 2D animation engine for product ads."""

import numpy as np
import cv2
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
import math
from loguru import logger

from src.utils.config import Config


class Animator:
    """Creates animations from 3D meshes or 2D images."""

    def __init__(self, config: Config):
        self.config = config
        self.width = config.width
        self.height = config.height
        self.fps = config.fps
        self.duration = config.duration
        self.total_frames = config.fps * config.duration

    def animate(self, mesh_path: str, image_path: str, output_dir: Path) -> str:
        """Render 3D animation frames from mesh.

        Args:
            mesh_path: Path to .obj mesh file
            image_path: Original product image
            output_dir: Directory to save frames

        Returns:
            Path to frames directory
        """
        logger.info(f"Rendering 3D animation: {self.total_frames} frames")

        # Load mesh
        vertices, faces, colors = self._load_obj(mesh_path)

        # Load product image for texture
        product_img = cv2.imread(image_path, cv2.IMREAD_UNCHANGED)

        # Render each frame
        for frame_idx in range(self.total_frames):
            progress = frame_idx / self.total_frames

            # Calculate animation transforms
            transform = self._get_animation_transform(progress)

            # Render frame
            frame = self._render_frame(vertices, faces, colors, transform, product_img)

            # Save frame
            frame_path = output_dir / f"frame_{frame_idx:05d}.png"
            cv2.imwrite(str(frame_path), frame)

            if frame_idx % 30 == 0:
                logger.debug(f"Rendered frame {frame_idx}/{self.total_frames}")

        logger.info(f"Animation frames saved to: {output_dir}")
        return str(output_dir)

    def animate_2d(self, image_path: str, output_dir: Path) -> str:
        """Create 2D animation when 3D is not available.

        Uses scale, rotation, and parallax effects.
        """
        logger.info(f"Rendering 2D animation: {self.total_frames} frames")

        # Load image
        img = Image.open(image_path).convert("RGBA")

        # Create background
        bg = self._create_background()

        for frame_idx in range(self.total_frames):
            progress = frame_idx / self.total_frames

            # Calculate 2D animation parameters
            scale, rotation, offset_x, offset_y = self._get_2d_animation_params(progress)

            # Transform image
            transformed = self._transform_2d_image(img, scale, rotation, offset_x, offset_y)

            # Composite on background
            frame = bg.copy()
            frame.paste(transformed, (0, 0), transformed)

            # Add effects
            frame = self._add_effects(frame, progress)

            # Save
            frame_path = output_dir / f"frame_{frame_idx:05d}.png"
            frame.save(frame_path)

        logger.info(f"2D animation frames saved to: {output_dir}")
        return str(output_dir)

    def _load_obj(self, obj_path: str):
        """Load OBJ mesh file."""
        vertices = []
        faces = []
        colors = []

        with open(obj_path, 'r') as f:
            for line in f:
                line = line.strip()
                if line.startswith('v '):
                    parts = line.split()
                    x, y, z = float(parts[1]), float(parts[2]), float(parts[3])
                    vertices.append([x, y, z])

                    # Parse vertex colors if present
                    if len(parts) >= 7:
                        r, g, b = float(parts[4]), float(parts[5]), float(parts[6])
                        colors.append([r, g, b])
                    else:
                        colors.append([1.0, 1.0, 1.0])

                elif line.startswith('f '):
                    parts = line.split()
                    # Parse face indices (handle format like "f 1/1/1 2/2/2 3/3/3")
                    face = []
                    for part in parts[1:]:
                        idx = int(part.split('/')[0]) - 1
                        face.append(idx)
                    faces.append(face)

        return np.array(vertices), np.array(faces), np.array(colors)

    def _get_animation_transform(self, progress: float) -> dict:
        """Get transformation parameters for a given animation progress (0-1)."""
        anim_type = self.config.animation_type

        if anim_type == "rotate":
            angle_y = progress * 360
            angle_x = math.sin(progress * math.pi * 2) * 15
            return {
                "rotate_y": angle_y,
                "rotate_x": angle_x,
                "scale": 1.0,
                "translate_z": 0
            }

        elif anim_type == "zoom":
            scale = 0.8 + progress * 0.4  # 0.8 to 1.2
            return {
                "rotate_y": 0,
                "rotate_x": 0,
                "scale": scale,
                "translate_z": 0
            }

        elif anim_type == "rotate_zoom":
            angle_y = progress * 360
            scale = 0.8 + math.sin(progress * math.pi) * 0.4
            return {
                "rotate_y": angle_y,
                "rotate_x": math.sin(progress * math.pi * 2) * 10,
                "scale": scale,
                "translate_z": 0
            }

        elif anim_type == "pan":
            offset_x = math.sin(progress * math.pi * 2) * 0.3
            offset_y = math.cos(progress * math.pi * 2) * 0.1
            return {
                "rotate_y": 0,
                "rotate_x": 0,
                "scale": 1.0,
                "translate_x": offset_x,
                "translate_y": offset_y
            }

        elif anim_type == "orbit":
            angle_y = progress * 360
            angle_x = math.sin(progress * math.pi * 2) * 20
            translate_z = math.sin(progress * math.pi * 2) * 0.5
            return {
                "rotate_y": angle_y,
                "rotate_x": angle_x,
                "scale": 1.0,
                "translate_z": translate_z
            }

        elif anim_type == "float":
            offset_y = math.sin(progress * math.pi * 4) * 0.1
            rotate_y = progress * 30
            return {
                "rotate_y": rotate_y,
                "rotate_x": 0,
                "scale": 1.0,
                "translate_y": offset_y
            }

        else:
            return {"rotate_y": 0, "rotate_x": 0, "scale": 1.0, "translate_z": 0}

    def _get_2d_animation_params(self, progress: float):
        """Get 2D animation parameters."""
        anim_type = self.config.animation_type

        if anim_type == "rotate_zoom":
            scale = 0.9 + math.sin(progress * math.pi) * 0.2
            rotation = math.sin(progress * math.pi * 2) * 5
            offset_x = math.sin(progress * math.pi * 2) * 20
            offset_y = math.cos(progress * math.pi * 2) * 10
            return scale, rotation, offset_x, offset_y

        elif anim_type == "zoom":
            scale = 0.8 + progress * 0.4
            rotation = 0
            offset_x = 0
            offset_y = 0
            return scale, rotation, offset_x, offset_y

        else:
            scale = 1.0
            rotation = math.sin(progress * math.pi * 2) * 3
            offset_x = math.sin(progress * math.pi * 2) * 15
            offset_y = 0
            return scale, rotation, offset_x, offset_y

    def _render_frame(self, vertices, faces, colors, transform, product_img):
        """Render a single 3D frame."""
        # Create blank image
        frame = np.zeros((self.height, self.width, 3), dtype=np.uint8)

        # Fill background
        bg_color = self._hex_to_rgb(self.config.bg_color)
        frame[:] = bg_color[::-1]  # RGB to BGR

        # Apply transformations to vertices
        transformed_vertices = self._transform_vertices(vertices, transform)

        # Project to 2D
        projected = self._project_vertices(transformed_vertices)

        # Simple rendering: draw faces
        # Sort faces by depth (painter's algorithm)
        face_depths = []
        for face in faces:
            if len(face) >= 3:
                z_avg = np.mean([transformed_vertices[v][2] for v in face])
                face_depths.append((z_avg, face))

        face_depths.sort(reverse=True)  # Draw back to front

        for z_avg, face in face_depths:
            if len(face) >= 3:
                pts = []
                for v_idx in face[:3]:  # Use first 3 vertices (triangulate)
                    x, y = projected[v_idx]
                    # Map from [-1,1] to image coordinates
                    px = int((x + 1) * 0.5 * self.width)
                    py = int((1 - (y + 1) * 0.5) * self.height)
                    pts.append([px, py])

                pts = np.array(pts, np.int32)

                # Get face color (average of vertex colors)
                if len(colors) > 0:
                    color = np.mean([colors[v] for v in face[:3]], axis=0)
                    color = (color * 255).astype(np.uint8)
                else:
                    color = (200, 200, 200)

                # Simple lighting
                color = self._apply_lighting(color, z_avg)

                cv2.fillPoly(frame, [pts], color.tolist()[::-1])  # RGB to BGR

        # Overlay product image for texture detail
        if product_img is not None:
            frame = self._overlay_product(frame, product_img, transform)

        return frame

    def _transform_vertices(self, vertices, transform):
        """Apply transformations to vertices."""
        result = vertices.copy()

        # Rotation around Y axis
        if "rotate_y" in transform and transform["rotate_y"] != 0:
            angle = math.radians(transform["rotate_y"])
            cos_y, sin_y = math.cos(angle), math.sin(angle)
            x_new = result[:, 0] * cos_y - result[:, 2] * sin_y
            z_new = result[:, 0] * sin_y + result[:, 2] * cos_y
            result[:, 0] = x_new
            result[:, 2] = z_new

        # Rotation around X axis
        if "rotate_x" in transform and transform["rotate_x"] != 0:
            angle = math.radians(transform["rotate_x"])
            cos_x, sin_x = math.cos(angle), math.sin(angle)
            y_new = result[:, 1] * cos_x - result[:, 2] * sin_x
            z_new = result[:, 1] * sin_x + result[:, 2] * cos_x
            result[:, 1] = y_new
            result[:, 2] = z_new

        # Scale
        if "scale" in transform:
            result *= transform["scale"]

        # Translation
        if "translate_x" in transform:
            result[:, 0] += transform["translate_x"]
        if "translate_y" in transform:
            result[:, 1] += transform["translate_y"]
        if "translate_z" in transform:
            result[:, 2] += transform["translate_z"]

        return result

    def _project_vertices(self, vertices):
        """Simple perspective projection."""
        projected = []
        for v in vertices:
            x, y, z = v
            # Simple perspective
            fov = 1.0
            if z > -fov:
                factor = fov / (fov + z)
                px = x * factor
                py = y * factor
            else:
                px, py = x, y
            projected.append((px, py))
        return projected

    def _apply_lighting(self, color, depth):
        """Apply simple lighting based on depth."""
        # Ambient light
        ambient = 0.6
        # Depth attenuation
        attenuation = 1.0 - max(0, min(1, (depth + 1) * 0.3))

        lit_color = color * (ambient + attenuation * 0.4)
        return np.clip(lit_color, 0, 255).astype(np.uint8)

    def _overlay_product(self, frame, product_img, transform):
        """Overlay original product image for detail."""
        # Scale and position product image
        h, w = frame.shape[:2]

        scale = transform.get("scale", 1.0) * 0.6
        new_w = int(w * scale)
        new_h = int(new_w * product_img.shape[0] / product_img.shape[1])

        resized = cv2.resize(product_img, (new_w, new_h))

        # Center position
        x = (w - new_w) // 2
        y = (h - new_h) // 2

        # Overlay with alpha blending
        if resized.shape[2] == 4:
            alpha = resized[:, :, 3:4].astype(float) / 255.0
            rgb = resized[:, :, :3]

            roi = frame[y:y+new_h, x:x+new_w]
            blended = (rgb * alpha + roi * (1 - alpha)).astype(np.uint8)
            frame[y:y+new_h, x:x+new_w] = blended
        else:
            frame[y:y+new_h, x:x+new_w] = resized

        return frame

    def _create_background(self):
        """Create background image."""
        if self.config.bg_gradient:
            return self._create_gradient_background()
        else:
            color = self._hex_to_rgb(self.config.bg_color)
            return Image.new('RGBA', (self.width, self.height), color + (255,))

    def _create_gradient_background(self):
        """Create gradient background."""
        base = Image.new('RGBA', (self.width, self.height), (0, 0, 0, 255))
        draw = ImageDraw.Draw(base)

        # Simple vertical gradient
        color1 = self._hex_to_rgb(self.config.bg_color)
        color2 = (color1[0] // 2, color1[1] // 2, color1[2] // 2)

        for y in range(self.height):
            ratio = y / self.height
            r = int(color1[0] * (1 - ratio) + color2[0] * ratio)
            g = int(color1[1] * (1 - ratio) + color2[1] * ratio)
            b = int(color1[2] * (1 - ratio) + color2[2] * ratio)
            draw.line([(0, y), (self.width, y)], fill=(r, g, b, 255))

        return base

    def _transform_2d_image(self, img, scale, rotation, offset_x, offset_y):
        """Apply 2D transformations to image."""
        # Scale
        w, h = img.size
        new_w = int(w * scale)
        new_h = int(h * scale)
        scaled = img.resize((new_w, new_h), Image.Resampling.LANCZOS)

        # Rotate
        rotated = scaled.rotate(rotation, expand=True, resample=Image.Resampling.BICUBIC)

        # Create canvas and paste
        canvas = Image.new('RGBA', (self.width, self.height), (0, 0, 0, 0))

        # Center with offset
        paste_x = (self.width - rotated.width) // 2 + int(offset_x)
        paste_y = (self.height - rotated.height) // 2 + int(offset_y)

        canvas.paste(rotated, (paste_x, paste_y), rotated)

        return canvas

    def _add_effects(self, frame, progress):
        """Add visual effects to frame."""
        # Add subtle vignette
        draw = ImageDraw.Draw(frame)

        # Style-specific effects
        if self.config.style == "cinematic":
            # Add letterbox bars
            bar_height = int(self.height * 0.08)
            draw.rectangle([0, 0, self.width, bar_height], fill=(0, 0, 0, 200))
            draw.rectangle([0, self.height - bar_height, self.width, self.height], fill=(0, 0, 0, 200))

        elif self.config.style == "tech":
            # Add scanlines
            for y in range(0, self.height, 4):
                draw.line([(0, y), (self.width, y)], fill=(0, 0, 0, 30))

        return frame

    def _hex_to_rgb(self, hex_color):
        """Convert hex color to RGB tuple."""
        hex_color = hex_color.lstrip('#')
        return tuple(int(hex_color[i:i+2], 16) for i in (0, 2, 4))
