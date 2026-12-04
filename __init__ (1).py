"""nbs3d - NBS SOFT stylised 3D engine (software renderer, no GPU needed)."""
from .math3d import *
from .mesh import (Mesh, merge, box, box_bottom, icosphere, uv_sphere, cylinder, cone, capsule, lathe, plane, torus,
                   wedge, extrude, sweep, tube, paint_sphere_image, checker_paint, jitter_colors)
from .scene import Obj, Sprite, Light, Sky, Ground, Fog, Camera, Scene
from .render import Renderer
from . import textures
from .character import Character, anim, blend_pose, ANIM
from .mesh import subdivide, weld
from .vehicles import Car
from . import props3d
