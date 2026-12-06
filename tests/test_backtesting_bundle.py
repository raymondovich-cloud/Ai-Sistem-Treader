from __future__ import annotations

from argparse import Namespace

import pytest

from src.backtesting import bundle_cli


def test_last_only_bundle_payload_cannot_be_parsed_by_disabled_legacy_cli():
    assert not hasattr(bundle_cli, "parse_dataset")
    with pytest.raises(RuntimeError, match="Last-only bundle"):
        bundle_cli.run_bundle(Namespace(share_url="https://invalid.example/share/test"))
