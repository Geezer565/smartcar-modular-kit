"""Read odometry and lidar and print a forward-only driving preview (ROS 2 Humble)."""
import argparse
import math
import time

from .chassis import Ackermann
from .control import PursuitConfig
from .messages import LaserScan, Pose2D, Velocity, finite
from .mission import Event
from .runtime import RobotRuntime


def rotation(q):
    norm = math.hypot(q.x, q.y, q.z, q.w)
    if not math.isfinite(norm) or abs(norm - 1) > 0.02:
        raise ValueError("invalid orientation")
    x, y, z, w = (v / norm for v in (q.x, q.y, q.z, q.w))
    return (1-2*(y*y+z*z), 2*(x*y-z*w),
            2*(x*y+z*w), 1-2*(x*x+z*z), 1-2*(x*x+y*y))


def front_range(scan, mounting):
    """Closest front-sector hit in body coordinates for a horizontal 2D scan."""
    xx, xy, yx, yy, vertical = rotation(mounting.rotation)
    dx, dy = mounting.translation.x, mounting.translation.y
    finite(dx, dy, scan.angle_min, scan.angle_increment, scan.range_min, scan.range_max)
    if abs(vertical) < math.cos(math.radians(3)):
        raise ValueError("lidar plane tilted")
    step = abs(scan.angle_increment)
    if not 0 < step <= math.radians(10) or not 0 <= scan.range_min < scan.range_max:
        raise ValueError("invalid scan geometry")
    nearest = math.inf
    headings = []
    half = math.pi / 4
    for i, r in enumerate(scan.ranges):
        a = scan.angle_min + i * scan.angle_increment
        c, s = math.cos(a), math.sin(a)
        ux, uy = xx*c + xy*s, yx*c + yy*s
        heading = math.atan2(uy, ux)
        if abs(heading) <= half + step:
            headings.append(heading)
            if r != math.inf and not (0 < r and scan.range_min <= r <= scan.range_max):
                raise ValueError("invalid front return")
        if math.isfinite(r) and 0 < r and scan.range_min <= r <= scan.range_max:
            x, y = dx + r*ux, dy + r*uy
            if abs(math.atan2(y, x)) <= half:
                nearest = min(nearest, math.hypot(x, y))
    headings.sort()
    if (not headings or headings[0] > -half + step/2 or headings[-1] < half - step/2
            or any(b-a > 1.2*step for a, b in zip(headings, headings[1:]))):
        raise ValueError("scan does not cover the front sector")
    return nearest


def stamp(header):
    return header.stamp.sec + header.stamp.nanosec * 1e-9


class Preview:
    def __init__(self, wheelbase):
        self.chassis = Ackermann(wheelbase=wheelbase)
        self.runtime = None
        self.frames = None
        self.last_tick = None

    def step(self, odom, scan, mounting, now, elapsed):
        p = odom.pose.pose
        frames = (odom.header.frame_id, odom.child_frame_id, scan.header.frame_id)
        if not all(frames) or (self.frames and self.frames != frames):
            raise ValueError("missing or changed coordinate frame; restart after checking frames")
        xx, _, yx, _, _ = rotation(p.orientation)
        pose = Pose2D(p.position.x, p.position.y, math.atan2(yx, xx))
        for name, header in (("odom", odom.header), ("scan", scan.header)):
            t = stamp(header)
            if t <= 0 or not 0 <= now - t <= 0.3:
                raise ValueError(name + " timestamp stale or ahead")
        nearest = front_range(scan, mounting)
        if self.runtime is None:
            self.frames = frames
            # A fixed local goal one metre forward and 25 cm left of the first pose.
            c, s = math.cos(pose.yaw), math.sin(pose.yaw)
            path = [(pose.x, pose.y), (pose.x+c-0.25*s, pose.y+s+0.25*c)]
            self.runtime = RobotRuntime(path, PursuitConfig(cruise_speed=0.15))
            self.runtime.event(Event.ARM)
            self.runtime.event(Event.START)
        dt = 0.05 if self.last_tick is None else min(0.5, max(0.001, elapsed-self.last_tick))
        self.last_tick = elapsed
        # For this forward-only preview, the nearest front return is sufficient.
        reduced = LaserScan((nearest,), 0.0, 1.0, stamp(scan.header))
        result = self.runtime.step(pose, pose_stamp=stamp(odom.header), scan=reduced, now=now, dt=dt)
        cmd = result.result.command
        speed, angle = self.chassis.convert(cmd)
        reason = result.state if result.result.reason == "disabled" else result.result.reason
        return (f"{reason} | pose=({pose.x:.2f},{pose.y:.2f}) m | "
                f"front={nearest:.2f} m | preview_v={speed:.3f} m/s | "
                f"yaw_rate={cmd.yaw_rate:+.3f} rad/s | steering={math.degrees(angle):+.1f} deg")


