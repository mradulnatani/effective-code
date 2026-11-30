"""Pure-Python TrueColor 3D terminal rendering engine with Z-buffering and half-block subpixels."""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Optional


RGB = tuple[int, int, int]


@dataclass(frozen=True)
class Vec3:
    x: float
    y: float
    z: float

    def __add__(self, other: Vec3) -> Vec3:
        return Vec3(self.x + other.x, self.y + other.y, self.z + other.z)

    def __sub__(self, other: Vec3) -> Vec3:
        return Vec3(self.x - other.x, self.y - other.y, self.z - other.z)

    def __mul__(self, scalar: float) -> Vec3:
        return Vec3(self.x * scalar, self.y * scalar, self.z * scalar)

    def dot(self, other: Vec3) -> float:
        return self.x * other.x + self.y * other.y + self.z * other.z

    def cross(self, other: Vec3) -> Vec3:
        return Vec3(
            self.y * other.z - self.z * other.y,
            self.z * other.x - self.x * other.z,
            self.x * other.y - self.y * other.x,
        )

    def normalized(self) -> Vec3:
        mag = math.sqrt(self.x * self.x + self.y * self.y + self.z * self.z)
        if mag < 1e-9:
            return Vec3(0.0, 1.0, 0.0)
        return Vec3(self.x / mag, self.y / mag, self.z / mag)


@dataclass
class Camera:
    yaw: float = 0.52
    pitch: float = 0.44
    zoom: float = 1.0
    distance: float = 14.0
    fov: float = 1.15
    mode: str = "perspective"  # "perspective" or "isometric"
    target: Vec3 = field(default_factory=lambda: Vec3(0.0, 0.8, 0.0))

    def reset(self) -> None:
        self.yaw = 0.52
        self.pitch = 0.44
        self.zoom = 1.0
        self.target = Vec3(0.0, 0.8, 0.0)


@dataclass
class Box3D:
    """Axis-aligned 3D box/cube/pillar/slab to be rendered with face shading."""

    center: Vec3
    size: Vec3  # full (width_x, height_y, depth_z)
    color: RGB
    alpha: float = 1.0
    label: str = ""
    label_color: RGB = (245, 248, 255)
    label_offset_y: float = 0.0
    edge_highlight: Optional[RGB] = None


@dataclass
class Line3D:
    start: Vec3
    end: Vec3
    color: RGB
    dashed: bool = False
    arrow: bool = False
    label: str = ""


@dataclass
class Label3D:
    pos: Vec3
    text: str
    fg: RGB = (255, 255, 255)
    bg: Optional[RGB] = (20, 24, 34)


@dataclass
class Scene3D:
    boxes: list[Box3D] = field(default_factory=list)
    lines: list[Line3D] = field(default_factory=list)
    labels: list[Label3D] = field(default_factory=list)
    grid_y: float = 0.0
    grid_extent: int = 6
    show_grid: bool = True
    bg_color: RGB = (14, 17, 25)


def _clamp_byte(val: float) -> int:
    if val < 0:
        return 0
    if val > 255:
        return 255
    return int(val)


def _shade_color(base: RGB, factor: float) -> RGB:
    return (
        _clamp_byte(base[0] * factor),
        _clamp_byte(base[1] * factor),
        _clamp_byte(base[2] * factor),
    )


def _blend_color(src: RGB, dst: RGB, alpha: float) -> RGB:
    inv = 1.0 - alpha
    return (
        _clamp_byte(src[0] * alpha + dst[0] * inv),
        _clamp_byte(src[1] * alpha + dst[1] * inv),
        _clamp_byte(src[2] * alpha + dst[2] * inv),
    )


