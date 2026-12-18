"""Bounded, read-only observation of an already-running ROS 2 graph."""

from __future__ import annotations

import time
from typing import Any

from .errors import InputError, RunError
from .schema import TYPE_RE

CHECKER_NODE_NAME = "demo_doctor_checker"


def fmt_types(types: set[str]) -> str:
    safe = sorted({t if TYPE_RE.fullmatch(t) else "<unrecognized>" for t in types})
    return ", ".join(f"`{t}`" for t in safe) if safe else "`<none>`"


def fq_node(name: str, namespace: str) -> str:
    name = name.lstrip("/")
    ns = "/" + namespace.strip("/") if namespace.strip("/") else "/"
    return f"/{name}" if ns == "/" else f"{ns}/{name}"


def observed_nodes(node: Any, expected: str) -> bool:
    for name, namespace in node.get_node_names_and_namespaces():
        if fq_node(name, namespace) == expected:
            return True
    return False


def observed_topics(node: Any) -> dict[str, set[str]]:
    topics: dict[str, set[str]] = {}
    for name, types in node.get_topic_names_and_types():
        topics.setdefault(name, set()).update(types)
    return topics


def observed_action_servers(node: Any) -> dict[str, set[str]]:
    from rclpy.action import get_action_server_names_and_types_by_node

    servers: dict[str, set[str]] = {}
    try:
        nodes = list(node.get_node_names_and_namespaces())
    except Exception:
        return servers
    for name, namespace in nodes:
        try:
            pairs = get_action_server_names_and_types_by_node(node, name, namespace)
        except Exception:
            continue
        for action_name, types in pairs:
            servers.setdefault(action_name, set()).update(types)
    return servers


def count_new_samples(
    node: Any, topic_cls: Any, topic_name: str, min_samples: int, wait_s: float
) -> int:
    from rclpy.qos import (
        DurabilityPolicy,
        HistoryPolicy,
        QoSProfile,
        ReliabilityPolicy,
    )

    count = 0

    def _on_message(_msg: Any) -> None:
        nonlocal count
        count += 1

    # BEST_EFFORT + VOLATILE + KEEP_LAST(10) is compatible with both reliable
    # and best-effort, and with volatile or transient-local publishers. VOLATILE
    # also avoids replaying historical samples.
    qos = QoSProfile(
        depth=10,
        history=HistoryPolicy.KEEP_LAST,
        reliability=ReliabilityPolicy.BEST_EFFORT,
        durability=DurabilityPolicy.VOLATILE,
    )
    subscription = node.create_subscription(topic_cls, topic_name, _on_message, qos)
    try:
        deadline = time.monotonic() + wait_s
        while count < min_samples:
            remaining = deadline - time.monotonic()
            if remaining <= 0.0:
                break
            spin_once(node, timeout_sec=min(0.05, max(0.0, remaining)))
    finally:
        node.destroy_subscription(subscription)
    return count


def spin_once(node: Any, *, timeout_sec: float) -> None:
    import rclpy

    rclpy.spin_once(node, timeout_sec=timeout_sec)


def resolve_expected_types(checklist: dict[str, Any]) -> Any:
    try:
        from rosidl_runtime_py.utilities import get_interface, get_message
    except Exception as exc:
        raise RunError("ROS 2 message utilities are unavailable") from exc
    topic_type = checklist["expect"]["topic"]["type"]
    try:
        topic_cls = get_message(topic_type)
    except Exception as exc:
        raise InputError(f"expected topic type is not available: {topic_type}") from exc
    action = checklist["expect"]["action_server"]
    if action is not None:
        try:
            get_interface(action["type"])
        except Exception as exc:
            raise InputError(
                f"expected action type is not available: {action['type']}"
            ) from exc
    return topic_cls


