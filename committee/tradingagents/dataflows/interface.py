"""Disable outbound tool routing in the public, date-locked replay."""


def route_to_vendor(*args, **kwargs):
    raise RuntimeError("No market-data vendor is connected. Use the frozen evidence packet.")
