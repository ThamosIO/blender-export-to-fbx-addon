import ast
import bpy
import datetime
import os

# Name of the FBX export preset to reuse (exactly as it appears in the
# File > Export > FBX preset dropdown).
PRESET_NAME = "To SPP export"

# Preset sub-directory used by Blender for FBX export operator presets.
PRESET_SUBDIR = "operator/export_scene.fbx"


class HPLPBakeExportPreferences(bpy.types.AddonPreferences):
    bl_idname = __name__

    hp_collection_name: bpy.props.StringProperty(
        name="HP Collection",
        description="Name of the high-poly collection to export",
        default="HP",
    )
    lp_collection_name: bpy.props.StringProperty(
        name="LP Collection",
        description="Name of the low-poly collection to export",
        default="LP",
    )
    selection_mode: bpy.props.EnumProperty(
        name="Objects To Export",
        description="Which objects from the collection are included in the export",
        items=(
            ('VISIBLE', "Visible In Viewport", "Only objects currently visible in the viewport"),
            ('ALL', "All Objects In Collection", "Every object in the collection, regardless of visibility"),
            ('SELECTED', "All Selected Objects", "Only objects in the collection that are currently selected"),
        ),
        default='VISIBLE',
    )
    use_timestamp: bpy.props.BoolProperty(
        name="Add Timestamp",
        description=(
            "Prefix exported filenames with a timestamp. When exporting HP "
            "and LP together, both files get the same timestamp"
        ),
        default=False,
    )

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "hp_collection_name")
        layout.prop(self, "lp_collection_name")
        layout.prop(self, "selection_mode")
        layout.prop(self, "use_timestamp")


def get_prefs(context):
    return context.preferences.addons[__name__].preferences


def make_timestamp():
    return datetime.datetime.now().strftime("%Y%m%d_%H%M%S")


def find_preset_filepath(preset_name):
    """Locate the .py preset file whose displayed name matches preset_name.

    Blender stores presets on disk using a sanitized filename (spaces/
    punctuation replaced, lowercased) and reconstructs the name you see in
    the UI via bpy.path.display_name(). We search using that same function
    so this matches whatever is shown in the preset dropdown, regardless of
    the actual filename on disk.
    """
    for preset_dir in bpy.utils.preset_paths(PRESET_SUBDIR):
        if not os.path.isdir(preset_dir):
            continue
        for fname in os.listdir(preset_dir):
            if not fname.endswith(".py"):
                continue
            if bpy.path.display_name(fname) == preset_name:
                return os.path.join(preset_dir, fname)
    return None


def load_preset_kwargs(preset_name):
    """Read a preset file and capture the operator properties it sets, without
    executing the file.

    Preset files are small python scripts of the form:
        import bpy
        op = bpy.context.active_operator
        op.use_selection = True
        ...
    We can't just exec() this with a stand-in `op` object, because the
    `op = bpy.context.active_operator` line immediately replaces it with
    whatever operator last ran (usually not export_scene.fbx), so the
    following `op.xxx = ...` lines end up setting attributes on the wrong
    object. Instead we parse the file's AST and pull out only the top-level
    `op.<attr> = <value>` assignments, evaluating each value in isolation.
    """
    filepath = find_preset_filepath(preset_name)
    if filepath is None:
        return None

    with open(filepath, "r", encoding="utf-8") as f:
        source = f.read()

    tree = ast.parse(source, filename=filepath)
    eval_globals = {"bpy": bpy}
    kwargs = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not (isinstance(target, ast.Attribute)
                and isinstance(target.value, ast.Name)
                and target.value.id == "op"):
            continue
        value_expr = ast.fix_missing_locations(ast.Expression(body=node.value))
        kwargs[target.attr] = eval(compile(value_expr, filepath, "eval"), eval_globals)
    return kwargs


def find_layer_collection(layer_collection, name):
    """Recursively find a LayerCollection by collection name in this view layer."""
    if layer_collection.collection.name == name:
        return layer_collection
    for child in layer_collection.children:
        found = find_layer_collection(child, name)
        if found is not None:
            return found
    return None


def get_export_objects(collection, view_layer, selection_mode):
    """Pick which objects of `collection` (including nested sub-collections)
    to export, according to the configured selection_mode."""
    all_objects = collection.all_objects
    if selection_mode == 'ALL':
        return list(all_objects)
    elif selection_mode == 'SELECTED':
        return [obj for obj in all_objects if obj.select_get()]
    else:  # 'VISIBLE'
        return [obj for obj in all_objects if obj.visible_get(view_layer=view_layer)]


