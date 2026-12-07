"""Humble integration check with synthetic topics, local discovery and no hardware."""
import math
import os
import queue
import signal
import subprocess
import sys
import threading
import time

# Isolate the fixture from normal deployments.
os.environ.update(ROS_LOCALHOST_ONLY="1", ROS_DOMAIN_ID="97")
import rclpy
from geometry_msgs.msg import TransformStamped
from nav_msgs.msg import Odometry
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import LaserScan
from tf2_ros import StaticTransformBroadcaster


def main():
    rclpy.init()
    node = rclpy.create_node("preview_fixture")
    odom_topic, scan_topic = "/fixture/odom", "/fixture/scan"
    opub = node.create_publisher(Odometry, odom_topic, qos_profile_sensor_data)
    spub = node.create_publisher(LaserScan, scan_topic, qos_profile_sensor_data)
    odom = Odometry()
    odom.header.frame_id, odom.child_frame_id = "test_odom", "test_base"
    odom.pose.pose.orientation.w = 1.0
    scan = LaserScan()
    scan.header.frame_id = "test_laser"
    scan.range_min, scan.range_max = 0.05, 10.0
    scan.angle_min, scan.angle_increment = -math.pi, math.pi/180
    scan.angle_max = math.pi - scan.angle_increment
    scan.ranges = [4.0] * 360
    tf = TransformStamped()
    tf.header.stamp = node.get_clock().now().to_msg()
    tf.header.frame_id, tf.child_frame_id = "test_base", "test_laser"
    tf.transform.rotation.w = 1.0
    broadcaster = StaticTransformBroadcaster(node)
    broadcaster.sendTransform(tf)

    proc = subprocess.Popen([sys.executable, "-m", "smartcar_kit.ros_preview",
                             "--wheelbase", "0.2", "--odom", odom_topic, "--scan", scan_topic],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    lines = queue.Queue()
    def read_output():
        for line in proc.stdout:
            lines.put(line.strip())
    threading.Thread(target=read_output, daemon=True).start()

    def expect(prefix, scan_active=True, stamp_offset=0):
        last = ""
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            now = node.get_clock().now().to_msg()
            odom.header.stamp = now
            opub.publish(odom)
            if scan_active:
                scan.header.stamp = node.get_clock().now().to_msg()
                scan.header.stamp.sec += stamp_offset
                spub.publish(scan)
            rclpy.spin_once(node, timeout_sec=0.025)
            while not lines.empty():
                last = lines.get_nowait()
                if last.startswith(prefix):
                    print(last, flush=True)
                    return last
            if proc.poll() is not None:
                break
        raise AssertionError(f"Expected {prefix!r}, last output {last!r}")

    try:
        clear = expect("ok |")
        assert "steering=+" in clear and "steering=+0.0" not in clear
        names = node.get_publisher_names_and_types_by_node("smartcar_readonly_preview", "/")
        assert all(topic in ("/rosout", "/parameter_events") for topic, _ in names), names
        scan.ranges[180] = 0.15
        assert "preview_v=0.000" in expect("obstacle |")
        assert "preview_v=0.000" in expect("hold |", scan_active=False)
        scan.ranges[180] = 4.0
        expect("ok |")
        held = expect("hold |", stamp_offset=-1)
        assert "timestamp stale" in held, held
    finally:
        if proc.poll() is None:
            proc.send_signal(signal.SIGINT)
        proc.wait(timeout=8)
        node.destroy_node()
        rclpy.try_shutdown()
    assert proc.returncode == 0, proc.returncode


if __name__ == "__main__":
    main()
