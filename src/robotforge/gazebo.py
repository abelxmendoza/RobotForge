"""Gazebo adapter with explicit capabilities rather than robot-name dispatch."""
from dataclasses import dataclass
from pathlib import Path
import math
import xml.etree.ElementTree as ET

from .description import RobotDescription
from .model import add
from .registry import ValidationError


@dataclass(frozen=True)
class DifferentialDrive:
    left_joints: tuple
    right_joints: tuple
    wheel_radius: float
    wheel_separation: float

    def validate(self, model):
        known = {joint.get("name") for joint in model.findall("joint")}
        assigned = self.left_joints + self.right_joints
        if not self.left_joints or not self.right_joints or len(set(assigned)) != len(assigned):
            raise ValidationError("Drive needs distinct left and right wheel joints")
        if not set(assigned) <= known:
            raise ValidationError("Drive references unknown wheel joints")
        for value in (self.wheel_radius, self.wheel_separation):
            if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
                raise ValidationError("Drive dimensions must be finite positive SI values")


def environment_model(path):
    """Load a static environment model directory as an SDF <model> element.

    Expects the sim-asset layout written by px4-autonomous-missions
    `tools/sim_asset.py scan-import` (model.sdf + asset_manifest.json), e.g. a
    metric SpAItial Echo-3 Mesh scan of a room. model://NAME/... URIs are
    rewritten to absolute file URIs so the world needs no GZ_SIM_RESOURCE_PATH.
    """
    import json
    base = Path(path).resolve()
    sdf_path, manifest_path = base / "model.sdf", base / "asset_manifest.json"
    if not sdf_path.is_file() or not manifest_path.is_file():
        raise ValidationError(f"Environment {base} needs model.sdf and asset_manifest.json")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except ValueError as error:
        raise ValidationError(f"Environment manifest is not JSON: {error}") from error
    if manifest.get("format") != "sim-asset-manifest":
        raise ValidationError("Environment manifest must be format sim-asset-manifest")
    model = ET.parse(sdf_path).getroot().find("model")
    if model is None:
        raise ValidationError("Environment model.sdf has no <model>")
    if (model.findtext("static") or "").strip() != "true":
        raise ValidationError("Environment must be a static model")
    name = model.get("name")
    for uri in model.findall(".//uri"):
        text = uri.text or ""
        if not text.startswith(f"model://{name}/"):
            raise ValidationError(f"Environment URI must stay inside its model: {text}")
        asset = (base / text[len(f"model://{name}/"):]).resolve()
        if not asset.is_relative_to(base) or not asset.is_file():
            raise ValidationError(f"Missing or invalid environment asset: {text}")
        uri.text = asset.as_uri()
    return model, manifest


def simulation_world(description, drive, package_paths=None, spawn_height=0.01, environment=None):
    """Preserve converted SDF, resolve local mesh assets and add drive/world systems.

    Does not infer a drive type from topology. Callers supply robot-specific wheel
    dimensions and joint assignments. Package assets must exist before simulation.
    `environment` optionally names a static scanned-environment model directory
    (see environment_model); the robot keeps its own spawn pose inside it.
    """
    env_model = environment_model(environment)[0] if environment is not None else None
    if type(spawn_height) not in (int, float) or not math.isfinite(spawn_height):
        raise ValidationError("Spawn height must be finite")
    converted = RobotDescription("sdf", description.export("sdf"), description.source)
    _, model = converted.root_and_model()
    drive.validate(model)
    for uri in model.findall(".//uri"):
        if (uri.text or "").startswith(("package://", "model://")):
            package, separator, relative = uri.text.split("://", 1)[1].partition("/")
            if not separator or package not in (package_paths or {}):
                raise ValidationError(f"Missing package path for {uri.text}")
            base = Path(package_paths[package]).resolve()
            asset = (base / relative).resolve()
            if not asset.is_relative_to(base) or not asset.is_file():
                raise ValidationError(f"Missing or invalid mesh asset: {uri.text}")
            uri.text = asset.as_uri()
    for plugin in model.findall("plugin"):
        if "DiffDrive" in plugin.get("name", ""):
            raise ValidationError("Model already has a drive plugin; remove it or use its native world")
    pose = model.find("pose")
    if pose is None:
        pose = add(model, "pose", "0 0 0 0 0 0")
    if pose.get("relative_to"):
        raise ValidationError("Spawn pose with relative_to needs explicit frame resolution")
    values = (pose.text or "0 0 0 0 0 0").split()
    if len(values) != 6:
        raise ValidationError("Spawn pose must use six Euler components")
    values[2] = str(float(values[2]) + spawn_height)
    pose.text = " ".join(values)
    plugin = add(model, "plugin", filename="gz-sim-diff-drive-system", name="gz::sim::systems::DiffDrive")
    for side, names in (("left", drive.left_joints), ("right", drive.right_joints)):
        for name in names:
            add(plugin, side + "_joint", name)
    for key, value in {"wheel_radius": drive.wheel_radius, "wheel_separation": drive.wheel_separation,
                       "topic": f"/model/{model.get('name')}/cmd_vel", "odom_topic": f"/model/{model.get('name')}/odometry",
                       "odom_publish_frequency": 30}.items():
        add(plugin, key, value)
    root = ET.Element("sdf", version="1.9")
    world = add(root, "world", name="robotforge")
    physics = add(world, "physics", name="default", type="ignored")
    add(physics, "max_step_size", 0.001)
    for system, name in (("physics", "Physics"), ("user-commands", "UserCommands"), ("scene-broadcaster", "SceneBroadcaster")):
        add(world, "plugin", filename=f"gz-sim-{system}-system", name=f"gz::sim::systems::{name}")
    ground = add(world, "model", name="ground")
    add(ground, "static", "true")
    link = add(ground, "link", name="ground_link")
    for kind in ("visual", "collision"):
        plane = add(add(add(link, kind, name=kind), "geometry"), "plane")
        add(plane, "normal", "0 0 1")
        add(plane, "size", "100 100")
    if env_model is not None:
        if env_model.get("name") in ("ground", model.get("name")):
            raise ValidationError("Environment model name clashes with the world")
        world.append(env_model)
    world.append(model)
    ET.indent(root)
    return ET.tostring(root, encoding="unicode") + "\n"
