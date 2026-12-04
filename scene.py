"""Scene description: objects, camera, light, sky, ground, fog, translucent sprites."""
import math
import numpy as np
from .math3d import normalize


class Obj:
    """A mesh placed in the world.

    mesh      : Mesh in local space
    pos       : world position (3,)
    rot       : 3x3 rotation (default identity)
    scale     : float or (sx, sy, sz)
    verts     : optional posed local vertices (same topology as mesh) - used by animated characters / deformed cars
    groups    : optional per-face int array 0..15 -> inner outlines between groups (arms/body ...)
    outline   : draw a dark toon outline around it
    shadow    : cast a shadow (on the floor, or on shadow_plane=(point, normal))
    double    : double-sided faces (planes, leaves, flags)
    tint      : multiply colour (r, g, b) 0..1 or 0..255
    bias      : depth bias in metres (negative = drawn later / on top)
    alpha     : not supported for meshes (use sprites) - kept for API symmetry
    """
    __slots__ = ('mesh', 'pos', 'rot', 'scale', 'verts', 'groups', 'outline', 'shadow', 'shadow_plane', 'double',
                 'tint', 'bias', 'visible', 'name', 'emissive', 'unlit', 'shadow_pts')

    def __init__(self, mesh, pos=(0, 0, 0), rot=None, scale=1.0, verts=None, groups=None, outline=True, shadow=True,
                 shadow_plane=None, double=False, tint=None, bias=0.0, visible=True, name='', emissive=False, unlit=False,
                 shadow_pts=None):
        self.mesh = mesh
        self.pos = np.asarray(pos, dtype=np.float64).reshape(3)
        self.rot = np.eye(3) if rot is None else np.asarray(rot, dtype=np.float64)
        self.scale = scale
        self.verts = verts
        self.groups = groups
        self.outline = outline
        self.shadow = shadow
        self.shadow_plane = shadow_plane
        self.double = double
        self.tint = tint
        self.bias = bias
        self.visible = visible
        self.name = name
        self.emissive = emissive
        self.unlit = unlit
        self.shadow_pts = shadow_pts      # optional world-space points used for the shadow outline

    def world_verts(self):
        V = self.mesh.V if self.verts is None else self.verts
        s = self.scale
        if not (isinstance(s, (int, float)) and s == 1.0):
            V = V * np.asarray(s, dtype=np.float64)
        return V @ self.rot.T + self.pos


class Sprite:
    """Translucent billboard (smoke, dust, glow, magic). kind: 'soft' (blurred disc), 'disc', 'glow' (additive)."""
    __slots__ = ('pos', 'radius', 'color', 'alpha', 'kind')

    def __init__(self, pos, radius=0.5, color=(255, 255, 255), alpha=0.6, kind='soft'):
        self.pos = np.asarray(pos, dtype=np.float64).reshape(3)
        self.radius = radius
        self.color = color
        self.alpha = alpha
        self.kind = kind


class Light:
    def __init__(self, direction=(-0.45, 0.8, 0.4), color=(255, 246, 230), ambient=0.5, sky=(205, 225, 255),
                 ground=(150, 135, 120), rim=0.28, rim_color=(220, 235, 255), toon=True, strength=0.7):
        self.dir = normalize(np.asarray(direction, dtype=np.float64))
        self.color = np.asarray(color, dtype=np.float64) / 255.0
        self.ambient = ambient
        self.sky = np.asarray(sky, dtype=np.float64) / 255.0
        self.ground = np.asarray(ground, dtype=np.float64) / 255.0
        self.rim = rim
        self.rim_color = np.asarray(rim_color, dtype=np.float64) / 255.0
        self.toon = toon
        self.strength = strength


