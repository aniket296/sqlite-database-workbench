"""Pure-Tkinter Interactive ER Schema Diagram Canvas with draggable entity cards and FK connectors."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable, Optional

from src.gui.styles import COLORS, FONTS
from src.models.db_models import DatabaseSchema, TableSchema


class SchemaCanvas(ttk.Frame):
    """Scrollable, zoomable ER diagram canvas rendering tables and orthogonal FK connectors."""

    BASE_CARD_W = 260.0
    BASE_HEADER_H = 32.0
    BASE_ROW_H = 22.0
    BASE_PAD_BOTTOM = 10.0
    MIN_ZOOM = 0.5
    MAX_ZOOM = 1.8

    def __init__(
        self,
        parent: tk.Widget,
        on_table_click: Optional[Callable[[str], None]] = None,
    ) -> None:
        super().__init__(parent, style="TFrame")
        self._on_table_click = on_table_click
        self._schema: Optional[DatabaseSchema] = None
        self._zoom: float = 1.0

        # Logical (unscaled) card top-left positions keyed by table name
        self._positions: dict[str, tuple[float, float]] = {}
        # Logical card bounding boxes (x1, y1, x2, y2) and column row Y centers
        self._card_bounds: dict[str, tuple[float, float, float, float]] = {}
        self._col_y_map: dict[tuple[str, str], float] = {}

        # Drag state
        self._drag_table: Optional[str] = None
        self._drag_start_canvas: tuple[float, float] = (0.0, 0.0)
        self._drag_orig_pos: tuple[float, float] = (0.0, 0.0)
        self._drag_moved: bool = False

        # Top control bar
        bar = ttk.Frame(self, style="Surface.TFrame", padding=(8, 6))
        bar.pack(side=tk.TOP, fill=tk.X)

        ttk.Button(bar, text="🔄 Auto-Layout", command=self.auto_layout).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(bar, text="🔍 Zoom In", command=self.zoom_in).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(bar, text="🔍 Zoom Out", command=self.zoom_out).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(bar, text="100% Reset", command=self.zoom_reset).pack(side=tk.LEFT, padx=(0, 10))

        self._zoom_label = ttk.Label(bar, text="100%", style="Section.TLabel")
        self._zoom_label.pack(side=tk.LEFT, padx=(0, 14))

        ttk.Label(
            bar,
            text="Drag table cards to rearrange • Click table header to browse data",
            style="SurfaceMuted.TLabel",
        ).pack(side=tk.LEFT)

        # Canvas + scrollbars
        canvas_wrap = ttk.Frame(self, style="TFrame")
        canvas_wrap.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        canvas_wrap.rowconfigure(0, weight=1)
        canvas_wrap.columnconfigure(0, weight=1)

        self.canvas = tk.Canvas(
            canvas_wrap,
            bg=COLORS["bg_canvas"],
            highlightthickness=0,
            bd=0,
        )
        v_scroll = ttk.Scrollbar(canvas_wrap, orient=tk.VERTICAL, command=self.canvas.yview)
        h_scroll = ttk.Scrollbar(canvas_wrap, orient=tk.HORIZONTAL, command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=v_scroll.set, xscrollcommand=h_scroll.set)

        self.canvas.grid(row=0, column=0, sticky="nsew")
        v_scroll.grid(row=0, column=1, sticky="ns")
        h_scroll.grid(row=1, column=0, sticky="ew")

        # Mouse & resize bindings
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<MouseWheel>", self._on_mousewheel)
        self.canvas.bind("<Configure>", self._on_configure)

        self._render_empty_state()

    @property
    def zoom(self) -> float:
        return self._zoom

    def set_schema(self, schema: Optional[DatabaseSchema]) -> None:
        """Load a new DatabaseSchema and render all entity cards and FK connectors."""
        self._schema = schema
        self._positions.clear()
        if schema is not None:
            for tbl in schema.tables:
                self._positions[tbl.name] = (tbl.layout_x, tbl.layout_y)
        self.redraw()

    def auto_layout(self) -> None:
        """Reset all table cards to deterministic non-overlapping grid positions."""
        if self._schema is None or not self._schema.tables:
            return
        cols_per_row = 3
        h_gap = 75.0
        v_gap = 55.0
        cur_y = 40.0
        tables = self._schema.tables
        for row_start in range(0, len(tables), cols_per_row):
            slice_tbls = tables[row_start : row_start + cols_per_row]
            max_h = 0.0
            for idx, tbl in enumerate(slice_tbls):
                x = 40.0 + idx * (self.BASE_CARD_W + h_gap)
                self._positions[tbl.name] = (x, cur_y)
                tbl.layout_x = x
                tbl.layout_y = cur_y
                card_h = self._logical_card_height(tbl)
                if card_h > max_h:
                    max_h = card_h
            cur_y += max_h + v_gap
        self.redraw()

    def zoom_in(self) -> None:
        self._zoom = min(self.MAX_ZOOM, round(self._zoom + 0.15, 2))
        self._zoom_label.configure(text=f"{int(round(self._zoom * 100))}%")
        self.redraw()

    def zoom_out(self) -> None:
        self._zoom = max(self.MIN_ZOOM, round(self._zoom - 0.15, 2))
        self._zoom_label.configure(text=f"{int(round(self._zoom * 100))}%")
        self.redraw()

    def zoom_reset(self) -> None:
        self._zoom = 1.0
        self._zoom_label.configure(text="100%")
        self.redraw()

    def _logical_card_height(self, table: TableSchema) -> float:
        row_count = max(1, len(table.columns))
        return self.BASE_HEADER_H + row_count * self.BASE_ROW_H + self.BASE_PAD_BOTTOM

    def _render_empty_state(self) -> None:
        self.canvas.delete("all")
        w = max(self.canvas.winfo_width(), 640)
        h = max(self.canvas.winfo_height(), 360)
        self.canvas.create_text(
            w // 2,
            h // 2 - 12,
            text="No Tables to Visualize",
            fill=COLORS["cyan"],
            font=FONTS["ui_lg"],
        )
        self.canvas.create_text(
            w // 2,
            h // 2 + 16,
            text="Open a SQLite database, click '✨ Seed Sample DB', or create a table in the Visual Designer.",
            fill=COLORS["text_muted"],
            font=FONTS["ui"],
        )
        self.canvas.configure(scrollregion=(0, 0, w, h))

    def redraw(self) -> None:
        """Render background grid, FK connectors, and all table entity cards."""
        self.canvas.delete("all")
        self._card_bounds.clear()
        self._col_y_map.clear()

        if self._schema is None or not self._schema.tables:
            self._render_empty_state()
            return

        z = self._zoom
        max_x = 800.0
        max_y = 500.0

        # Precompute logical bounds and column anchor Y coordinates
        for tbl in self._schema.tables:
            lx, ly = self._positions.get(tbl.name, (tbl.layout_x, tbl.layout_y))
            lw = self.BASE_CARD_W
            lh = self._logical_card_height(tbl)
            self._card_bounds[tbl.name] = (lx, ly, lx + lw, ly + lh)

            for idx, col in enumerate(tbl.columns):
                cy = ly + self.BASE_HEADER_H + (idx + 0.5) * self.BASE_ROW_H
                self._col_y_map[(tbl.name, col.name)] = cy

            max_x = max(max_x, (lx + lw + 120.0) * z)
            max_y = max(max_y, (ly + lh + 120.0) * z)

        # Draw subtle dot/line engineering grid
        grid_step = max(24, int(40 * z))
        grid_w = int(max_x)
        grid_h = int(max_y)
        for gx in range(0, grid_w, grid_step):
            self.canvas.create_line(gx, 0, gx, grid_h, fill="#151923", tags=("grid",))
        for gy in range(0, grid_h, grid_step):
            self.canvas.create_line(0, gy, grid_w, gy, fill="#151923", tags=("grid",))

        # Draw FK connectors underneath table cards
        self._draw_foreign_key_lines()

        # Draw table entity cards on top
        for tbl in self._schema.tables:
            self._draw_table_card(tbl)

        self.canvas.configure(scrollregion=(0, 0, max_x, max_y))

    def _draw_table_card(self, table: TableSchema) -> None:
        z = self._zoom
        lx1, ly1, lx2, ly2 = self._card_bounds[table.name]
        x1, y1, x2, y2 = lx1 * z, ly1 * z, lx2 * z, ly2 * z
        hdr_h = self.BASE_HEADER_H * z
        row_h = self.BASE_ROW_H * z
        tag = f"card::{table.name}"

        # Shadow offset
        self.canvas.create_rectangle(
            x1 + 3 * z,
            y1 + 4 * z,
            x2 + 3 * z,
            y2 + 4 * z,
            fill="#090B10",
            outline="",
            tags=(tag, "card_shadow"),
        )

        # Card body
        self.canvas.create_rectangle(
            x1,
            y1,
            x2,
            y2,
            fill=COLORS["bg_surface"],
            outline=COLORS["border"],
            width=max(1, int(1.5 * z)),
            tags=(tag, "card_body"),
        )

        # Cyan header bar
        self.canvas.create_rectangle(
            x1,
            y1,
            x2,
            y1 + hdr_h,
            fill=COLORS["cyan"],
            outline=COLORS["cyan"],
            tags=(tag, "card_header"),
        )

        hdr_font_size = max(7, int(round(9.5 * z)))
        row_font_size = max(6, int(round(8.5 * z)))
        badge_font_size = max(6, int(round(7.0 * z)))

        # Table name + row count in header
        self.canvas.create_text(
            x1 + 8 * z,
            y1 + hdr_h / 2,
            text=table.name,
            fill=COLORS["text_dark"],
            font=("Segoe UI", hdr_font_size, "bold"),
            anchor="w",
            tags=(tag, "card_header"),
        )
        self.canvas.create_text(
            x2 - 8 * z,
            y1 + hdr_h / 2,
            text=f"{table.row_count:,} rows",
            fill=COLORS["text_dark"],
            font=("Segoe UI", max(6, int(round(8 * z)))),
            anchor="e",
            tags=(tag, "card_header"),
        )

        # Column rows
        for idx, col in enumerate(table.columns):
            ry = y1 + hdr_h + idx * row_h
            cy = ry + row_h / 2

            if idx > 0:
                self.canvas.create_line(
                    x1 + 1,
                    ry,
                    x2 - 1,
                    ry,
                    fill="#202634",
                    tags=(tag,),
                )

            # Badges on left
            cursor_x = x1 + 6 * z
            badges: list[tuple[str, str, str]] = []
            if col.is_pk:
                badges.append(("PK", COLORS["amber"], COLORS["text_dark"]))
            if col.is_fk:
                badges.append(("FK", COLORS["coral"], COLORS["text_dark"]))
            if col.is_unique and not col.is_pk:
                badges.append(("UQ", COLORS["cyan_dark"], COLORS["text_primary"]))
            elif col.not_null and not col.is_pk and not col.is_fk:
                badges.append(("NN", COLORS["border"], COLORS["text_muted"]))

            for text_b, bg_b, fg_b in badges[:2]:
                bw = 22 * z
                bh = 13 * z
                self.canvas.create_rectangle(
                    cursor_x,
                    cy - bh / 2,
                    cursor_x + bw,
                    cy + bh / 2,
                    fill=bg_b,
                    outline="",
                    tags=(tag,),
                )
                self.canvas.create_text(
                    cursor_x + bw / 2,
                    cy,
                    text=text_b,
                    fill=fg_b,
                    font=("Consolas", badge_font_size, "bold"),
                    tags=(tag,),
                )
                cursor_x += bw + 4 * z

            # Column name
            col_name_display = col.name if len(col.name) <= 18 else col.name[:16] + "…"
            self.canvas.create_text(
                cursor_x + 2 * z,
                cy,
                text=col_name_display,
                fill=COLORS["text_primary"],
                font=("Consolas", row_font_size),
                anchor="w",
                tags=(tag,),
            )

            # Column type right-aligned
            type_display = (col.col_type or "ANY").upper()
            if len(type_display) > 9:
                type_display = type_display[:8] + "…"
            self.canvas.create_text(
                x2 - 8 * z,
                cy,
                text=type_display,
                fill=COLORS["text_muted"],
                font=("Consolas", max(6, int(round(7.5 * z)))),
                anchor="e",
                tags=(tag,),
            )

    def _draw_foreign_key_lines(self) -> None:
        if self._schema is None:
            return
        z = self._zoom
        line_w = max(1.5, 2.0 * z)

        for tbl in self._schema.tables:
            if tbl.name not in self._card_bounds:
                continue
            sx1, sy1, sx2, sy2 = self._card_bounds[tbl.name]

            for fk_idx, fk in enumerate(tbl.foreign_keys):
                if fk.to_table not in self._card_bounds:
                    continue
                tx1, ty1, tx2, ty2 = self._card_bounds[fk.to_table]

                from_y = self._col_y_map.get((tbl.name, fk.from_column), (sy1 + sy2) / 2)
                to_y = self._col_y_map.get((fk.to_table, fk.to_column), (ty1 + ty2) / 2)

                # Self-referencing FK loop
                if fk.to_table == tbl.name:
                    loop_x = sx2 + (24.0 + fk_idx * 10.0)
                    pts = [
                        sx2 * z, from_y * z,
                        loop_x * z, from_y * z,
                        loop_x * z, (sy1 + 14.0) * z,
                        sx2 * z, (sy1 + 14.0) * z,
                    ]
                    self.canvas.create_line(
                        *pts,
                        fill=COLORS["coral"],
                        width=line_w,
                        arrow=tk.LAST,
                        arrowshape=(8 * z, 10 * z, 4 * z),
                        tags=("fk_line",),
                    )
                    continue

                # Determine left/right exit and entry sides
                s_mid_x = (sx1 + sx2) / 2
                t_mid_x = (tx1 + tx2) / 2
                offset = 18.0 + (fk_idx % 4) * 8.0

                if s_mid_x <= t_mid_x:
                    start_x = sx2
                    end_x = tx1
                    if end_x - start_x >= 28.0:
                        mid_x = (start_x + end_x) / 2 + (fk_idx % 3 - 1) * 6.0
                    else:
                        mid_x = max(sx2, tx2) + offset
                        end_x = tx2
                else:
                    start_x = sx1
                    end_x = tx2
                    if start_x - end_x >= 28.0:
                        mid_x = (start_x + end_x) / 2 + (fk_idx % 3 - 1) * 6.0
                    else:
                        mid_x = min(sx1, tx1) - offset
                        end_x = tx1

                pts = [
                    start_x * z, from_y * z,
                    mid_x * z, from_y * z,
                    mid_x * z, to_y * z,
                    end_x * z, to_y * z,
                ]
                self.canvas.create_line(
                    *pts,
                    fill=COLORS["coral"],
                    width=line_w,
                    arrow=tk.LAST,
                    arrowshape=(8 * z, 10 * z, 4 * z),
                    tags=("fk_line",),
                )

                # Small origin junction dot
                r = 3.2 * z
                self.canvas.create_oval(
                    start_x * z - r,
                    from_y * z - r,
                    start_x * z + r,
                    from_y * z + r,
                    fill=COLORS["coral"],
                    outline="",
                    tags=("fk_line",),
                )

    def _find_table_at(self, canvas_x: float, canvas_y: float) -> Optional[str]:
        items = self.canvas.find_overlapping(canvas_x - 2, canvas_y - 2, canvas_x + 2, canvas_y + 2)
        for item_id in reversed(items):
            for tag in self.canvas.gettags(item_id):
                if tag.startswith("card::"):
                    return tag[len("card::") :]
        return None

    def _on_press(self, event: tk.Event) -> None:
        cx = self.canvas.canvasx(event.x)
        cy = self.canvas.canvasy(event.y)
        tbl_name = self._find_table_at(cx, cy)
        if tbl_name is None:
            self._drag_table = None
            return
        self._drag_table = tbl_name
        self._drag_start_canvas = (cx, cy)
        self._drag_orig_pos = self._positions.get(tbl_name, (40.0, 40.0))
        self._drag_moved = False

    def _on_drag(self, event: tk.Event) -> None:
        if self._drag_table is None:
            return
        cx = self.canvas.canvasx(event.x)
        cy = self.canvas.canvasy(event.y)
        dx = (cx - self._drag_start_canvas[0]) / self._zoom
        dy = (cy - self._drag_start_canvas[1]) / self._zoom
        if abs(dx) > 3.0 or abs(dy) > 3.0:
            self._drag_moved = True
        new_x = max(12.0, self._drag_orig_pos[0] + dx)
        new_y = max(12.0, self._drag_orig_pos[1] + dy)
        self._positions[self._drag_table] = (new_x, new_y)
        if self._schema is not None:
            for tbl in self._schema.tables:
                if tbl.name == self._drag_table:
                    tbl.layout_x = new_x
                    tbl.layout_y = new_y
                    break
        self.redraw()

    def _on_release(self, _event: tk.Event) -> None:
        clicked = self._drag_table
        moved = self._drag_moved
        self._drag_table = None
        self._drag_moved = False
        if clicked and not moved and self._on_table_click is not None:
            self._on_table_click(clicked)

    def _on_mousewheel(self, event: tk.Event) -> None:
        if event.delta:
            self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _on_configure(self, _event: tk.Event) -> None:
        if self._schema is None or not self._schema.tables:
            self._render_empty_state()