def export_collection(context, collection_name, selection_mode, timestamp=None):
    """Export objects of `collection_name` to <blend_name>_<collection_name>.fbx
    (or <timestamp>_<blend_name>_<collection_name>.fbx if timestamp is given)
    in the same folder as the current .blend file, using the saved FBX preset.
    Which objects are included is controlled by selection_mode
    ('VISIBLE', 'ALL' or 'SELECTED').

    Returns (ok: bool, message: str).
    """
    blend_filepath = bpy.data.filepath
    if not blend_filepath:
        return False, "Please save the .blend file first (export folder/name is derived from it)."

    collection = bpy.data.collections.get(collection_name)
    if collection is None:
        return False, f"Collection '{collection_name}' was not found in this file."

    # "Select" the collection: make it the active collection in the view layer.
    view_layer = context.view_layer
    layer_collection = find_layer_collection(view_layer.layer_collection, collection_name)
    if layer_collection is not None:
        view_layer.active_layer_collection = layer_collection

    # Gather objects *before* touching the current selection below, since
    # 'SELECTED' mode depends on the selection as it stands right now.
    objects = get_export_objects(collection, view_layer, selection_mode)
    if not objects:
        return False, f"No objects to export found in collection '{collection_name}' (mode: {selection_mode})."

    # If something is in Edit/Pose/Sculpt mode, selection ops below would be
    # unreliable (and so can the FBX exporter), so drop back to Object Mode.
    active = view_layer.objects.active
    if active is not None and active.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')

    # Deselect/select directly via the data API instead of bpy.ops.object.select_all,
    # since that operator's poll() can fail depending on the calling context.
    for obj in view_layer.objects:
        obj.select_set(False)
    for obj in objects:
        obj.select_set(True)
    view_layer.objects.active = objects[0]

    directory = os.path.dirname(blend_filepath)
    blend_name = os.path.splitext(os.path.basename(blend_filepath))[0]
    if timestamp:
        filename = f"{timestamp}_{blend_name}_{collection_name}.fbx"
    else:
        filename = f"{blend_name}_{collection_name}.fbx"
    export_path = os.path.join(directory, filename)

    kwargs = load_preset_kwargs(PRESET_NAME)
    if kwargs is None:
        return False, (
            f"FBX export preset '{PRESET_NAME}' was not found. "
            "Save it once from File > Export > FBX (preset dropdown) and try again."
        )

    # Force export of exactly the objects we just selected, regardless of
    # what the preset itself stored for these two options.
    kwargs["use_active_collection"] = False
    kwargs["use_selection"] = True
    kwargs["filepath"] = export_path

    bpy.ops.export_scene.fbx(**kwargs)
    return True, f"Exported {collection_name} -> {export_path}"


class EXPORT_OT_bake_hp(bpy.types.Operator):
    bl_idname = "export_bake.hp"
    bl_label = "Export HP"
    bl_description = "Export the configured HP collection to <blend name>_<collection>.fbx"

    def execute(self, context):
        prefs = get_prefs(context)
        timestamp = make_timestamp() if prefs.use_timestamp else None
        ok, msg = export_collection(context, prefs.hp_collection_name, prefs.selection_mode, timestamp)
        self.report({'INFO'} if ok else {'ERROR'}, msg)
        return {'FINISHED'} if ok else {'CANCELLED'}


class EXPORT_OT_bake_lp(bpy.types.Operator):
    bl_idname = "export_bake.lp"
    bl_label = "Export LP"
    bl_description = "Export the configured LP collection to <blend name>_<collection>.fbx"

    def execute(self, context):
        prefs = get_prefs(context)
        timestamp = make_timestamp() if prefs.use_timestamp else None
        ok, msg = export_collection(context, prefs.lp_collection_name, prefs.selection_mode, timestamp)
        self.report({'INFO'} if ok else {'ERROR'}, msg)
        return {'FINISHED'} if ok else {'CANCELLED'}


class EXPORT_OT_bake_both(bpy.types.Operator):
    bl_idname = "export_bake.both"
    bl_label = "Export HP + LP"
    bl_description = "Export both the HP and LP collections for a bake test"

    def execute(self, context):
        prefs = get_prefs(context)
        # Generated once so HP and LP share the same timestamp.
        timestamp = make_timestamp() if prefs.use_timestamp else None
        any_fail = False
        for name in (prefs.hp_collection_name, prefs.lp_collection_name):
            ok, msg = export_collection(context, name, prefs.selection_mode, timestamp)
            self.report({'INFO'} if ok else {'ERROR'}, msg)
            any_fail = any_fail or not ok
        return {'CANCELLED'} if any_fail else {'FINISHED'}


class VIEW3D_PT_bake_export(bpy.types.Panel):
    bl_label = "Bake Export"
    bl_idname = "VIEW3D_PT_bake_export"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Bake Export"

    def draw(self, context):
        layout = self.layout
        prefs = get_prefs(context)

        col = layout.column(align=True)
        col.label(text="HP Collection")
        col.prop(prefs, "hp_collection_name", text="")
        col.separator()
        col.label(text="LP Collection")
        col.prop(prefs, "lp_collection_name", text="")
        layout.separator()

        layout.label(text="Selection Criteria")
        layout.prop(prefs, "selection_mode", text="")
        layout.separator()

        layout.prop(prefs, "use_timestamp")
        layout.separator()

        box = layout.box()
        box.label(text="Viewport Visibility")
        row = box.row(align=True)
        view_layer = context.view_layer

        hp_layer_collection = find_layer_collection(view_layer.layer_collection, prefs.hp_collection_name)
        if hp_layer_collection is not None:
            row.prop(
                hp_layer_collection, "hide_viewport", text="HP", toggle=True, invert_checkbox=True,
                icon='HIDE_ON' if hp_layer_collection.hide_viewport else 'HIDE_OFF',
            )
        else:
            row.label(text="HP: not found")

        lp_layer_collection = find_layer_collection(view_layer.layer_collection, prefs.lp_collection_name)
        if lp_layer_collection is not None:
            row.prop(
                lp_layer_collection, "hide_viewport", text="LP", toggle=True, invert_checkbox=True,
                icon='HIDE_ON' if lp_layer_collection.hide_viewport else 'HIDE_OFF',
            )
        else:
            row.label(text="LP: not found")
        layout.separator()

        col = layout.column(align=True)
        col.operator("export_bake.hp", icon='EXPORT')
        col.operator("export_bake.lp", icon='EXPORT')
        layout.separator()
        layout.operator("export_bake.both", icon='EXPORT')


classes = (
    HPLPBakeExportPreferences,
    EXPORT_OT_bake_hp,
    EXPORT_OT_bake_lp,
    EXPORT_OT_bake_both,
    VIEW3D_PT_bake_export,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)


if __name__ == "__main__":
    register()
