"""The map engine, no Qt: projections and their parameters, the view state and the
code that draws it (codegen), fast previews (render_core, quick_render), Natural
Earth, shaded relief and night lights, shapes, stored images, figure export.

Plot Studio's Plot page and Projection Studio both draw their maps with it.
Its widgets (the interactive canvas, the style windows, the projection picker)
are esdtools.ui.maps."""
