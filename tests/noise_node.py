#!/usr/bin/env python3
"""Unrelated node used only to test receipt scrubbing."""
from __future__ import annotations

import os
import sys

import rclpy
from rclpy.node import Node
from std_msgs.msg import String


class NoiseNode(Node):
    def __init__(self) -> None:
        super().__init__("private_noise_node")
        self._publisher = self.create_publisher(String, "/private_local_noise", 10)
        self._canary = os.environ.get("DEMO_DOCTOR_PRIVATE_CANARY", "")
        self.create_timer(0.05, self._tick)
        print("noise-ready", flush=True)

    def _tick(self) -> None:
        self._publisher.publish(String(data=self._canary))


def main() -> int:
    rclpy.init(args=[])
    node = NoiseNode()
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
