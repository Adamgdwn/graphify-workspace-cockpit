// The 3D map's drawing layer (plan: "The map as a working tool", slice M1).
// It only draws: positions come from the server (/map/space, /map/outside).
// It renders when something changes and stops when nothing moves.
// A click picks a point, or else the link nearest the pointer (slice M3).
// A picked point lights its own lines and its neighbours and fades the rest;
// a picked line lights its two ends.

import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

export type ScenePoint = {
  id: string;
  label: string;
  position: [number, number, number];
  radius: number;
  color: string;
  outside?: boolean;
  marked?: boolean; // holds key items: drawn with a ring
  outline?: boolean; // drawn as an open wire ball: a folder not compared for copies
};

export type SceneLink = {
  source: string;
  target: string;
  strength: number; // 0..1
  outside?: boolean;
  color?: string;
};

export type LinkEnds = { source: string; target: string };

/** A link end at the centre of the map: for a link that belongs to the chosen folder as a whole. */
export const MAP_CENTRE = "map:centre";
const CENTRE_END: ScenePoint = { id: MAP_CENTRE, label: "", position: [0, 0, 0], radius: 0, color: "#000000" };

export type SceneLabel = { id: string; label: string; x: number; y: number; outside: boolean; selected: boolean; faded: boolean };

type Callbacks = {
  onPick: (id: string | null) => void;
  onPickLink: (link: LinkEnds) => void;
  onOpen: (id: string) => void;
  onHover: (id: string | null) => void;
  onLabels: (labels: SceneLabel[]) => void;
};

const HOME_DISTANCE = 3.9;
const FLY_MS = 550;
const MAX_LABELS = 36;
const LABEL_HEIGHT = 19;
const LINK_COLOR = new THREE.Color("#7fb8c0");
const LINK_SELECTED = new THREE.Color("#f4fffd");
const LINK_PICK_PX = 6; // how close to a link, in pixels, a click must land
const FADED_OPACITY = 0.18; // points and lines outside the picked point's connections

export class MapScene {
  private renderer: THREE.WebGLRenderer;
  private scene = new THREE.Scene();
  private camera: THREE.PerspectiveCamera;
  private controls: OrbitControls;
  private group = new THREE.Group();
  private meshes = new Map<string, THREE.Mesh>();
  private points = new Map<string, ScenePoint>();
  private links: SceneLink[] = [];
  private hidden = new Set<string>();
  private selected: string | null = null;
  private selectedLink: LinkEnds | null = null;
  private hovered: string | null = null;
  /** The picked point and its neighbours, or a picked line's two ends: null when nothing is picked. */
  private focus: Set<string> | null = null;
  private halo: THREE.Mesh;
  private frame = 0;
  private disposed = false;
  private fly: { start: number; fromPos: THREE.Vector3; toPos: THREE.Vector3; fromTarget: THREE.Vector3; toTarget: THREE.Vector3 } | null = null;
  private raycaster = new THREE.Raycaster();
  private downAt: { x: number; y: number } | null = null;
  private resizeObserver: ResizeObserver;
  private sphere = new THREE.SphereGeometry(1, 20, 14);
  private ringGeometry = new THREE.RingGeometry(1.35, 1.6, 32);

