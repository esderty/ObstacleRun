"""Локальная прозрачность окружения между камерой и персонажем."""

from collections import Counter

from panda3d.core import (
    BitMask32, BoundingBox, CollisionBox, CollisionHandlerQueue, CollisionNode, CollisionPolygon,
    CollisionSegment, CollisionTraverser, ColorScaleAttrib, DepthWriteAttrib,
    GeomNode, GeomVertexReader, NodePath, Point2, Point3, TransparencyAttrib,
)

from src import settings
from src.lighting import SHADOW_MASK


PROBE_MASK = BitMask32.bit(0)
TAG = "camera-fade"
ATTRIBUTES = (ColorScaleAttrib, DepthWriteAttrib, TransparencyAttrib)
SAMPLES = 9
SCREEN = tuple((x, z) for x in (-.72, -.36, 0, .36, .72) for z in (-.58, 0, .58))


def _surface(node, visual):
    """Запекает поверхности группы и её вложенных мешей один раз."""
    if visual.has_tag("occlusion-box"):
        low, high = visual.get_tight_bounds(visual)
        node.add_solid(CollisionBox(low, high))
        return
    paths = list(visual.find_all_matches("**/+GeomNode"))
    if isinstance(visual.node(), GeomNode) and visual not in paths:
        paths.insert(0, visual)
    for path in paths:
        transform = path.get_mat(visual)
        mesh = path.node()
        for g in range(mesh.get_num_geoms()):
            geom = mesh.get_geom(g)
            reader = GeomVertexReader(geom.get_vertex_data(), "vertex")
            points = [transform.xform_point(reader.get_data3())
                      for _ in range(geom.get_vertex_data().get_num_rows())]
            for p in range(geom.get_num_primitives()):
                primitive = geom.get_primitive(p).decompose()
                for face in range(primitive.get_num_primitives()):
                    start = primitive.get_primitive_start(face)
                    end = primitive.get_primitive_end(face)
                    if end - start != 3:
                        continue
                    a, b, c = (points[primitive.get_vertex(i)] for i in range(start, end))
                    if (b - a).cross(c - a).length_squared() > 1e-10:
                        node.add_solid(CollisionPolygon(a, b, c))
                        node.add_solid(CollisionPolygon(c, b, a))


class FadePart:
    def __init__(self, visual, proxy, support):
        self.visual, self.proxy, self.support = visual, proxy, support
        self.opacity = 1.0
        self.hold = 0.0
        self.original = None

    def apply(self):
        if self.original is None:
            node = self.visual.node()
            self.original = self.visual.get_state()
            self.shadow_control = node.get_draw_control_mask() & SHADOW_MASK
            self.shadow_show = node.get_draw_show_mask() & self.shadow_control
            self.scale = self.visual.get_color_scale()
            self.visual.set_transparency(TransparencyAttrib.M_alpha)
            self.visual.set_depth_write(False)
            self.visual.hide(SHADOW_MASK)
        r, g, b, a = self.scale
        self.visual.set_color_scale(r, g, b, a * self.opacity)

    def restore(self):
        if self.original is None:
            return
        state = self.visual.get_state()
        for cls in ATTRIBUTES:
            slot = cls.get_class_slot()
            attrib = self.original.get_attrib(slot)
            if attrib is None:
                state = state.remove_attrib(slot)
            else:
                state = state.set_attrib(attrib, self.original.get_override(slot))
        self.visual.set_state(state)
        self.visual.node().adjust_draw_mask(
            self.shadow_show, self.shadow_control & ~self.shadow_show,
            SHADOW_MASK & ~self.shadow_control,
        )
        self.original = None
        self.opacity = 1.0
        self.hold = 0.0


