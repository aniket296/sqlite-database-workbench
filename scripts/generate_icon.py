"""Programmatically generate the multi-resolution Windows application icon.

Draws a Deep Carbon-Graphite (#0F1117) rounded tile with an Electric Cyan (#06B6D4)
database cylinder and a Warm Coral (#FF6B6B) ER-node connector badge, then saves
multi-resolution sizes (16, 32, 48, 256) into assets/app_icon.ico.
"""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw


BG_COLOR = (15, 17, 23, 255)          # #0F1117 Deep Carbon-Graphite
SURFACE_COLOR = (23, 27, 36, 255)     # #171B24 Elevated Panel
BORDER_COLOR = (40, 48, 64, 255)      # #283040 Structural Border
CYAN = (6, 182, 212, 255)             # #06B6D4 Electric Cyan
CYAN_DARK = (14, 116, 144, 255)       # #0E7490 Cyan shading
CORAL = (255, 107, 107, 255)          # #FF6B6B Warm Coral
AMBER = (245, 158, 11, 255)           # #F59E0B Amber
LIGHT_TEXT = (248, 250, 252, 255)     # #F8FAFC Primary Text


def render_icon_master(size: int = 256) -> Image.Image:
    """Render a crisp master icon at the requested square resolution."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    pad = int(size * 0.06)
    radius = int(size * 0.20)
    border_w = max(2, int(size * 0.025))

    # Rounded carbon-graphite app tile
    draw.rounded_rectangle(
        [pad, pad, size - pad, size - pad],
        radius=radius,
        fill=BG_COLOR,
        outline=BORDER_COLOR,
        width=border_w,
    )

    # Database cylinder geometry (left-center)
    cyl_left = int(size * 0.18)
    cyl_right = int(size * 0.66)
    cyl_top = int(size * 0.22)
    cyl_bottom = int(size * 0.78)
    ellipse_h = int(size * 0.14)

    # Cylinder body fill
    draw.rectangle(
        [cyl_left, cyl_top + ellipse_h // 2, cyl_right, cyl_bottom - ellipse_h // 2],
        fill=SURFACE_COLOR,
    )
    # Bottom ellipse
    draw.ellipse(
        [cyl_left, cyl_bottom - ellipse_h, cyl_right, cyl_bottom],
        fill=SURFACE_COLOR,
        outline=CYAN,
        width=max(2, int(size * 0.032)),
    )
    # Side walls
    wall_w = max(2, int(size * 0.032))
    draw.line(
        [(cyl_left, cyl_top + ellipse_h // 2), (cyl_left, cyl_bottom - ellipse_h // 2)],
        fill=CYAN,
        width=wall_w,
    )
    draw.line(
        [(cyl_right, cyl_top + ellipse_h // 2), (cyl_right, cyl_bottom - ellipse_h // 2)],
        fill=CYAN,
        width=wall_w,
    )

    # Two horizontal data-tier arcs inside the cylinder
    for frac in (0.43, 0.60):
        y = int(size * frac)
        draw.arc(
            [cyl_left, y - ellipse_h // 2, cyl_right, y + ellipse_h // 2],
            start=0,
            end=180,
            fill=CYAN,
            width=max(2, int(size * 0.025)),
        )

    # Top cylinder cap (bright cyan highlight)
    draw.ellipse(
        [cyl_left, cyl_top, cyl_right, cyl_top + ellipse_h],
        fill=CYAN_DARK,
        outline=CYAN,
        width=max(2, int(size * 0.032)),
    )

    # ER-node badge & orthogonal FK connector (bottom-right)
    node_w = int(size * 0.24)
    node_h = int(size * 0.22)
    node_x1 = int(size * 0.64)
    node_y1 = int(size * 0.58)
    node_x2 = node_x1 + node_w
    node_y2 = node_y1 + node_h

    # Orthogonal FK connector from cylinder right edge to ER node top
    conn_x = (node_x1 + node_x2) // 2
    conn_y_start = int(size * 0.40)
    line_w = max(2, int(size * 0.028))
    draw.line(
        [(cyl_right + 2, conn_y_start), (conn_x, conn_y_start), (conn_x, node_y1 - 2)],
        fill=CORAL,
        width=line_w,
        joint="curve",
    )

    # Small coral junction dot at cylinder
    dot_r = max(2, int(size * 0.03))
    draw.ellipse(
        [cyl_right - dot_r, conn_y_start - dot_r, cyl_right + dot_r, conn_y_start + dot_r],
        fill=CORAL,
    )

    # ER entity mini-card
    card_r = max(2, int(size * 0.035))
    draw.rounded_rectangle(
        [node_x1, node_y1, node_x2, node_y2],
        radius=card_r,
        fill=SURFACE_COLOR,
        outline=CORAL,
        width=max(2, int(size * 0.025)),
    )
    # Mini header bar inside ER card
    header_h = int(node_h * 0.34)
    draw.rounded_rectangle(
        [node_x1 + 2, node_y1 + 2, node_x2 - 2, node_y1 + header_h],
        radius=max(1, card_r // 2),
        fill=CORAL,
    )
    # Tiny amber PK indicator + row line inside ER card
    pk_y = node_y1 + header_h + int(node_h * 0.22)
    draw.rectangle(
        [node_x1 + int(node_w * 0.16), pk_y, node_x1 + int(node_w * 0.42), pk_y + max(2, int(size * 0.025))],
        fill=AMBER,
    )
    row_y = pk_y + max(4, int(node_h * 0.24))
    draw.rectangle(
        [node_x1 + int(node_w * 0.16), row_y, node_x2 - int(node_w * 0.16), row_y + max(2, int(size * 0.022))],
        fill=LIGHT_TEXT,
    )

    return img


def generate_icon(output_path: Path) -> Path:
    """Generate multi-resolution .ico file at output_path."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    master = render_icon_master(256)
    sizes = [(16, 16), (32, 32), (48, 48), (256, 256)]
    master.save(output_path, format="ICO", sizes=sizes)
    return output_path


def main() -> None:
    project_root = Path(__file__).resolve().parent.parent
    icon_path = project_root / "assets" / "app_icon.ico"
    generate_icon(icon_path)
    print(f"Generated icon: {icon_path} ({icon_path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
