"""Deprecated compatibility shim for the frozen v2 public server.

This module remains only so older internal references do not break while the
public candidate layer is retired. New code should use `v2_public_server.py`.
"""

from .v2_public_server import FpgaMcpV2PublicServer


class FpgaMcpV2PublicCandidateServer(FpgaMcpV2PublicServer):
    """Compatibility alias for the retired public-candidate server name."""


__all__ = ["FpgaMcpV2PublicCandidateServer"]