class Sky:
    def __init__(self, top=(58, 128, 226), horizon=(196, 226, 255), below=(150, 160, 170), sun=True,
                 sun_color=(255, 244, 214), clouds=0.55, stars=0.0, seed=3, cloud_color=(255, 255, 255)):
        self.top = top
        self.horizon = horizon
        self.below = below
        self.sun = sun
        self.sun_color = sun_color
        self.clouds = clouds
        self.stars = stars
        self.seed = seed
        self.cloud_color = cloud_color

    @staticmethod
    def preset(name):
        P = {
            'day': Sky(),
            'sunset': Sky(top=(70, 70, 150), horizon=(255, 170, 110), sun_color=(255, 210, 150), clouds=0.5, cloud_color=(255, 200, 190)),
            'night': Sky(top=(8, 12, 36), horizon=(40, 50, 100), sun=False, clouds=0.15, stars=1.0, cloud_color=(90, 100, 140)),
            'overcast': Sky(top=(140, 150, 165), horizon=(205, 210, 215), sun=False, clouds=0.9, cloud_color=(235, 235, 240)),
            'space': Sky(top=(4, 4, 14), horizon=(20, 16, 50), sun=False, clouds=0.0, stars=1.6),
            'studio': Sky(top=(40, 44, 60), horizon=(95, 100, 125), sun=False, clouds=0.0),
            'lava': Sky(top=(40, 10, 10), horizon=(200, 80, 30), sun=False, clouds=0.35, cloud_color=(90, 40, 30)),
        }
        return P[name]


class Ground:
    """Infinite textured floor at height y. texture: HxWx3 uint8 (tiles every `tile` metres)."""
    def __init__(self, texture=None, tile=4.0, y=0.0, color=None, kind=None, seed=1, scroll=(0.0, 0.0)):
        from . import textures
        if texture is None:
            texture = textures.make(kind or 'grass', seed=seed, color=color)
        self.texture = texture
        self.tile = tile
        self.y = y
        self.scroll = scroll      # texture offset in metres (animated water/lava/conveyor)


class Fog:
    def __init__(self, start=40.0, end=160.0, color=None, strength=1.0):
        self.start = start
        self.end = end
        self.color = color     # None -> sky horizon colour
        self.strength = strength


class Camera:
    def __init__(self, pos=(0, 5, 12), target=(0, 1, 0), fov=55.0, up=(0, 1, 0), roll=0.0, near=0.05):
        self.pos = np.asarray(pos, dtype=np.float64).reshape(3)
        self.target = np.asarray(target, dtype=np.float64).reshape(3)
        self.fov = fov
        self.up = np.asarray(up, dtype=np.float64)
        self.roll = roll
        self.near = near

    def basis(self):
        f = normalize(self.target - self.pos)
        r = np.cross(f, self.up)
        if np.linalg.norm(r) < 1e-6:
            r = np.array([1.0, 0, 0])
        r = normalize(r)
        u = np.cross(r, f)
        if self.roll:
            c, s = math.cos(self.roll), math.sin(self.roll)
            r, u = r * c + u * s, -r * s + u * c
        return r, u, f

    def copy(self):
        return Camera(self.pos.copy(), self.target.copy(), self.fov, self.up.copy(), self.roll, self.near)


class Scene:
    def __init__(self, sky='day', ground=None, light=None, fog=None, outline_px=2.2, outline_color=(28, 24, 30),
                 shadow_strength=0.38, shadow_blur=1.0, bloom=0.25, vignette=0.32, saturation=1.08, exposure=1.0):
        self.objects = []
        self.sprites = []
        self.sky = Sky.preset(sky) if isinstance(sky, str) else sky
        self.ground = ground
        self.light = light or Light()
        self.fog = fog
        self.outline_px = outline_px
        self.outline_color = outline_color
        self.shadow_strength = shadow_strength
        self.shadow_blur = shadow_blur
        self.bloom = bloom
        self.vignette = vignette
        self.saturation = saturation
        self.exposure = exposure

    def add(self, *objs):
        for o in objs:
            if isinstance(o, (list, tuple)):
                self.objects.extend(o)
            else:
                self.objects.append(o)
        return self

    def add_sprite(self, *s):
        self.sprites.extend(s)
        return self
