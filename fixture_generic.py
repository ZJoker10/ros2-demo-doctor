#!/usr/bin/env python3
"""Tiny generic ROS 2 fixture for ROS 2 Demo Doctor.

Healthy mode:
  * node ``/demo_doctor_fixture``
  * advertises ``/demo_doctor/state`` (``std_msgs/msg/String``) and publishes
    a new message every 0.1 s
  * offers action server ``/demo_doctor_action``
    (``example_interfaces/action/Fibonacci``), which is never exercised

Broken mode:
  * same node, advertised topic, and action server
  * deliberately publishes no messages on ``/demo_doctor/state``

``--startup-delay-s`` delays node creation to exercise the checker's bounded
discovery grace period. The fixture is a simulation-only stand-in and does not
control hardware.
"""

from __future__ import annotations

import argparse
import math
import time

import rclpy
from example_interfaces.action import Fibonacci
from rclpy.action import ActionServer
from rclpy.node import Node
from std_msgs.msg import String

NODE_NAME = "demo_doctor_fixture"
STATE_TOPIC = "/demo_doctor/state"
ACTION_NAME = "/demo_doctor_action"


class GenericFixture(Node):
    def __init__(self, *, mode: str) -> None:
        super().__init__(NODE_NAME)
        self._mode = mode
        self._counter = 0
        self._publisher = self.create_publisher(String, STATE_TOPIC, 10)
        self._action_server = ActionServer(
            self,
            Fibonacci,
            ACTION_NAME,
            self._execute_callback,
        )
        self._timer = None
        if mode == "healthy":
            # 10 Hz publishing. The publisher exists even in broken mode, so the
            # topic is advertised in both modes.
            self._timer = self.create_timer(0.1, self._on_timer)

    def _on_timer(self) -> None:
        self._counter += 1
        self._publisher.publish(String(data=f"fixture tick {self._counter}"))

    def _execute_callback(self, goal_handle):
        # The checker never sends goals. If some other client does, fail safely.
        goal_handle.abort()
        return Fibonacci.Result()


def _bounded_delay(raw: str) -> float:
    try:
        value = float(raw)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("startup delay must be a number") from exc
    if not math.isfinite(value) or value < 0.0 or value > 10.0:
        raise argparse.ArgumentTypeError("startup delay must be within 0..10 seconds")
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Tiny generic Demo Doctor fixture")
    parser.add_argument("--mode", choices=("healthy", "broken"), default="healthy")
    parser.add_argument("--startup-delay-s", type=_bounded_delay, default=0.0)
    args = parser.parse_args(argv)

    if args.startup_delay_s > 0.0:
        time.sleep(args.startup_delay_s)

    rclpy.init(args=[])
    node = GenericFixture(mode=args.mode)
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
