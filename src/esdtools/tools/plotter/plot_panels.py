"""
plot_panels.py

The Plot page as a panel of the Multi-panel page, and Projection Studio
and Colormap Studio opened from it.
"""
from __future__ import annotations

import copy
from typing import Any, Dict, Optional

from PySide6.QtCore import Qt

from esdtools.render import map_render
from esdtools.ui import studio as studio_ui


class PanelPart:
    """PlotPage as a Multi-panel page's panel; the Studios."""

    # -- the Multi-panel page: this plot as a panel --------------------------------------
    def panel_snapshot(self) -> Optional[Dict[str, Any]]:
        """This plot as a panel (render/composer.py): the layers (as a .pstudio
        keeps them), the map, the figure options as a saved figure gets them
        (the step's date filled into {date}), the color ranges and arrow
        scales held, the size on screen (the panel is drawn as here, then
        scaled to its place: text and gaps keep their look), and a small
        picture. None when there is nothing to draw."""
        if self.map_panel is None or not self._data:
            return None
        from esdtools.render import composer
        shown = self._shown()
        top = shown[0] if shown else self._data[0]
        name = top.label or top.name
        if top.when:
            name += f" · {top.when}"
        w_in, h_in = self.screen_figure_in()
        return composer.make_panel(
            name, copy.deepcopy(self._layers), self.map_panel.state(), self._save_options(),
            held=self.held_ranges(), held_vectors=self.held_vectors(),
            aspect=h_in / max(w_in, 1e-6), thumb=self._thumbnail_png(),
            screen_in=(w_in, h_in))

    def set_panel_editing(self, label: str = "", series_count: int = 0) -> None:
        """Show "⟳ Update panel (b)" while the panel `label` of the
        multi-panel figure is open here ("": none); with `series_count`,
        the template of a series of that many members is open here instead:
        "⟳ Update all (12)" rebuilds every member from it."""
        btn = getattr(self, "update_panel_btn", None)
        if btn is None:
            return
        if series_count and label:
            btn.setText(f"⟳ Update all ({int(series_count)})")
            btn.setToolTip(f"Make every member of the series {label} again from this plot "
                           "(its colors, titles, map...), each in its place in the "
                           "multi-panel figure; a member changed on its own stays as it is")
            self.stop_editing_btn.setToolTip("Stop editing the series' template (the "
                                             "multi-panel figure keeps it as it was)")
        else:
            btn.setText(f"⟳ Update panel {label}".rstrip())
            btn.setToolTip("Put this plot back in the multi-panel figure in place of the "
                           "panel it was opened from: same place, same letter")
            self.stop_editing_btn.setToolTip("Stop editing that panel (the multi-panel "
                                             "figure keeps it as it was)")
        for w in (btn, self.stop_editing_btn):
            w.setVisible(bool(label))

    def _thumbnail_png(self, width: int = 240) -> str:
        """The map as on screen, small, as base64 PNG ("" if none yet)."""
        try:
            shown = self.view.canvas._shown if self.view is not None else None
            image = getattr(shown, "image", None)
            if image is None or image.isNull():
                return ""
            from PySide6.QtCore import QBuffer, QByteArray, QIODevice
            small = image.scaledToWidth(width, Qt.SmoothTransformation)
            data = QByteArray()
            buf = QBuffer(data)
            buf.open(QIODevice.WriteOnly)
            small.save(buf, "PNG")
            import base64
            return base64.b64encode(bytes(data)).decode("ascii")
        except Exception:                         # noqa: BLE001 - no picture then
            return ""

    # ======================================================================
    # Projection Studio and Colormap Studio
    # ======================================================================
    def open_projection_studio(self):
        """This map, with its titles and overlays, in Projection Studio (a
        page of this window, or a window of its own: Settings > Studios). Its
        Apply sends the projection, view and map content back
        (_on_projection); titles, overlays and layers stay."""
        if self.map_panel is None:
            return
        import os
        from esdtools.tools.projection_studio import app as studio_app
        folder = os.path.dirname(os.path.abspath(studio_app.__file__))
        payload = {"format": studio_app.MAP_FORMAT, "map": self.map_panel.state(),
                   "figure": self.figure_state()}
        self.projection_host.launch(folder, payload)

    def _on_projection(self, data: Dict[str, Any]):
        self.apply_map(data.get("map"), "Projection Studio")

    def open_colormap_studio(self, panel):
        folder = studio_ui.colormap_studio_dir()
        payload = {"layer": panel.layer.name, "project": panel.studio_project()}
        # The layer's levels and how they fall along the colormap: Colormap
        # Studio's Scale bar shows the colormap in these data values.
        values = self._colormap_values(panel)
        if values is not None:
            payload["values"] = values
        self.colormap_host.launch(folder, payload, context=panel)

    def _colormap_values(self, panel) -> Optional[Dict[str, Any]]:
        """fields.colormap_values for the panel's layer, as drawn now."""
        from esdtools.render import fields
        index = next((i for i, layer in enumerate(self._layers) if layer is panel.layer), None)
        d = next((x for x in self._data if index is not None and x.index == index), None)
        if d is None:
            d = getattr(panel, "data", None)
        if d is None:
            return None
        d = copy.copy(d)
        d.settings = map_render.settings_for(d.kind, panel.layer.settings)
        return fields.colormap_values(d)

    def _on_colormap(self, data: Dict[str, Any]):
        panel = self.colormap_host.context
        if panel is None or panel not in self._panels:
            self._flash("The layer that asked for this colormap is gone.")
            return
        panel.set_studio_colormap(data)
        self._flash(f"Colormap “{data.get('name', 'custom')}” applied to {panel.layer.name}.")
