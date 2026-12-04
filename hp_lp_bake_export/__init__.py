import ast
import bpy
import datetime
import os

# Preset sub-directory used by Blender for FBX export operator presets.
PRESET_SUBDIR = "operator/export_scene.fbx"

# Presets shipped inside the add-on itself, so it works out of the box even
# for people who don't have a matching preset saved in their own Blender.
BUNDLED_PRESETS_DIR = os.path.join(os.path.dirname(__file__), "presets")


def list_presets_in(directory, source_label):
    """List (filepath, label) pairs for every .py preset file in `directory`."""
    result = []
    if os.path.isdir(directory):
        for fname in sorted(os.listdir(directory)):
            if fname.endswith(".py"):
                filepath = os.path.join(directory, fname)
                result.append((filepath, f"{bpy.path.display_name(fname)} ({source_label})"))
    return result


def list_bundled_presets():
    return list_presets_in(BUNDLED_PRESETS_DIR, "Bundled")


def list_user_presets():
    result = []
    for preset_dir in bpy.utils.preset_paths(PRESET_SUBDIR):
        result.extend(list_presets_in(preset_dir, "Your Presets"))
    return result


# Dynamic EnumProperty items callbacks must return a list that stays alive
# long enough for Blender's UI to read it; reusing/mutating one module-level
# list (instead of returning a fresh list each call) avoids it being garbage
# collected out from under Blender.
_preset_enum_cache = []


def get_preset_enum_items(self, context):
    items = [
        (filepath, label, filepath)
        for filepath, label in list_bundled_presets() + list_user_presets()
    ]
    if not items:
        items = [("", "No FBX export presets found", "")]
    _preset_enum_cache[:] = items
    return _preset_enum_cache


def resolve_preset_filepath(prefs):
    """Return the currently configured preset's filepath, falling back to the
    first bundled preset if nothing valid is selected (e.g. on first run)."""
    filepath = prefs.preset_filepath
    if filepath and os.path.isfile(filepath):
        return filepath
    bundled = list_bundled_presets()
    return bundled[0][0] if bundled else None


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
    preset_filepath: bpy.props.EnumProperty(
        name="FBX Preset",
        description="FBX export preset to use for all exports",
        items=get_preset_enum_items,
    )

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "hp_collection_name")
        layout.prop(self, "lp_collection_name")
        layout.prop(self, "preset_filepath")
        layout.prop(self, "selection_mode")
        layout.prop(self, "use_timestamp")


def get_prefs(context):
    return context.preferences.addons[__name__].preferences


def make_timestamp():
    return datetime.datetime.now().strftime("%Y%m%d_%H%M%S")


def load_preset_kwargs(filepath):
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
    if not filepath or not os.path.isfile(filepath):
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


