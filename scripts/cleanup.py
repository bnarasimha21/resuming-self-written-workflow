"""Delete everything the experiments created, then confirm nothing is left.

Only touches Droplets tagged RUN_TAG (default inflight-demo) and DNS A
records named pr-42-<6 hex>.staging. Run after every batch.

    uv run python -m scripts.cleanup            # delete
    uv run python -m scripts.cleanup --dry-run  # just list
"""
import os
import re
import sys
import time

from common.do_tools import TAG, do

DNS_PATTERN = re.compile(r"^pr-42-[0-9a-f]{6}\.staging$")


def demo_droplets() -> list[dict]:
    return do().droplets.list(tag_name=TAG, per_page=200)["droplets"]


def demo_dns_records() -> list[dict]:
    domain = os.environ.get("DO_DOMAIN")
    if not domain:
        return []
    records = do().domains.list_records(domain, type="A", per_page=200)["domain_records"]
    return [r for r in records if DNS_PATTERN.match(r["name"])]


def main(dry_run: bool) -> int:
    droplets, records = demo_droplets(), demo_dns_records()
    print(f"found {len(droplets)} Droplets tagged {TAG!r}, {len(records)} demo DNS records")
    for d in droplets:
        print(f"  droplet {d['id']} {d['name']} {d['size_slug']} {d['region']['slug']}")
    for r in records:
        print(f"  dns {r['id']} {r['name']} -> {r['data']}")
    if dry_run:
        return 0

    if droplets:
        do().droplets.destroy_by_tag(tag_name=TAG)
    for r in records:
        do().domains.delete_record(os.environ["DO_DOMAIN"], r["id"])

    for _ in range(20):  # Droplet deletion is asynchronous; wait for the list to drain
        left = len(demo_droplets()) + len(demo_dns_records())
        if left == 0:
            print("clean: nothing left")
            return 0
        time.sleep(3)
    print(f"WARNING: {left} resources still listed")
    return 1


if __name__ == "__main__":
    sys.exit(main("--dry-run" in sys.argv))