def main():
    import rclpy
    from nav_msgs.msg import Odometry
    from rclpy.executors import ExternalShutdownException
    from rclpy.node import Node
    from rclpy.qos import qos_profile_sensor_data
    from rclpy.time import Time
    from rclpy.utilities import remove_ros_args
    from sensor_msgs.msg import LaserScan as ScanMsg
    from geometry_msgs.msg import Transform
    from tf2_ros import Buffer, TransformException, TransformListener

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheelbase", type=float, required=True, help="wheelbase in metres")
    parser.add_argument("--odom", default="/odom")
    parser.add_argument("--scan", default="/scan")
    parser.add_argument("--mount", type=float, nargs=3, metavar=("X_M", "Y_M", "YAW_DEG"),
                        help="measured upright lidar pose in the odometry child frame; overrides TF")
    args = parser.parse_args(remove_ros_args()[1:])
    preview = Preview(args.wheelbase)
    manual = None
    if args.mount is not None:
        x, y, yaw = args.mount
        finite(x, y, yaw)
        manual = Transform()
        manual.translation.x, manual.translation.y = x, y
        manual.rotation.z = math.sin(math.radians(yaw)/2)
        manual.rotation.w = math.cos(math.radians(yaw)/2)

    rclpy.init()
    node = Node("smartcar_readonly_preview")
    odom = scan = None
    odom_rx = scan_rx = -math.inf

    def on_odom(msg):
        nonlocal odom, odom_rx
        odom, odom_rx = msg, time.monotonic()

    def on_scan(msg):
        nonlocal scan, scan_rx
        scan, scan_rx = msg, time.monotonic()

    node.create_subscription(Odometry, args.odom, on_odom, qos_profile_sensor_data)
    node.create_subscription(ScanMsg, args.scan, on_scan, qos_profile_sensor_data)
    tf = Buffer()
    listener = TransformListener(tf, node) if manual is None else None
    next_tick = next_print = 0.0
    last_status = None
    try:
        while rclpy.ok():
            rclpy.spin_once(node, timeout_sec=0.05)
            elapsed = time.monotonic()
            if elapsed < next_tick:
                continue
            next_tick = elapsed + 0.05
            try:
                if odom is None or elapsed - odom_rx > 0.3:
                    raise ValueError("waiting for fresh odometry")
                if scan is None or elapsed - scan_rx > 0.3:
                    raise ValueError("waiting for fresh lidar")
                mount = manual
                if mount is None:
                    mount = tf.lookup_transform(odom.child_frame_id, scan.header.frame_id,
                                                Time.from_msg(scan.header.stamp)).transform
                line = preview.step(odom, scan, mount, node.get_clock().now().nanoseconds * 1e-9, elapsed)
            except (ValueError, TransformException) as error:
                if preview.runtime is not None:
                    preview.runtime.safety.previous = Velocity()
                line = f"hold | preview_v=0.000 m/s | steering=+0.0 deg | {error}"
            status = line.partition(" |")[0]
            if elapsed >= next_print or status != last_status:
                print(line, flush=True)
                next_print, last_status = elapsed + 0.25, status
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        del listener
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
