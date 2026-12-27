"""Independent oracle for this fixed 17-use workload and the CPU clear case.

Only compare after both parties have reported independently. This table
describes expected control flow, not a source of observations or credit.
"""


def schedule(case):
    head = [2, 3, 11, 3, 12, 3, 13]
    full = [3, 4, 5, 6, 8, 9]
    first = [3, 4, 7, 8, 9]
    held = [3, 4, 8, 9]
    first_six = head + full + first + held
    fence = [3, 10, 9]
    rest = {
        "forced": [2, 11, 12, 13] + 14 * [14],
        "stable": first_six + 11 * held,
        "reset": first_six + fence + full[1:] + first + 9 * held,
        "loss": first_six + full + first + 9 * held,
        "vanish": first_six + [3, 4, 128 | 8],
        "changed": first_six + [3, 4, 128 | 8],
        "bad-barrier": first_six + fence,
        "old-completion": first_six + fence + [4, 5, 6],
        "old-end": first_six + held,
        "clear": [],
    }
    return bytes(rest[case] + [0])


def verify(case, ops, counters, confirmed):
    if type(ops) is not bytes or ops != schedule(case):
        raise ValueError("unexpected transaction sequence")
    if (len(counters) != 6 or any(type(v) is not int or v < 0 for v in counters) or
            type(confirmed) is not int or confirmed < 0):
        raise ValueError("invalid observation type")
    ordinary = sum(ops.count(i) for i in range(11, 15))
    # A rejected terminal 0x88 does not count as an action. An old response
    # to a real terminal operation counts only on the receiver side.
    monitored = ops.count(8)
    resets = int(case in ("reset", "old-completion", "bad-barrier"))
    losses = int(case in ("loss", "vanish"))
    pending = int(case in ("vanish", "changed", "old-completion"))
    if tuple(counters) != (ordinary, monitored, ops.count(5), resets, losses, pending):
        raise ValueError("receiver counters disagree with transaction sequence")
    if confirmed != ordinary + monitored - int(case == "old-end"):
        raise ValueError("confirmed count disagrees with receiver actions")
    expected = 0 if case == "clear" else 17 if case in ("forced", "stable", "reset", "loss") else 6
    if confirmed != expected:
        raise ValueError("wrong termination point")


def accounting(ops):
    # Request and reply body lengths, independent of the channel helpers.
    # A refused transfer has only a reply tag. Only op 8 can fail here.
    lengths = {0: 0, 2: 12, 3: 4, 4: 60, 5: 1620, 6: 32, 7: 1652,
               8: 64, 9: 4, 10: 32, 11: 1620, 12: 1620, 13: 1620, 14: 1620, 136: 28}
    return sum(lengths[op] + 34 for op in ops)
