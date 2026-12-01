# HP/LP Bake Export

This is a small add-on that’s very catered to my workflow, but hopefully it can be useful to you too.

It allows you to do one-click exports of your high and low poly models to `.fbx`, depending on a selection criteria.

While making small adjustments to my models, I found it annoying to have to manually export each model every time I wanted to do a test bake. Hence this add-on!

You can change the collection names as well as the criteria used for which objects to include in the export (Visible in viewport, selected objects, etc.).

This is made for Blender 5.3, I haven’t tested it in any other version.

## Install

Download the zip folder [here](https://github.com/ThamosIO/blender-export-to-fbx-addon/blob/main/hp_lp_bake_export.zip), then drag and drop it in Blender.

## Usage

Each section will be explained here:

- HP Collection: name of your high-poly collection in your blender file
- LP Collection: name of your low-poly collection in your blender file
- FBX Preset: which FBX export preset to use. A default preset ships with the add-on, so it works even if you don't have one of your own saved — any preset you've saved yourself (File > Export > FBX > preset dropdown) shows up here too
- Selection criteria: will use this criteria to know which objects to export, similar to the actual export window
- Viewport visibility: handy toggles to hide the HP or LP from the viewport
- Export HP: export only the high poly model
- Export LP: export only the low poly model
- Export HP + LP: export both models

![Add-on screenshot](./docs/hplp_bake_export_addon.PNG)
