# HP/LP Bake Export

A small Blender extension that adds one-click FBX export buttons for your
`HP` and `LP` collections, reusing a saved FBX export preset. Built to avoid
manually re-exporting high/low poly meshes before every bake test.

## Install (Blender 4.2+, including 5.3)

1. Zip the `hp_lp_bake_export/` folder's *contents* (not the folder itself)
   so `blender_manifest.toml` sits at the root of the zip:
   ```
   cd hp_lp_bake_export
   zip -r ../hp_lp_bake_export.zip .
   cd ..
   ```
   (A pre-built `hp_lp_bake_export.zip` is included for convenience — rebuild
   it with the command above whenever you edit the source.)
2. In Blender: Edit > Preferences > Get Extensions > the dropdown arrow (top
   right) > Install from Disk... and pick `hp_lp_bake_export.zip`.
   (Or just drag-and-drop the zip onto the Blender window.)
3. Enable it if it isn't already. In the 3D Viewport, press `N` and open the
   **Bake Export** tab.

## What it does

- **HP / LP collection names, selection mode (Visible in Viewport / All
  Objects in Collection / All Selected Objects), and the two viewport
  visibility toggles** all live at the top of the Bake Export panel.
- **Export HP / Export LP / Export HP + LP** export the matching collection
  to `<blend file name>_<collection name>.fbx`, next to the current `.blend`
  file, using the settings saved in your `To SPP export` FBX preset.
- The `.blend` file must be saved at least once before exporting (the output
  folder/name is derived from it).

## Bumping the version

When you change `hp_lp_bake_export/__init__.py`, bump `version` in
`hp_lp_bake_export/blender_manifest.toml` too, then re-zip.
