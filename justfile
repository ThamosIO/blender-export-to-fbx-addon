# Rebuild the installable Blender extension zip from hp_lp_bake_export/.
# Uses Python's zipfile module instead of the `zip` CLI, since it isn't
# guaranteed to be installed everywhere this runs (e.g. WSL by default).
zip:
    #!/usr/bin/env python3
    import zipfile, os
    src = "hp_lp_bake_export"
    out = "hp_lp_bake_export.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for root, dirs, files in os.walk(src):
            for fname in files:
                full = os.path.join(root, fname)
                arc = os.path.relpath(full, src)
                zf.write(full, arc)
    print(f"Rebuilt {out}")