def run_checklist(checklist: dict[str, Any], topic_cls: Any) -> dict[str, Any]:
    import rclpy
    from rclpy.node import Node

    expect = checklist["expect"]
    expected_node = expect["node"]
    topic_expect = expect["topic"]
    action_expect = expect["action_server"]

    rclpy.init(args=[])
    node = None
    try:
        node = Node(CHECKER_NODE_NAME)

        # ── Bounded discovery phase ──────────────────────────────
        deadline = time.monotonic() + checklist["discovery_grace_s"]
        node_seen = False
        topic_seen = False
        action_seen = False
        topic_types: set[str] = set()
        action_types: set[str] = set()

        while True:
            node_seen = observed_nodes(node, expected_node)
            topics = observed_topics(node)
            topic_seen = topic_expect["name"] in topics
            topic_types = topics.get(topic_expect["name"], set())
            if action_expect is not None:
                servers = observed_action_servers(node)
                action_seen = action_expect["name"] in servers
                action_types = servers.get(action_expect["name"], set())
            endpoints_present = (
                node_seen
                and topic_seen
                and (action_expect is None or action_seen)
            )
            if endpoints_present:
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0.0:
                break
            spin_once(node, timeout_sec=min(0.05, max(0.0, remaining)))

        # ── Evaluate node ─────────────────────────────────────────
        node_outcome = "present" if node_seen else "missing_node"
        node_observed = (
            "present" if node_seen else "not observed during discovery grace"
        )

        # ── Evaluate topic and fresh samples ──────────────────────
        sample_required = (
            topic_expect["min_samples"] if topic_expect["fresh_sample"] else 0
        )
        observed_samples: int | str = "not checked"
        sample_checked = False

        if not topic_seen:
            topic_outcome = "missing_topic"
            topic_observed = "not advertised during discovery grace"
        elif topic_expect["type"] not in topic_types:
            topic_outcome = "wrong_topic_type"
            topic_observed = f"advertised as {fmt_types(topic_types)}"
        elif not topic_expect["fresh_sample"]:
            topic_outcome = "present"
            topic_observed = (
                "advertised with expected type; fresh sample not requested"
            )
        else:
            sample_checked = True
            observed_count = count_new_samples(
                node,
                topic_cls,
                topic_expect["name"],
                topic_expect["min_samples"],
                checklist["sample_wait_s"],
            )
            observed_samples = observed_count
            if observed_count >= topic_expect["min_samples"]:
                topic_outcome = "new_samples_observed"
                topic_observed = (
                    "advertised with expected type; "
                    f"new samples observed: {observed_count}"
                )
            elif observed_count == 0:
                topic_outcome = "advertised_no_new_samples"
                topic_observed = (
                    "advertised with expected type; new samples observed: 0 "
                    "(no new samples within the bounded window)"
                )
            else:
                topic_outcome = "insufficient_new_samples"
                topic_observed = (
                    "advertised with expected type; "
                    f"new samples observed: {observed_count}; "
                    f"required: {topic_expect['min_samples']}"
                )

        # ── Evaluate optional action server ───────────────────────
        action_result = None
        if action_expect is not None:
            if not action_seen:
                action_outcome = "missing_action_server"
                action_observed = (
                    "not advertised as an action server during discovery grace"
                )
            elif action_expect["type"] not in action_types:
                action_outcome = "wrong_action_type"
                action_observed = (
                    f"action server present; observed type(s): "
                    f"{fmt_types(action_types)}"
                )
            else:
                action_outcome = "server_present"
                action_observed = "action server present with expected type"
            action_result = {
                "name": action_expect["name"],
                "type": action_expect["type"],
                "observed": action_observed,
                "outcome": action_outcome,
            }

        topic_pass = topic_outcome in ("present", "new_samples_observed")
        action_pass = (
            action_result is None or action_result["outcome"] == "server_present"
        )
        passed = (node_outcome == "present") and topic_pass and action_pass

        return {
            "passed": passed,
            "checks": {
                "node": {
                    "name": expected_node,
                    "observed": node_observed,
                    "outcome": node_outcome,
                },
                "topic": {
                    "name": topic_expect["name"],
                    "type": topic_expect["type"],
                    "fresh_sample": topic_expect["fresh_sample"],
                    "min_samples": sample_required,
                    "observed": topic_observed,
                    "outcome": topic_outcome,
                    "observed_samples": observed_samples,
                    "sample_checked": sample_checked,
                },
                "action_server": action_result,
            },
        }
    finally:
        if node is not None:
            try:
                node.destroy_node()
            except Exception:
                pass
        try:
            if rclpy.ok():
                rclpy.shutdown()
        except Exception:
            pass
