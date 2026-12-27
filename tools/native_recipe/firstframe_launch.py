"""Offline launch evidence checks. No recorded event grants permission for I/O."""
from __future__ import annotations

APP_SHA = "d2d721f76d49a7104482ede1b8af6067d95feecc8c77b7433c051a1f2ccff06f"
SCHEDULE = (
    (5, "main", "interchip_transfer_user_init"),
    (14, "main", "MWF_Init"),
    (53, 2, "InfraMediaConfig_Init"),
    (54, 2, "mcmn_init"),
    (55, 2, "InfraFsys_Init"),
    (66, 2, "InfraMediaMount_Init"),
    (67, 2, "InfraMediaDetect_Init"),
    (131, 15, "Application_System_Init"),
)


def _require(actual, expected, field):
    if type(actual) is not type(expected) or actual != expected:
        raise ValueError("invalid imaging launch observation: " + field)


def verify(report):
    """Require the canonical 2.53 CPU observation before an in-memory host continuation.

    Does not open a file, contact a camera, or prove IPC, mount readiness or ISP completion.
    The active harness itself must produce report. Archives cannot trigger a continuation.
    """
    _require(type(report), dict, "report")
    _require(set(report), {"application", "bootin_im_argc", "requests", "order", "joined",
                           "observations", "group15_join_returned", "fault"}, "report keys")
    for key, expected in (("bootin_im_argc", 10), ("requests", 133), ("fault", ""),
                          ("order", [1, 2, 4]), ("joined", [1, 2, 4]),
                          ("group15_join_returned", False)):
        _require(report.get(key), expected, key)
    for key in ("order", "joined"):
        for value, expected in zip(report[key], (1, 2, 4)):
            _require(value, expected, key)
    rows = report.get("observations")
    _require(type(rows), list, "observations")
    _require(len(rows), len(SCHEDULE), "observations")
    for row, (index, group, name) in zip(rows, SCHEDULE):
        _require(type(row), dict, "observation")
        _require(set(row), {"request", "group", "name"}, "observation keys")
        _require(row.get("request"), index, "request")
        _require(row.get("group"), group, "group")
        _require(row.get("name"), name, "name")
    event = report.get("application")
    _require(type(event), dict, "application")
    yes = ("application_requested", "application_init_entered", "application_init_returned",
           "thread_created", "application_thread_entered", "icdt_init_entered",
           "icdt_init_returned", "icdt_thread_created", "icdt_receive_called")
    no = ("physical", "camera_io", "natural_worker", "platform_ipc", "media_ready",
          "application_thread_returned", "ux_returned", "icdt_receive_returned")
    values = (
        ("event", "Application_System_Init"), ("request", 131), ("app_sha256", APP_SHA),
        ("provider", "host"), ("hardware_acceptance", "pending"),
        # 1131 is the opaque AppFw thread id furnished by this host model.
        ("application_init_result", 1131), ("last_native_call", "uxengine_init2"),
        ("icdt_receive_queue", 0x0282078F), ("icdt_request", 5), ("icdt_init_result", 0),
        ("icdt_last_native_call", "osal_rcv_msg_tmo"),
    )
    _require(set(event), set(yes + no) | {key for key, _ in values}, "application keys")
    for key in yes + no:
        _require(event.get(key), key in yes, key)
    for key, expected in values:
        _require(event.get(key), expected, key)
