#!/usr/bin/env python3
import rospy
from sensor_msgs.msg import LaserScan
import numpy as np
import time
import requests
from collections import defaultdict

# ============ PARAMETERS ============
NOMINAL_DISTANCE     = 144.0   # mm - nominal thickness
THICKNESS_TOLERANCE  = 2.0    # mm
CRACK_THRESHOLD      = 10.0    # mm jump
MIN_CRACK_WIDTH      = 2.0     # mm (min gap untuk consider crack)

# ============ SERVER CONFIG ============
API_URL = "http://trackeye.local:3001/api/save_inspection"

# ============ GLOBALS ============
scan_buffer = []          # buffer of recent scans
scan_points = None        # Nx3: [x_rot, y_rot, distance_mm]
problem_detected = False
current_problem_severity = 0.0
problem_type_label = "normal"

# ============ SEND TO BACKEND ============
def send_to_server(thickness_mm, status, severity, problem_type, details):
    payload = {
        "thickness_mm": thickness_mm,
        "status": status,
        "severity": severity,
        "problem_type": problem_type,
        "details": details
    }
    try:
        r = requests.post(API_URL, json=payload, timeout=1)
        print(f"[SEND] code: {r.status_code}")
    except Exception as e:
        print("[ERROR] send_to_server:", e)

# ============ PROBLEM DETECTION ============
def detect_problems(x_points, distances):
    """
    x_points : 1D np.array (profile sepanjang rail)
    distances: 1D np.array (thickness in mm)
    return: (problem_type, severity)
    """
    if len(distances) < 5:
        return "insufficient", 0.0

    problems = []

    # overall thinning / thickening
    mean_distance = np.mean(distances)
    overall_dev = abs(mean_distance - NOMINAL_DISTANCE)
    if overall_dev > THICKNESS_TOLERANCE:
        ptype = "thinning" if mean_distance > NOMINAL_DISTANCE else "thickening"
        severity = min(overall_dev / THICKNESS_TOLERANCE, 3.0)
        problems.append((ptype, severity))

    # localized cracks (sudden jump)
    sorted_idx = np.argsort(x_points)
    x_sorted = x_points[sorted_idx]
    d_sorted = distances[sorted_idx]

    for i in range(1, len(x_sorted)):
        dx = abs(x_sorted[i] - x_sorted[i-1])
        if dx >= MIN_CRACK_WIDTH and dx < 20:  # 20mm sebagai max window
            diff = abs(d_sorted[i] - d_sorted[i-1])
            if diff > CRACK_THRESHOLD:
                severity = min(diff / CRACK_THRESHOLD, 3.0)
                problems.append(("crack", severity))

    if problems:
        problems.sort(key=lambda x: x[1], reverse=True)
        return problems[0]

    return "normal", 0.0

# ============ ROS CALLBACK ============
def callback(scan):
    global scan_points, scan_buffer, problem_detected, current_problem_severity, problem_type_label

    # 1) ambil raw ranges + angle
    angles = np.linspace(scan.angle_min, scan.angle_max, len(scan.ranges))
    ranges = np.array(scan.ranges)

    valid_mask = np.isfinite(ranges) & (ranges > 0) & (ranges < scan.range_max)
    ranges = ranges[valid_mask]
    angles = angles[valid_mask]

    if len(ranges) < 5:
        return

    # 2) meter -> mm
    ranges_mm = ranges * 1000.0

    # window third rail (boleh tweak)
    mask = (ranges_mm >= 80) & (ranges_mm <= 200)
    if np.sum(mask) < 5:
        return

    ranges_mm = ranges_mm[mask]
    angles    = angles[mask]

    print(f"[CB] raw points: {len(scan.ranges)}")
    print(f"[CB] valid points: {len(ranges_mm)}")

    # 3) statistical filter
    if len(ranges_mm) > 5:
        m, s = np.mean(ranges_mm), np.std(ranges_mm)
        stat_mask = (ranges_mm >= m - 2*s) & (ranges_mm <= m + 2*s)
        before = len(ranges_mm)
        ranges_mm = ranges_mm[stat_mask]
        angles    = angles[stat_mask]
        print(f"[CB] stat filter: {before} -> {len(ranges_mm)} points")

    # 4) polar -> cartesian
    x = ranges_mm * np.cos(angles)
    y = ranges_mm * np.sin(angles)

    # rotate 90 degree untuk align dengan rail axis
    theta = -np.pi / 2.0
    x_rot = x * np.cos(theta) - y * np.sin(theta)
    y_rot = x * np.sin(theta) + y * np.cos(theta)

    if x_rot.size == 0:
        return

    # 5) simpan dalam buffer
    points = np.column_stack((x_rot, y_rot, ranges_mm))  # [x_rot, y_rot, d_mm]
    scan_buffer.append(points)
    if len(scan_buffer) > 5:
        scan_buffer.pop(0)

    all_points = np.vstack(scan_buffer)
    print(f"[CB] buffer total points: {all_points.shape[0]}")

    # 6) bin + filter
    grouped = defaultdict(list)
    for i, p in enumerate(all_points):
        key = (round(p[0]/5)*5, round(p[1]/5)*5)  # group 5mm
        grouped[key].append(i)

    keep = []
    for _, idxs in grouped.items():
        if len(idxs) >= 2:
            keep.extend(idxs)

    if keep:
        all_points = all_points[keep]

    print(f"[CB] after bin filter: {all_points.shape[0]} points")

    scan_points = all_points.T  # shape: 3 x N

    if scan_points.shape[1] > 5:
        x_profile = scan_points[0]
        d_profile = scan_points[2]

        # detect problem
        ptype, sev = detect_problems(x_profile, d_profile)
        current_problem_severity = float(sev)
        problem_detected = sev > 0.5
        problem_type_label = ptype

        mean_dist = float(np.mean(d_profile))  # thickness_mm

        status = "DEFECT" if sev > 1.0 else "OK"
        details = f"type={ptype}, mean={mean_dist:.1f}mm, severity={sev:.2f}"

        send_to_server(
            thickness_mm=mean_dist,
            status=status,
            severity=current_problem_severity,
            problem_type=problem_type_label,
            details=details
        )

        # debug print kat terminal
        print(f"[LIDAR] thickness={mean_dist:.1f}mm status={status} severity={sev:.2f} type={ptype}")

# ============ MAIN ============
if __name__ == "__main__":
    rospy.init_node("third_rail_inspection_rest")

    rospy.Subscriber("/scan", LaserScan, callback, queue_size=1)

    print("[LIDAR] Node started. Sending data to", API_URL)

    try:
        rospy.spin()
    except KeyboardInterrupt:
        print("Shutting down LIDAR node")
