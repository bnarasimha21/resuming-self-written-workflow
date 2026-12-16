"""What every agent entry point shares: the request, run IDs, CLI flags."""
import argparse
import os
import secrets

REQUEST = "Spin up a staging environment for PR #42"


def new_run_id() -> str:
    """Six lowercase hex chars: safe in tags, Droplet names and DNS labels."""
    return secrets.token_hex(3)


def parse_args(**extra_flags: str) -> argparse.Namespace:
    """Parse --run-id plus any boolean flags.

    A restart must pass the same --run-id, so it finds (or duplicates)
    the resources from the first attempt.
    """
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-id", default=None)
    for flag, help_text in extra_flags.items():
        parser.add_argument(f"--{flag}", action="store_true", help=help_text)
    args = parser.parse_args()
    args.run_id = args.run_id or new_run_id()
    return args


def set_setup(name: str) -> None:
    """Label events with the setup name, unless the experiment runner already did."""
    os.environ.setdefault("SETUP", name)