class Renderer3D:
    """Half-block TrueColor 3D rasterizer with Z-buffer and crisp text label overlay."""

    LIGHT_DIR = Vec3(0.45, 0.82, 0.35).normalized()

    def __init__(self, cols: int, rows: int) -> None:
        self.cols = max(20, cols)
        self.rows = max(8, rows)
        self.px_w = self.cols
        self.px_h = self.rows * 2
        self._aspect = 0.52  # terminal chars are ~2x taller than wide; half-blocks restore ~1:1

    def resize(self, cols: int, rows: int) -> None:
        self.cols = max(20, cols)
        self.rows = max(8, rows)
        self.px_w = self.cols
        self.px_h = self.rows * 2

    def _to_camera_space(self, p: Vec3, cam: Camera) -> Vec3:
        dx = p.x - cam.target.x
        dy = p.y - cam.target.y
        dz = p.z - cam.target.z

        cy, sy = math.cos(cam.yaw), math.sin(cam.yaw)
        cp, sp = math.cos(cam.pitch), math.sin(cam.pitch)

        # Rotate around Y (yaw)
        x1 = dx * cy - dz * sy
        z1 = dx * sy + dz * cy
        y1 = dy

        # Rotate around X (pitch)
        y2 = y1 * cp - z1 * sp
        z2 = y1 * sp + z1 * cp

        return Vec3(x1, y2, z2 + cam.distance)

    def _project_cam(self, c: Vec3, cam: Camera) -> Optional[tuple[float, float, float]]:
        if cam.mode == "perspective":
            if c.z <= 0.35:
                return None
            scale = (min(self.px_w, self.px_h) * 0.55 * cam.zoom) / (c.z * math.tan(cam.fov * 0.5))
        else:
            scale = min(self.px_w, self.px_h) * 0.072 * cam.zoom

        sx = self.px_w * 0.5 + c.x * scale
        sy = self.px_h * 0.52 - c.y * scale
        return sx, sy, c.z

    def project(self, p: Vec3, cam: Camera) -> Optional[tuple[float, float, float]]:
        c = self._to_camera_space(p, cam)
        return self._project_cam(c, cam)

    def render(self, scene: Scene3D, cam: Camera) -> list[str]:
        """Render a Scene3D from Camera into a list of ANSI TrueColor terminal lines."""
        w, h = self.px_w, self.px_h
        bg = scene.bg_color
        color_buf: list[list[RGB]] = [[bg] * w for _ in range(h)]
        z_buf: list[list[float]] = [[1e9] * w for _ in range(h)]

        # 1. Floor spatial reference grid
        if scene.show_grid:
            ext = scene.grid_extent
            gy = scene.grid_y
            grid_minor = (36, 44, 62)
            grid_major = (56, 70, 98)
            for i in range(-ext, ext + 1):
                col = grid_major if i == 0 else grid_minor
                self._draw_line_3d(Vec3(i, gy, -ext), Vec3(i, gy, ext), col, cam, color_buf, z_buf, dashed=(i != 0))
                self._draw_line_3d(Vec3(-ext, gy, i), Vec3(ext, gy, i), col, cam, color_buf, z_buf, dashed=(i != 0))

        # 2. Opaque 3D boxes
        opaque_boxes = [b for b in scene.boxes if b.alpha >= 0.99]
        transparent_boxes = [b for b in scene.boxes if b.alpha < 0.99]

        for box in opaque_boxes:
            self._draw_box(box, cam, color_buf, z_buf, opaque=True)

        # 3. 3D lines / edges / arrows
        for line in scene.lines:
            self._draw_line_3d(
                line.start,
                line.end,
                line.color,
                cam,
                color_buf,
                z_buf,
                dashed=line.dashed,
                arrow=line.arrow,
            )

        # 4. Translucent boxes sorted back-to-front
        if transparent_boxes:
            transparent_boxes.sort(key=lambda b: self._to_camera_space(b.center, cam).z, reverse=True)
            for box in transparent_boxes:
                self._draw_box(box, cam, color_buf, z_buf, opaque=False)

        # 5. Collect projected labels onto character grid
        char_overlay: dict[tuple[int, int], tuple[str, RGB, Optional[RGB]]] = {}
        for box in scene.boxes:
            if box.label:
                anchor = Vec3(
                    box.center.x,
                    box.center.y + box.size.y * 0.5 + 0.25 + box.label_offset_y,
                    box.center.z,
                )
                self._place_label(anchor, box.label, box.label_color, (18, 22, 32), cam, char_overlay)

        for line in scene.lines:
            if line.label:
                mid = (line.start + line.end) * 0.5
                self._place_label(mid, line.label, line.color, (18, 22, 32), cam, char_overlay)

        for lbl in scene.labels:
            self._place_label(lbl.pos, lbl.text, lbl.fg, lbl.bg, cam, char_overlay)

        # 6. Encode half-blocks + text overlay into ANSI lines
        lines_out: list[str] = []
        for row in range(self.rows):
            top_y = row * 2
            bot_y = top_y + 1
            parts: list[str] = []
            col = 0
            while col < self.cols:
                overlay = char_overlay.get((col, row))
                if overlay is not None:
                    text, fg, obg = overlay
                    if not text:
                        col += 1
                        continue
                    visible = text[: max(0, self.cols - col)]
                    if obg is not None:
                        parts.append(
                            f"\x1b[38;2;{fg[0]};{fg[1]};{fg[2]};48;2;{obg[0]};{obg[1]};{obg[2]}m{visible}"
                        )
                    else:
                        for idx, ch in enumerate(visible):
                            bg_pix = color_buf[top_y][col + idx]
                            parts.append(
                                f"\x1b[38;2;{fg[0]};{fg[1]};{fg[2]};48;2;{bg_pix[0]};{bg_pix[1]};{bg_pix[2]}m{ch}"
                            )
                    col += len(visible)
                    continue

                top_rgb = color_buf[top_y][col]
                bot_rgb = color_buf[bot_y][col] if bot_y < h else bg
                if top_rgb == bot_rgb:
                    parts.append(f"\x1b[48;2;{top_rgb[0]};{top_rgb[1]};{top_rgb[2]}m ")
                else:
                    parts.append(
                        f"\x1b[38;2;{top_rgb[0]};{top_rgb[1]};{top_rgb[2]};"
                        f"48;2;{bot_rgb[0]};{bot_rgb[1]};{bot_rgb[2]}m\u2580"
                    )
                col += 1
            parts.append("\x1b[0m")
            lines_out.append("".join(parts))

        return lines_out

    def _place_label(
        self,
        pos: Vec3,
        text: str,
        fg: RGB,
        bg: Optional[RGB],
        cam: Camera,
        overlay: dict[tuple[int, int], tuple[str, RGB, Optional[RGB]]],
    ) -> None:
        proj = self.project(pos, cam)
        if proj is None:
            return
        sx, sy, _ = proj
        row = int(round(sy / 2.0))
        start_col = int(round(sx - len(text) * 0.5))
        if row < 0 or row >= self.rows:
            return
        if start_col < 0:
            start_col = 0
        if start_col + len(text) > self.cols:
            start_col = max(0, self.cols - len(text))
        # Avoid overlapping existing labels on the exact same row
        for c in range(start_col, min(self.cols, start_col + len(text))):
            if (c, row) in overlay:
                return
        overlay[(start_col, row)] = (text, fg, bg)
        # Reserve occupied cells so later labels don't collide
        for c in range(start_col + 1, min(self.cols, start_col + len(text))):
            overlay.setdefault((c, row), ("", fg, bg))

    def _draw_box(
        self,
        box: Box3D,
        cam: Camera,
        color_buf: list[list[RGB]],
        z_buf: list[list[float]],
        *,
        opaque: bool,
    ) -> None:
        hx, hy, hz = box.size.x * 0.5, box.size.y * 0.5, box.size.z * 0.5
        cx, cy, cz = box.center.x, box.center.y, box.center.z

        verts = [
            Vec3(cx - hx, cy - hy, cz - hz),  # 0
            Vec3(cx + hx, cy - hy, cz - hz),  # 1
            Vec3(cx + hx, cy + hy, cz - hz),  # 2
            Vec3(cx - hx, cy + hy, cz - hz),  # 3
            Vec3(cx - hx, cy - hy, cz + hz),  # 4
            Vec3(cx + hx, cy - hy, cz + hz),  # 5
            Vec3(cx + hx, cy + hy, cz + hz),  # 6
            Vec3(cx - hx, cy + hy, cz + hz),  # 7
        ]

        cam_verts = [self._to_camera_space(v, cam) for v in verts]
        proj_verts = [self._project_cam(cv, cam) for cv in cam_verts]
        if any(p is None for p in proj_verts):
            return

        # 6 faces with outward normals (CCW winding from outside)
        faces = [
            ((3, 2, 6, 7), Vec3(0, 1, 0), 1.08),   # top (+Y)
            ((0, 4, 5, 1), Vec3(0, -1, 0), 0.50),  # bottom (-Y)
            ((4, 7, 6, 5), Vec3(0, 0, 1), 0.88),   # front (+Z)
            ((0, 1, 2, 3), Vec3(0, 0, -1), 0.72),  # back (-Z)
            ((1, 5, 6, 2), Vec3(1, 0, 0), 0.94),   # right (+X)
            ((0, 3, 7, 4), Vec3(-1, 0, 0), 0.68),  # left (-X)
        ]

        for (i0, i1, i2, i3), normal, base_bias in faces:
            # Back-face culling in camera space
            cv0, cv1, cv2 = cam_verts[i0], cam_verts[i1], cam_verts[i2]
            e1 = cv1 - cv0
            e2 = cv2 - cv0
            # In camera space +Z goes away from viewer; check view vector against face normal
            fn = e1.cross(e2)
            # Test orientation in screen space using projected 2D signed area
            p0, p1, p2, p3 = proj_verts[i0], proj_verts[i1], proj_verts[i2], proj_verts[i3]
            assert p0 and p1 and p2 and p3
            area2d = (p1[0] - p0[0]) * (p2[1] - p0[1]) - (p1[1] - p0[1]) * (p2[0] - p0[0])
            if opaque and area2d >= 0:
                continue

            lit = max(0.35, 0.55 + 0.45 * normal.dot(self.LIGHT_DIR)) * base_bias
            face_rgb = _shade_color(box.color, lit)

            self._fill_tri(p0, p1, p2, face_rgb, box.alpha, color_buf, z_buf, opaque=opaque)
            self._fill_tri(p0, p2, p3, face_rgb, box.alpha, color_buf, z_buf, opaque=opaque)

        if box.edge_highlight is not None:
            edges = (
                (0, 1), (1, 2), (2, 3), (3, 0),
                (4, 5), (5, 6), (6, 7), (7, 4),
                (0, 4), (1, 5), (2, 6), (3, 7),
            )
            for a, b in edges:
                self._draw_line_3d(
                    verts[a],
                    verts[b],
                    box.edge_highlight,
                    cam,
                    color_buf,
                    z_buf,
                    z_bias=-0.04,
                )

    def _fill_tri(
        self,
        p0: tuple[float, float, float],
        p1: tuple[float, float, float],
        p2: tuple[float, float, float],
        color: RGB,
        alpha: float,
        color_buf: list[list[RGB]],
        z_buf: list[list[float]],
        *,
        opaque: bool,
    ) -> None:
        x0, y0, z0 = p0
        x1, y1, z1 = p1
        x2, y2, z2 = p2

        denom = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        if abs(denom) < 1e-6:
            return
        inv_denom = 1.0 / denom

        min_x = max(0, int(math.floor(min(x0, x1, x2))))
        max_x = min(self.px_w - 1, int(math.ceil(max(x0, x1, x2))))
        min_y = max(0, int(math.floor(min(y0, y1, y2))))
        max_y = min(self.px_h - 1, int(math.ceil(max(y0, y1, y2))))

        for py in range(min_y, max_y + 1):
            cy = py + 0.5
            row_c = color_buf[py]
            row_z = z_buf[py]
            for px in range(min_x, max_x + 1):
                cx = px + 0.5
                w0 = ((y1 - y2) * (cx - x2) + (x2 - x1) * (cy - y2)) * inv_denom
                w1 = ((y2 - y0) * (cx - x2) + (x0 - x2) * (cy - y2)) * inv_denom
                w2 = 1.0 - w0 - w1
                if w0 >= -1e-4 and w1 >= -1e-4 and w2 >= -1e-4:
                    z = w0 * z0 + w1 * z1 + w2 * z2
                    if z < row_z[px]:
                        if opaque:
                            row_z[px] = z
                            row_c[px] = color
                        else:
                            row_c[px] = _blend_color(color, row_c[px], alpha)

    def _draw_line_3d(
        self,
        a: Vec3,
        b: Vec3,
        color: RGB,
        cam: Camera,
        color_buf: list[list[RGB]],
        z_buf: list[list[float]],
        *,
        dashed: bool = False,
        arrow: bool = False,
        z_bias: float = -0.02,
    ) -> None:
        pa = self.project(a, cam)
        pb = self.project(b, cam)
        if pa is None or pb is None:
            return
        x0, y0, z0 = pa
        x1, y1, z1 = pb

        dx = x1 - x0
        dy = y1 - y0
        steps = int(max(abs(dx), abs(dy))) + 1
        if steps <= 0:
            return
        steps = min(steps, 400)

        for i in range(steps + 1):
            if dashed and (i // 2) % 2 == 1:
                continue
            t = i / steps
            px = int(round(x0 + dx * t))
            py = int(round(y0 + dy * t))
            if 0 <= px < self.px_w and 0 <= py < self.px_h:
                pz = z0 + (z1 - z0) * t + z_bias
                if pz <= z_buf[py][px]:
                    z_buf[py][px] = pz
                    color_buf[py][px] = color

        if arrow and steps >= 3:
            length = math.hypot(dx, dy)
            if length > 2.0:
                ux, uy = dx / length, dy / length
                px_perp, py_perp = -uy, ux
                tip_x, tip_y = x1, y1
                for side in (-1.0, 1.0):
                    wx = tip_x - ux * 2.5 + px_perp * side * 1.4
                    wy = tip_y - uy * 2.5 + py_perp * side * 1.4
                    for k in range(4):
                        kt = k / 3.0
                        ax = int(round(tip_x + (wx - tip_x) * kt))
                        ay = int(round(tip_y + (wy - tip_y) * kt))
                        if 0 <= ax < self.px_w and 0 <= ay < self.px_h:
                            if z1 + z_bias <= z_buf[ay][ax]:
                                z_buf[ay][ax] = z1 + z_bias
                                color_buf[ay][ax] = color