def export_collection(context, collection_name, selection_mode, preset_filepath, timestamp=None):
    """Export objects of `collection_name` to <blend_name>_<collection_name>.fbx
    (or <timestamp>_<blend_name>_<collection_name>.fbx if timestamp is given)
    in the same folder as the current .blend file, using the FBX preset at
    preset_filepath. Which objects are included is controlled by
    selection_mode ('VISIBLE', 'ALL' or 'SELECTED').

    Returns (ok: bool, message: str).
    """
    blend_filepath = bpy.data.filepath
    if not blend_filepath:
        return False, "Please save the .blend file first (export folder/name is derived from it)."

    collection = bpy.data.collections.get(collection_name)
    if collection is None:
        return False, f"Collection '{collection_name}' was not found in this file."

    view_layer = context.view_layer

    # Sanity-check before exporting so we can give a clear error instead of a
    # silently empty FBX file.
    objects = get_export_objects(collection, view_layer, selection_mode)
    if not objects:
        return False, f"No objects to export found in collection '{collection_name}' (mode: {selection_mode})."

    # If something is in Edit/Pose/Sculpt mode, the exporter can read stale
    # mesh data, so drop back to Object Mode first.
    active = view_layer.objects.active
    if active is not None and active.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')

    directory = os.path.dirname(blend_filepath)
    blend_name = os.path.splitext(os.path.basename(blend_filepath))[0]
    if timestamp:
        filename = f"{timestamp}_{blend_name}_{collection_name}.fbx"
    else:
        filename = f"{blend_name}_{collection_name}.fbx"
    export_path = os.path.join(directory, filename)

    kwargs = load_preset_kwargs(preset_filepath)
    if kwargs is None:
        return False, f"FBX export preset could not be loaded ('{preset_filepath}')."

    # These "Limit to" filters combine (logical AND) in the FBX exporter, the
    # same way they do in the regular export dialog. `collection` lets us
    # name the source collection directly instead of needing it to be the
    # active collection in the Outliner, and use_visible/use_selection layer
    # exactly one more filter on top, matching selection_mode:
    #   VISIBLE  -> named collection AND visible
    #   SELECTED -> named collection AND selected
    #   ALL      -> named collection only
    # use_active_collection MUST be False: the exporter checks it before
    # `collection` and, when set, exports the Outliner's active collection
    # instead (often a parent of both HP and LP, so each file got both).
    kwargs["use_active_collection"] = False
    kwargs["collection"] = collection_name
    # Batch export would bypass the source-collection filtering entirely.
    kwargs["batch_mode"] = 'OFF'
    kwargs["use_visible"] = (selection_mode == 'VISIBLE')
    kwargs["use_selection"] = (selection_mode == 'SELECTED')
    kwargs["filepath"] = export_path

    bpy.ops.export_scene.fbx(**kwargs)
    return True, f"Exported {collection_name} -> {export_path}"


class EXPORT_OT_bake_hp(bpy.types.Operator):
    bl_idname = "export_bake.hp"
    bl_label = "Export HP"
    bl_description = "Export the configured HP collection to <blend name>_<collection>.fbx"

    def execute(self, context):
        prefs = get_prefs(context)
        preset_filepath = resolve_preset_filepath(prefs)
        timestamp = make_timestamp() if prefs.use_timestamp else None
        ok, msg = export_collection(
            context, prefs.hp_collection_name, prefs.selection_mode, preset_filepath, timestamp
        )
        self.report({'INFO'} if ok else {'ERROR'}, msg)
        return {'FINISHED'} if ok else {'CANCELLED'}


class EXPORT_OT_bake_lp(bpy.types.Operator):
    bl_idname = "export_bake.lp"
    bl_label = "Export LP"
    bl_description = "Export the configured LP collection to <blend name>_<collection>.fbx"

    def execute(self, context):
        prefs = get_prefs(context)
        preset_filepath = resolve_preset_filepath(prefs)
        timestamp = make_timestamp() if prefs.use_timestamp else None
        ok, msg = export_collection(
            context, prefs.lp_collection_name, prefs.selection_mode, preset_filepath, timestamp
        )
        self.report({'INFO'} if ok else {'ERROR'}, msg)
        return {'FINISHED'} if ok else {'CANCELLED'}


class EXPORT_OT_bake_both(bpy.types.Operator):
    bl_idname = "export_bake.both"
    bl_label = "Export HP + LP"
    bl_description = "Export both the HP and LP collections for a bake test"

    def execute(self, context):
        prefs = get_prefs(context)
        preset_filepath = resolve_preset_filepath(prefs)
        # Generated once so HP and LP share the same timestamp.
        timestamp = make_timestamp() if prefs.use_timestamp else None
        any_fail = False
        for name in (prefs.hp_collection_name, prefs.lp_collection_name):
            ok, msg = export_collection(context, name, prefs.selection_mode, preset_filepath, timestamp)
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

        layout.label(text="FBX Preset")
        layout.prop(prefs, "preset_filepath", text="")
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
            row.prop(hp_layer_collection, "hide_viewport", text="HP", toggle=True)
        else:
            row.label(text="HP: not found")

        lp_layer_collection = find_layer_collection(view_layer.layer_collection, prefs.lp_collection_name)
        if lp_layer_collection is not None:
            row.prop(lp_layer_collection, "hide_viewport", text="LP", toggle=True)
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