  constructor(private container: HTMLElement, private callbacks: Callbacks) {
    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "low-power" });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    container.appendChild(this.renderer.domElement);
    this.camera = new THREE.PerspectiveCamera(45, 1, 0.05, 100);
    this.camera.position.set(0, 0.9, HOME_DISTANCE);
    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.12;
    this.controls.minDistance = 0.4;
    this.controls.maxDistance = 12;
    this.controls.addEventListener("change", () => this.requestRender());

    this.scene.add(new THREE.AmbientLight(0xffffff, 1.6));
    const light = new THREE.DirectionalLight(0xffffff, 1.4);
    light.position.set(2, 3, 4);
    this.scene.add(light);
    this.scene.add(this.group);

    this.halo = new THREE.Mesh(
      new THREE.SphereGeometry(1, 20, 14),
      new THREE.MeshBasicMaterial({ color: "#bdf8ed", wireframe: true, transparent: true, opacity: 0.55 }),
    );
    this.halo.visible = false;
    this.scene.add(this.halo);

    const canvas = this.renderer.domElement;
    canvas.addEventListener("pointerdown", this.onPointerDown);
    canvas.addEventListener("pointerup", this.onPointerUp);
    canvas.addEventListener("pointermove", this.onPointerMove);
    canvas.addEventListener("dblclick", this.onDoubleClick);
    this.resizeObserver = new ResizeObserver(() => this.resize());
    this.resizeObserver.observe(container);
    this.resize();
  }

  setData(points: ScenePoint[], links: SceneLink[]): void {
    for (const child of [...this.group.children]) {
      this.group.remove(child);
      const object = child as THREE.Mesh | THREE.LineSegments;
      if (object.geometry && object.geometry !== this.sphere && object.geometry !== this.ringGeometry) object.geometry.dispose();
      const material = object.material as THREE.Material | undefined;
      material?.dispose();
    }
    this.meshes.clear();
    this.points = new Map(points.map((p) => [p.id, p]));
    this.links = links;
    for (const point of points) {
      const mesh = new THREE.Mesh(
        this.sphere,
        new THREE.MeshLambertMaterial({
          color: point.color, emissive: point.color, emissiveIntensity: point.outside ? 0.25 : 0.35, transparent: true, wireframe: !!point.outline,
        }),
      );
      mesh.position.set(...point.position);
      mesh.scale.setScalar(point.radius);
      mesh.userData.id = point.id;
      mesh.visible = !this.hidden.has(point.id);
      this.group.add(mesh);
      this.meshes.set(point.id, mesh);
      if (point.marked) {
        const ring = new THREE.Mesh(
          this.ringGeometry,
          new THREE.MeshBasicMaterial({ color: "#bdf8ed", side: THREE.DoubleSide, transparent: true, opacity: 0.7 }),
        );
        ring.position.copy(mesh.position);
        ring.scale.setScalar(point.radius);
        ring.userData.ringFor = point.id;
        ring.visible = mesh.visible;
        this.group.add(ring);
      }
    }
    if (this.selected && !this.points.has(this.selected)) this.selected = null;
    this.refresh();
  }

  setHidden(ids: Set<string>): void {
    this.hidden = ids;
    for (const [id, mesh] of this.meshes) mesh.visible = !ids.has(id);
    for (const child of this.group.children) {
      if (child.userData.ringFor) child.visible = !ids.has(child.userData.ringFor);
    }
    if (this.selected && ids.has(this.selected)) this.selected = null;
    this.refresh();
  }

  select(id: string | null, flyTo = false): void {
    this.selected = id && this.points.has(id) ? id : null;
    this.refresh();
    if (flyTo && this.selected) this.flyTo(this.selected);
  }

  /** Mark one link (either direction) as selected, or none. */
  selectLink(link: LinkEnds | null): void {
    this.selectedLink = link;
    this.refresh();
  }

  /** Work out what is in focus, then redraw the lines, fade the points and move the halo. */
  private refresh(): void {
    this.focus = this.focusSet();
    this.buildLinks();
    for (const [id, mesh] of this.meshes) {
      (mesh.material as THREE.Material).opacity = this.isFaded(id) ? FADED_OPACITY : 1;
    }
    for (const child of this.group.children) {
      const ring = child.userData.ringFor as string | undefined;
      if (ring) ((child as THREE.Mesh).material as THREE.Material).opacity = this.isFaded(ring) ? FADED_OPACITY * 0.7 : 0.7;
    }
    this.updateHalo();
    this.requestRender();
  }

  private focusSet(): Set<string> | null {
    const link = this.selectedLink;
    if (link) return new Set([link.source, link.target]);
    if (!this.selected) return null;
    const focus = new Set([this.selected]);
    for (const l of this.links) {
      if (l.source === this.selected) focus.add(l.target);
      if (l.target === this.selected) focus.add(l.source);
    }
    return focus;
  }

  private isFaded(id: string): boolean {
    return !!this.focus && !this.focus.has(id);
  }

  /** A line touching the picked point, or the picked line itself. */
  private isLit(link: SceneLink): boolean {
    return this.selected !== null && !this.selectedLink && (link.source === this.selected || link.target === this.selected);
  }

  home(): void {
    // Step back on tall, narrow screens so the outside ring still fits across.
    const distance = HOME_DISTANCE * Math.max(1, 1.15 / this.camera.aspect);
    this.startFly(new THREE.Vector3(0, distance * 0.2, distance), new THREE.Vector3(0, 0, 0));
  }

  dispose(): void {
    this.disposed = true;
    cancelAnimationFrame(this.frame);
    this.resizeObserver.disconnect();
    const canvas = this.renderer.domElement;
    canvas.removeEventListener("pointerdown", this.onPointerDown);
    canvas.removeEventListener("pointerup", this.onPointerUp);
    canvas.removeEventListener("pointermove", this.onPointerMove);
    canvas.removeEventListener("dblclick", this.onDoubleClick);
    this.setData([], []);
    this.sphere.dispose();
    this.ringGeometry.dispose();
    this.controls.dispose();
    this.renderer.dispose();
    canvas.remove();
  }

  private flyTo(id: string): void {
    const point = this.points.get(id);
    if (!point) return;
    const target = new THREE.Vector3(...point.position);
    const direction = this.camera.position.clone().sub(this.controls.target).normalize();
    const distance = Math.max(1.1, point.radius * 18);
    this.startFly(target.clone().add(direction.multiplyScalar(distance)), target);
  }

  private startFly(toPos: THREE.Vector3, toTarget: THREE.Vector3): void {
    this.fly = {
      start: performance.now(),
      fromPos: this.camera.position.clone(),
      toPos,
      fromTarget: this.controls.target.clone(),
      toTarget,
    };
    this.requestRender();
  }

  private buildLinks(): void {
    for (const child of [...this.group.children]) {
      if (child instanceof THREE.LineSegments) {
        this.group.remove(child);
        child.geometry.dispose();
        (child.material as THREE.Material).dispose();
      }
    }
    // Lines are plain or dashed (outside), and lit, ordinary or faded; the picked line is white.
    const buckets = new Map<string, { positions: number[]; colors: number[]; dashed: boolean; opacity: number }>();
    const put = (key: string, dashed: boolean, opacity: number, a: ScenePoint, b: ScenePoint, color: THREE.Color) => {
      let bucket = buckets.get(key);
      if (!bucket) buckets.set(key, (bucket = { positions: [], colors: [], dashed, opacity }));
      bucket.positions.push(...a.position, ...b.position);
      bucket.colors.push(color.r, color.g, color.b, color.r, color.g, color.b);
    };
    for (const link of this.links) {
      const a = this.end(link.source);
      const b = this.end(link.target);
      if (!a || !b || this.hidden.has(a.id) || this.hidden.has(b.id)) continue;
      const dashed = !!link.outside;
      const base = new THREE.Color(link.color ?? LINK_COLOR);
      if (this.isSelectedLink(link)) put("chosen", false, 1, a, b, LINK_SELECTED);
      else if (this.isLit(link)) put(`lit-${dashed}`, dashed, 1, a, b, base.lerp(LINK_SELECTED, 0.25));
      else if (this.focus) put(`faded-${dashed}`, dashed, FADED_OPACITY, a, b, base.multiplyScalar(0.35 + 0.65 * link.strength));
      else put(`plain-${dashed}`, dashed, dashed ? 0.75 : 0.8, a, b, base.multiplyScalar(0.35 + 0.65 * link.strength));
    }
    // Faded first, picked last, so the lit lines draw on top.
    const order = ["faded-false", "faded-true", "plain-false", "plain-true", "lit-false", "lit-true", "chosen"];
    for (const key of order) {
      const bucket = buckets.get(key);
      if (!bucket) continue;
      const geometry = new THREE.BufferGeometry();
      geometry.setAttribute("position", new THREE.Float32BufferAttribute(bucket.positions, 3));
      geometry.setAttribute("color", new THREE.Float32BufferAttribute(bucket.colors, 3));
      const material = bucket.dashed
        ? new THREE.LineDashedMaterial({ vertexColors: true, dashSize: 0.05, gapSize: 0.04, transparent: true, opacity: bucket.opacity })
        : new THREE.LineBasicMaterial({ vertexColors: true, transparent: true, opacity: bucket.opacity });
      const lines = new THREE.LineSegments(geometry, material);
      if (bucket.dashed) lines.computeLineDistances();
      this.group.add(lines);
    }
  }

  private end(id: string): ScenePoint | undefined {
    return id === MAP_CENTRE ? CENTRE_END : this.points.get(id);
  }

  private isSelectedLink(link: SceneLink): boolean {
    const chosen = this.selectedLink;
    return !!chosen && ((chosen.source === link.source && chosen.target === link.target)
      || (chosen.source === link.target && chosen.target === link.source));
  }

  private updateHalo(): void {
    const point = this.selected ? this.points.get(this.selected) : null;
    this.halo.visible = !!point;
    if (point) {
      this.halo.position.set(...point.position);
      this.halo.scale.setScalar(point.radius * 1.7);
    }
  }

  private requestRender(): void {
    if (this.disposed || this.frame) return;
    this.frame = requestAnimationFrame(this.renderFrame);
  }

  private renderFrame = (now: number): void => {
    this.frame = 0;
    let moving = false;
    if (this.fly) {
      const t = Math.min(1, (now - this.fly.start) / FLY_MS);
      const eased = t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
      this.camera.position.lerpVectors(this.fly.fromPos, this.fly.toPos, eased);
      this.controls.target.lerpVectors(this.fly.fromTarget, this.fly.toTarget, eased);
      if (t >= 1) this.fly = null;
      moving = true;
    }
    // update() returns true while damping is still easing the camera.
    if (this.controls.update()) moving = true;
    for (const child of this.group.children) {
      if (child.userData.ringFor) child.quaternion.copy(this.camera.quaternion);
    }
    this.renderer.render(this.scene, this.camera);
    this.emitLabels();
    if (moving) this.requestRender();
  };

  private emitLabels(): void {
    const width = this.container.clientWidth;
    const height = this.container.clientHeight;
    const ranked = [...this.points.values()]
      .filter((p) => !this.hidden.has(p.id))
      .sort((a, b) => Number(b.id === this.selected) - Number(a.id === this.selected)
        || Number(!this.isFaded(b.id)) - Number(!this.isFaded(a.id))
        || Number(b.id === this.hovered) - Number(a.id === this.hovered)
        || Number(!!b.outside) - Number(!!a.outside)
        || b.radius - a.radius);
    const labels: SceneLabel[] = [];
    const taken: { x: number; y: number; w: number }[] = [];
    const vector = new THREE.Vector3();
    for (const point of ranked) {
      if (labels.length >= MAX_LABELS) break;
      vector.set(...point.position).project(this.camera);
      if (vector.z > 1 || Math.abs(vector.x) > 1.05 || Math.abs(vector.y) > 1.05) continue;
      const x = ((vector.x + 1) / 2) * width;
      const y = ((1 - vector.y) / 2) * height;
      // Skip a label that would cover one already placed (the most important are placed first).
      const w = Math.min(220, point.label.length * 6.6 + 14);
      if (taken.some((t) => x < t.x + t.w && t.x < x + w && Math.abs(t.y - y) < LABEL_HEIGHT)) continue;
      taken.push({ x, y, w });
      labels.push({ id: point.id, label: point.label, x, y, outside: !!point.outside, selected: point.id === this.selected, faded: this.isFaded(point.id) });
    }
    this.callbacks.onLabels(labels);
  }

  private resize(): void {
    const width = Math.max(1, this.container.clientWidth);
    const height = Math.max(1, this.container.clientHeight);
    this.renderer.setSize(width, height, false);
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    this.requestRender();
  }

  private pick(event: PointerEvent | MouseEvent): string | null {
    const rect = this.renderer.domElement.getBoundingClientRect();
    const pointer = new THREE.Vector2(
      ((event.clientX - rect.left) / rect.width) * 2 - 1,
      -((event.clientY - rect.top) / rect.height) * 2 + 1,
    );
    this.raycaster.setFromCamera(pointer, this.camera);
    const visible = [...this.meshes.values()].filter((mesh) => mesh.visible);
    const hit = this.raycaster.intersectObjects(visible, false)[0];
    return hit ? String(hit.object.userData.id) : null;
  }

  /** The drawn link nearest the pointer on screen, within a few pixels. */
  private pickLink(event: PointerEvent | MouseEvent): LinkEnds | null {
    const rect = this.renderer.domElement.getBoundingClientRect();
    const x = event.clientX - rect.left;
    const y = event.clientY - rect.top;
    const project = (position: [number, number, number]) => {
      const v = new THREE.Vector3(...position).project(this.camera);
      return { x: ((v.x + 1) / 2) * rect.width, y: ((1 - v.y) / 2) * rect.height, behind: v.z > 1 };
    };
    let best: { link: SceneLink; distance: number } | null = null;
    for (const link of this.links) {
      const a = this.end(link.source);
      const b = this.end(link.target);
      if (!a || !b || this.hidden.has(a.id) || this.hidden.has(b.id)) continue;
      const p = project(a.position);
      const q = project(b.position);
      if (p.behind || q.behind) continue;
      const dx = q.x - p.x;
      const dy = q.y - p.y;
      const length = dx * dx + dy * dy || 1;
      const t = Math.max(0, Math.min(1, ((x - p.x) * dx + (y - p.y) * dy) / length));
      const distance = Math.hypot(x - (p.x + t * dx), y - (p.y + t * dy));
      if (distance <= LINK_PICK_PX && (!best || distance < best.distance)) best = { link, distance };
    }
    return best ? { source: best.link.source, target: best.link.target } : null;
  }

  private onPointerDown = (event: PointerEvent): void => {
    this.downAt = { x: event.clientX, y: event.clientY };
    this.fly = null;
  };

  private onPointerUp = (event: PointerEvent): void => {
    if (!this.downAt) return;
    const moved = Math.hypot(event.clientX - this.downAt.x, event.clientY - this.downAt.y);
    this.downAt = null;
    if (moved > 4) return;
    const id = this.pick(event);
    const link = id ? null : this.pickLink(event);
    if (link) {
      this.callbacks.onPickLink(link);
      return;
    }
    this.select(id);
    this.callbacks.onPick(id);
  };

  private onPointerMove = (event: PointerEvent): void => {
    if (event.buttons) return;
    const id = this.pick(event);
    const overLink = !id && !!this.pickLink(event);
    this.renderer.domElement.style.cursor = id || overLink ? "pointer" : "grab";
    if (id === this.hovered) return;
    this.hovered = id;
    this.callbacks.onHover(id);
    this.requestRender();
  };

  private onDoubleClick = (event: MouseEvent): void => {
    const id = this.pick(event);
    if (id) this.callbacks.onOpen(id);
  };
}
