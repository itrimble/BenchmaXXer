# Mock candidate: builds the lantern in Blender (background) and exports GLB. Usage: blender -b -P build_lantern.py -- OUT.glb
import bpy, math, sys
out = sys.argv[sys.argv.index("--") + 1]
BUG = "--bug" in sys.argv
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.fps = 24
# glTF (x, y, z) == Blender (x, -z, y); build in Blender coordinates
def g2b(x, y, z): return (x, -z, y)
def box(x0, y0, z0, x1, y1, z1):
    a, b = g2b(x0, y0, z0), g2b(x1, y1, z1)
    lo = [min(p, q) for p, q in zip(a, b)]; hi = [max(p, q) for p, q in zip(a, b)]
    v = [(x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]
    f = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    return v, f
def obj(name, parts, mat, parent, origin=(0, 0, 0)):
    verts, faces = [], []
    for v, f in parts:
        b = len(verts); verts += [(x - origin[0], y - origin[1], z - origin[2]) for x, y, z in v]; faces += [tuple(i + b for i in q) for q in f]
    me = bpy.data.meshes.new(name); me.from_pydata(verts, [], faces); me.update()
    me.uv_layers.new()
    o = bpy.data.objects.new(name, me); o.location = origin; o.parent = parent
    me.materials.append(mat); scene.collection.objects.link(o); return o
def material(name):
    m = bpy.data.materials.new(name); m.use_nodes = True; return m, m.node_tree.nodes["Principled BSDF"]
brass, bs = material("Brass")
img = bpy.data.images.new("brass", 256, 256)
px = []
for y in range(256):
    for x in range(256):
        px += [0.6 + ((x * 7 + y * 3) % 40) / 200, 0.45 + ((x * 5 + y * 11) % 30) / 200, 0.15, 1.0]
img.pixels = px; img.pack()
tex = brass.node_tree.nodes.new("ShaderNodeTexImage"); tex.image = img
brass.node_tree.links.new(tex.outputs["Color"], bs.inputs["Base Color"])
bs.inputs["Metallic"].default_value = 0.9; bs.inputs["Roughness"].default_value = 0.4
glass, gs = material("Glass"); gs.inputs["Alpha"].default_value = 0.3; gs.inputs["Metallic"].default_value = 0.0
try: glass.surface_render_method = "BLENDED"
except AttributeError: glass.blend_method = "BLEND"
flame, fs = material("Flame"); fs.inputs["Emission Color"].default_value = (1, 0.6, 0.2, 1); fs.inputs["Emission Strength"].default_value = 1.0
root = bpy.data.objects.new("Lantern", None); scene.collection.objects.link(root)
obj("Base", [box(-0.09, 0, -0.09, 0.09, 0.03, 0.09)], brass, root)
obj("Frame", [box(x - 0.006, 0.03, z - 0.006, x + 0.006, 0.27, z + 0.006) for x in (-0.084, 0.084) for z in (-0.084, 0.084)], brass, root)
obj("Glass", [box(-0.087, 0.035, -0.075, -0.081, 0.265, 0.075), box(0.081, 0.035, -0.075, 0.087, 0.265, 0.075), box(-0.075, 0.035, -0.087, 0.075, 0.265, -0.081)], glass, root)
hinge = g2b(-0.075, 0.04, 0.084)
pw = 0.13 if BUG else 0.15
panel = obj("Panel", [box(-0.075, 0.04, 0.081, -0.075 + pw, 0.26, 0.087)], glass, root, origin=hinge)
cv = [g2b(-0.09, 0.27, -0.09), g2b(0.09, 0.27, -0.09), g2b(0.09, 0.27, 0.09), g2b(-0.09, 0.27, 0.09), g2b(0, 0.33, 0)]
me = bpy.data.meshes.new("Cap"); me.from_pydata(cv, [], [(0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4), (0, 3, 2, 1)]); me.uv_layers.new(); me.materials.append(brass)
cap = bpy.data.objects.new("Cap", me); cap.parent = root; scene.collection.objects.link(cap)
obj("Handle", [box(-0.05, 0.388, -0.006, 0.05, 0.40, 0.006), box(-0.05, 0.33, -0.006, -0.038, 0.40, 0.006), box(0.038, 0.33, -0.006, 0.05, 0.40, 0.006)], brass, root)
obj("Flame", [box(-0.015, 0.03, -0.015, 0.015, 0.12, 0.015), box(-0.006, 0.12, -0.006, 0.006, 0.15, 0.006)], flame, root)
ld = bpy.data.lights.new("LanternLight", "POINT"); ld.color = (1.0, 0.72, 0.4); ld.energy = 5.0
lo = bpy.data.objects.new("LanternLight", ld); lo.location = g2b(0, 0.16, 0); lo.parent = root; scene.collection.objects.link(lo)
panel.rotation_mode = "XYZ"
panel.rotation_euler = (0, 0, 0); panel.keyframe_insert("rotation_euler", frame=1)
panel.rotation_euler = (0, 0, math.radians(-80 if BUG else -100)); panel.keyframe_insert("rotation_euler", frame=25)
panel.animation_data.action.name = "PanelOpen"
scene.frame_start, scene.frame_end = 1, 25
bpy.ops.export_scene.gltf(filepath=out, export_format="GLB", export_lights=True, export_animations=True, export_yup=True)
