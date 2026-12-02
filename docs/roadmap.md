# Roadmap

1. Expand registry v1 with relationship validation, component revisions, provenance, and migration policy.
2. Add local CAD/datasheet assets with hashes, units, and source metadata.
3. Evaluate FreeCAD/RobotCAD import/export against documented sample files.
4. Generate URDF/Xacro with link-tree, units, joint, and inertia checks.
5. Verify ROS 2 Humble / Gazebo Harmonic bridge support in a reproducible environment; generate Omega1 from measured data, spawn it, command motion, and assert odometry displacement.
6. Add FastAPI, React, and Three.js workspace after simulation acceptance.
7. Expand sensors, actuators, revisions, and assembly relationships.
8. Expose validated engineering operations through MCP.

First simulation acceptance: a clean environment can generate the model, spawn Omega1, send a velocity command, and observe displacement with documented commands and tests.


## Darkstar Robotics integration

The first ecosystem milestone is the living-room world in RealmForge XR. The RobotForge foundation contributes measured Omega1 registry data, reproducible URDF/SDF, and motion acceptance evidence. The RobotForge app owns robot editing and simulation launch. Keep source and calibration provenance on robot revisions so the same model can be exercised against the RealmForge world geometry. Later ground robots, humanoids and drones will have motion-specific validation.

- [Shared Darkstar Robotics plan](https://github.com/abelxmendoza/RobotForge-Hackathon/blob/main/docs/superpowers/plans/2026-11-29-darkstar-robotics.md)
- Scanned-environment input is available: a static Echo-3 Mesh room model can be inlined into the drive world (`simulation_world(..., environment=...)`, see [simulation.md](simulation.md#scanned-environments-echo-3-mesh)). It is a candidate source for the living-room world alongside the RealSense capture plan.
- [Living-room capture plan](https://github.com/abelxmendoza/RobotForge-Hackathon/blob/main/docs/superpowers/plans/2026-11-29-realsense-lingbot-map.md)