class CameraOcclusion:
    def __init__(self, level):
        self.root = NodePath("occlusion-proxies")
        self.scene = level.root
        self.queue = CollisionHandlerQueue()
        self.traverser = CollisionTraverser("camera-occlusion")
        self.rays = []
        for i in range(SAMPLES + len(SCREEN)):
            node = CollisionNode(str(i))
            node.set_from_collide_mask(PROBE_MASK)
            node.set_into_collide_mask(BitMask32.all_off())
            segment = CollisionSegment()
            node.add_solid(segment)
            path = self.root.attach_new_node(node)
            self.traverser.add_collider(path, self.queue)
            self.rays.append(node)
        self.parts = {}
        self.moving = []
        cells = {}
        for visual in self.scene.find_all_matches("**/=" + TAG):
            node = CollisionNode("occluder")
            node.set_from_collide_mask(BitMask32.all_off())
            node.set_into_collide_mask(PROBE_MASK)
            _surface(node, visual)
            if not node.get_num_solids():
                continue
            kinetic = visual.find_net_tag("occlusion-motion")
            local_bounds = node.get_bounds().make_copy() if kinetic else None
            parent = self.root
            if not kinetic:
                bounds = visual.get_tight_bounds(self.scene)
                center = (bounds[0] + bounds[1]) * .5
                cell = tuple(int(axis // 16) for axis in center)
                if cell not in cells:
                    parent = self.root.attach_new_node("occlusion-cell")
                    cells[cell] = (parent, Point3(bounds[0]), Point3(bounds[1]))
                parent, low, high = cells[cell]
                for axis in range(3):
                    low[axis] = min(low[axis], bounds[0][axis])
                    high[axis] = max(high[axis], bounds[1][axis])
            proxy = parent.attach_new_node(node)
            proxy.set_mat(visual.get_mat(self.scene))
            tag = visual.get_tag(TAG)
            support = level.platforms[int(tag)] if tag else None
            part = FadePart(visual, proxy, support)
            self.parts[proxy] = part
            if kinetic:
                self.moving.append((part, local_bounds))
        self.cells = tuple(cells.values())
        self.near_cells = {node for node, _, _ in self.cells}
        self.projection = None
        self.screen_rays = ()
        self.active = set()
        self.hits = set()
        self.until_probe = 0.0

    def reset(self):
        for part in self.active:
            part.restore()
        self.active.clear()
        self.hits.clear()
        self.until_probe = 0.0

    def close(self):
        self.reset()
        self.traverser.clear_colliders()
        self.queue.clear_entries()
        self.root.remove_node()
        self.parts.clear()
        self.moving.clear()
        self.cells = ()
        self.near_cells.clear()

    def update(self, camera, lens, player, support, dt):
        for part in tuple(self.active):
            if support is not None and part.support is support:
                part.restore()
                self.active.discard(part)
                self.hits.discard(part)
        self.until_probe -= dt
        if self.until_probe <= 1e-6:
            interval = 1 / settings.OCCLUSION_HZ
            remainder = min(0.0, self.until_probe) % interval
            self.until_probe = remainder if remainder > 1e-6 else interval
            self.hits = self._probe(camera, lens, player, support)
            self.active.update(self.hits)
        for part in tuple(self.active):
            if part in self.hits:
                part.hold = settings.OCCLUSION_HOLD
                goal, duration = settings.OCCLUSION_ALPHA, settings.OCCLUSION_FADE
            else:
                part.hold = max(0.0, part.hold - dt)
                if part.hold:
                    continue
                goal, duration = 1.0, settings.OCCLUSION_RESTORE
            step = (1 - settings.OCCLUSION_ALPHA) * dt / duration
            part.opacity += max(-step, min(step, goal - part.opacity))
            if part.opacity >= 1.0 - 1e-6:
                part.restore()
                self.active.discard(part)
            else:
                part.apply()

    def _probe(self, camera, lens, player, support):
        matrix = camera.get_mat(self.scene)
        eye = matrix.xform_point(Point3(0))
        heights = (.28, .83, 1.36)
        targets = [Point3(player.x, player.y, player.z + h) for h in heights]
        side = matrix.xform_vec((.33, 0, 0))
        side.z = 0
        targets += [target + side * sign for target in targets[:] for sign in (-1, 1)]
        depth = camera.get_relative_point(self.scene, targets[1]).y
        # Короткие отрезки заканчиваются перед персонажем, даже вблизи камеры.
        foreground = max(0.0, min(settings.OCCLUSION_FOREGROUND, depth))
        projection = lens.get_projection_mat()
        if projection != self.projection:
            self.projection = projection
            rays = []
            for x, z in SCREEN:
                near, far = Point3(), Point3()
                lens.extrude(Point2(x, z), near, far)
                rays.append(far / far.y)
            self.screen_rays = tuple(rays)
        targets.extend(matrix.xform_point(ray * foreground) for ray in self.screen_rays)
        # Ограничиваем обход полным объёмом отрезков, включая ближние лучи.
        low_x, low_y, low_z = (min(eye[i], *(point[i] for point in targets)) for i in range(3))
        high_x, high_y, high_z = (max(eye[i], *(point[i] for point in targets)) for i in range(3))
        margin = .001
        near_cells = {
            cell for cell, low, high in self.cells
            if low.x <= high_x + margin and high.x >= low_x - margin
            and low.y <= high_y + margin and high.y >= low_y - margin
            and low.z <= high_z + margin and high.z >= low_z - margin
        }
        for cell in self.near_cells - near_cells:
            cell.stash()
        for cell in near_cells - self.near_cells:
            cell.unstash()
        self.near_cells = near_cells
        volume = BoundingBox(Point3(low_x - margin, low_y - margin, low_z - margin),
                             Point3(high_x + margin, high_y + margin, high_z + margin))
        for node, target in zip(self.rays, targets):
            # При резком переносе персонаж может оказаться позади ещё догоняющей камеры.
            if target.almost_equal(eye, 1e-6):
                node.set_from_collide_mask(BitMask32.all_off())
                continue
            if not node.get_from_collide_mask():
                node.set_from_collide_mask(PROBE_MASK)
            ray = node.modify_solid(0)
            if eye == ray.get_point_b():
                node.set_solid(0, CollisionSegment(eye, target))
            else:
                ray.set_point_a(eye)
                ray.set_point_b(target)
        for part, local_bounds in self.moving:
            transform = part.visual.get_mat(self.scene)
            bounds = local_bounds.make_copy()
            bounds.xform(transform)
            if volume.contains(bounds):
                if part.proxy.is_stashed():
                    part.proxy.unstash()
                part.proxy.set_mat(transform)
            elif not part.proxy.is_stashed():
                part.proxy.stash()
        self.traverser.traverse(self.root)
        body, screen = set(), {}
        for contact in self.queue.get_entries():
            part = self.parts[contact.get_into_node_path()]
            if part.visual.is_hidden() or (support is not None and part.support is support):
                continue
            i = int(contact.get_from_node().get_name())
            if i < SAMPLES:
                body.add(part)
            else:
                screen.setdefault(i, set()).add(part)
        counts = Counter(part for hits in screen.values() for part in hits)
        return body | {part for part, count in counts.items() if count >= 4}
