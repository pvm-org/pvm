"""Run only in an independent factory-startup Blender, never the live session."""
import json
from pathlib import Path
import sys

import bpy

action, filename, revision, output = sys.argv[sys.argv.index('--') + 1:]
path, revision = Path(filename), int(revision)
if action != 'create':
    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
scene = bpy.context.scene
cube = bpy.data.objects['Cube']
if action != 'inspect':
    cube.location.x = revision / 4
    cube['edition'] = revision
    scene['project_title'] = 'Community exhibition'
    image = bpy.data.images.get('Palette') or bpy.data.images.new('Palette', width=16, height=16)
    color = {1: (1, 0, 0, 1), 2: (0, 1, 0, 1), 3: (0, 0, 1, 1)}[revision]
    image.pixels[:] = list(color) * (16 * 16)
    image.filepath_raw = str(path.parent / 'Assets' / 'Palette.png')
    image.file_format = 'PNG'
    image.save()
    image.filepath = '//Assets/Palette.png'
    material = bpy.data.materials.get('Exhibition') or bpy.data.materials.new('Exhibition')
    material.use_nodes = True
    nodes = material.node_tree.nodes
    texture = nodes.get('Palette texture') or nodes.new('ShaderNodeTexImage')
    texture.name = 'Palette texture'
    texture.image = image
    material.node_tree.links.new(texture.outputs['Color'], nodes.get('Principled BSDF').inputs['Base Color'])
    cube.data.materials.clear()
    cube.data.materials.append(material)
    bpy.context.preferences.filepaths.save_version = 1
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
image = bpy.data.images['Palette']
resolved = Path(bpy.path.abspath(image.filepath)).resolve()
exists = resolved.is_file()
if exists:
    image.reload()
result = {'version': bpy.app.version_string, 'title': scene['project_title'],
          'edition': cube['edition'], 'x': cube.location.x, 'vertices': len(cube.data.vertices),
          'image_path': image.filepath, 'resolved_asset': str(resolved), 'asset_exists': exists,
          'packed': image.packed_file is not None, 'image_size': list(image.size),
          'pixel': list(image.pixels[:4]) if exists else None,
          'material_image': cube.data.materials[0].node_tree.nodes['Palette texture'].image.name}
Path(output).write_text(json.dumps(result, indent=2) + '\n')
