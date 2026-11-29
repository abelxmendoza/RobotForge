"""Omega-Code movement WebSocket for the RobotForge Gazebo prototype."""
import argparse
import asyncio
import json
import shutil
import subprocess

from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed

VELOCITIES = {
    "move-up": (0.35, 0), "move-down": (-0.35, 0),
    "move-left": (0, 1.5), "move-right": (0, -1.5),
    "move-stop": (0, 0), "stop": (0, 0),
}
TOPIC = "/model/omega1_prototype/cmd_vel"
PWM_MAX = 4095


async def publish_twist(linear, angular):
    process = await asyncio.create_subprocess_exec(
        "gz", "topic", "-t", TOPIC, "-m", "gz.msgs.Twist",
        "-p", f"linear: {{x: {linear}}}, angular: {{z: {angular}}}",
        stdout=asyncio.subprocess.DEVNULL,
    )
    try:
        if await asyncio.wait_for(process.wait(), timeout=4):
            raise OSError("Gazebo rejected the velocity command")
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()


def number(value, maximum):
    if type(value) not in (int, float) or not 0 <= value <= maximum:
        raise ValueError(f"Expected a number between 0 and {maximum}")
    return value


class Controller:
    def __init__(self, publish=publish_twist):
        self.publish = publish
        self.owner = asyncio.Lock()

    async def handle(self, socket):
        if socket.request.path != "/ws/movement":
            await socket.close(1008, "Only /ws/movement is available")
            return
        if self.owner.locked():
            await socket.close(1008, "Omega1 already has a controller")
            return
        async with self.owner:
            await self.session(socket)

    async def session(self, socket):
        speed = 1200
        direction = None
        deadline = None
        moving = False

        async def drive(command, pwm):
            nonlocal moving
            linear, angular = VELOCITIES[command]
            moving = moving or bool(pwm and (linear or angular))
            await self.publish(linear * pwm / PWM_MAX, angular * pwm / PWM_MAX)
            moving = bool(pwm and (linear or angular))

        async def send(**data):
            await socket.send(json.dumps(data))

        try:
            await send(type="welcome", service="movement", status="connected",
                       protocol="robotforge-gazebo", speed=speed)
            while True:
                try:
                    timeout = None if deadline is None else max(0, deadline - asyncio.get_running_loop().time())
                    raw = await asyncio.wait_for(socket.recv(), timeout) if timeout is not None else await socket.recv()
                except asyncio.TimeoutError:
                    await drive("stop", 0)
                    direction, deadline = None, None
                    continue
                command = ""
                try:
                    data = json.loads(raw)
                    if not isinstance(data, dict):
                        raise ValueError("Expected a JSON command object")
                    if data.get("type") == "ping":
                        await send(type="pong", ts=data.get("ts"))
                        continue
                    command = data.get("command")
                    if not isinstance(command, str):
                        raise ValueError("Expected a command string")
                    if command == "status":
                        await send(type="status", speed=speed, simulation="robotforge-gazebo",
                                   movementV2={"enabled": False})
                        continue
                    if command in VELOCITIES:
                        if command in ("stop", "move-stop"):
                            await drive("stop", 0)
                            direction, deadline = None, None
                        else:
                            duration = number(data.get("durationMs", 0), 30000)
                            pwm = number(data.get("speed", speed), PWM_MAX)
                            await drive(command, pwm)
                            direction = command
                            deadline = asyncio.get_running_loop().time() + duration / 1000 if duration else None
                    elif command in ("set-speed", "increase-speed", "decrease-speed"):
                        if command == "set-speed":
                            next_speed = number(data.get("value", data.get("speed")), PWM_MAX)
                        else:
                            step = 400 if command == "increase-speed" else -400
                            next_speed = min(PWM_MAX, max(0, speed + step))
                        if direction is not None:
                            await drive(direction, next_speed)
                        speed = next_speed
                    else:
                        raise ValueError("Command unavailable on this drive-only simulation")
                    await send(type="ack", action=command, status="ok", speed=speed)
                except (ValueError, OSError, asyncio.TimeoutError) as error:
                    await send(type="ack", action=command, status="error", error=str(error) or "Gazebo command timed out")
        except ConnectionClosed:
            pass
        finally:
            if moving:
                await drive("stop", 0)


async def run(origin, port):
    controller = Controller()
    async with serve(controller.handle, "localhost", port, origins=[origin],
                     max_size=8192, ping_interval=5, ping_timeout=5):
        print(f"Omega1 simulation controller on ws://localhost:{port}/ws/movement ({origin})", flush=True)
        await asyncio.Future()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", default="http://localhost:3000", help="Exact browser origin of Omega-Code")
    parser.add_argument("--port", type=int, default=8000, help="Loopback WebSocket port")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    if not shutil.which("gz"):
        parser.error("Install Gazebo Harmonic and make gz available on PATH")
    try:
        topics = subprocess.run(["gz", "topic", "-l"], capture_output=True, text=True, check=True, timeout=5)
    except (OSError, subprocess.SubprocessError) as error:
        parser.error(f"Could not discover Gazebo topics: {error}")
    if TOPIC.replace("/cmd_vel", "/odometry") not in topics.stdout.splitlines():
        parser.error("Start the RobotForge Omega1 Gazebo world first, using the same GZ_PARTITION")
    try:
        asyncio.run(run(args.origin, args.port))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
