"""DigitalOcean side effects: Droplets, DNS records, and the health check.

The `idempotent` flag is the fix this repo is about. With it, each create
first looks for a resource that already belongs to this run (by tag for
Droplets, by name for DNS) and returns it instead of making another one.
Check before create, so the tool is safe to call twice.
"""
import os
import time
from collections.abc import Callable
from functools import cache

import httpx
from pydo import Client

from common.crash import crash_point
from common.metrics import log_event

TAG = os.environ.get("RUN_TAG", "inflight-demo")
IMAGE = "ubuntu-24-04-x64"

# cloud-init: serve "staging ok" on the planned port.
CLOUD_INIT = """#!/bin/bash
mkdir -p /srv/staging && echo "staging ok" > /srv/staging/index.html
cd /srv/staging && nohup python3 -m http.server {port} > /var/log/staging.log 2>&1 &
"""


@cache
def do() -> Client:
    return Client(token=os.environ["DO_TOKEN"])


def run_tag(run_id: str) -> str:
    return f"{TAG}-{run_id}"


def dns_name(run_id: str) -> str:
    return f"pr-42-{run_id}.staging"


def _brief(droplet: dict) -> dict:
    return {
        "id": droplet["id"],
        "name": droplet["name"],
        "size": droplet["size_slug"],
        "region": droplet["region"]["slug"],
    }


# ---------- Droplets ----------

def droplets_for_run(run_id: str) -> list[dict]:
    return do().droplets.list(tag_name=run_tag(run_id), per_page=50)["droplets"]


def create_droplet(run_id: str, plan: dict, idempotent: bool = False) -> dict:
    if idempotent:
        existing = droplets_for_run(run_id)
        if existing:
            log_event(run_id, "droplet_reused", droplet_id=existing[0]["id"])
            return _brief(existing[0])

    body = {
        "name": f"pr-42-{run_id}",
        "region": plan["region"],
        "size": plan["size"],
        "image": IMAGE,
        "tags": [TAG, run_tag(run_id)],
        "user_data": CLOUD_INIT.format(port=plan["port"]),
    }
    if key := os.environ.get("DO_SSH_KEY_FINGERPRINT"):
        body["ssh_keys"] = [key]

    droplet = do().droplets.create(body=body)["droplet"]
    if project := os.environ.get("DO_PROJECT_ID"):  # keep demo Droplets out of the default project
        do().projects.assign_resources(project, body={"resources": [f"do:droplet:{droplet['id']}"]})
    log_event(run_id, "droplet_created", droplet_id=droplet["id"],
              size=plan["size"], region=plan["region"], port=plan["port"])
    crash_point("after_droplet_api", run_id)  # DO has a Droplet; our caller never hears about it
    return _brief(droplet)


def wait_for_ip(droplet_id: int, timeout: int = 240, heartbeat: Callable = lambda: None) -> str:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        heartbeat()
        networks = do().droplets.get(droplet_id)["droplet"]["networks"]["v4"]
        for net in networks:
            if net["type"] == "public":
                return net["ip_address"]
        time.sleep(3)
    raise TimeoutError(f"Droplet {droplet_id} has no public IP after {timeout}s")


# ---------- DNS ----------

def dns_records_for_run(run_id: str) -> list[dict]:
    domain = os.environ.get("DO_DOMAIN")
    if not domain:
        return []
    fqdn = f"{dns_name(run_id)}.{domain}"  # the API filter wants the full name
    return do().domains.list_records(domain, name=fqdn, type="A", per_page=50)["domain_records"]


def create_dns_record(run_id: str, ip: str, idempotent: bool = False) -> str | None:
    domain = os.environ.get("DO_DOMAIN")
    if not domain:
        return None
    fqdn = f"{dns_name(run_id)}.{domain}"

    if idempotent and dns_records_for_run(run_id):
        log_event(run_id, "dns_reused", fqdn=fqdn)
        return fqdn

    record = do().domains.create_record(
        domain, body={"type": "A", "name": dns_name(run_id), "data": ip, "ttl": 60}
    )["domain_record"]
    log_event(run_id, "dns_created", record_id=record["id"], fqdn=fqdn, ip=ip)
    crash_point("after_dns_api", run_id)
    return fqdn


# ---------- Health check ----------

def wait_for_health(run_id: str, ip: str, port: int, timeout: int = 300,
                    heartbeat: Callable = lambda: None) -> float:
    """GET http://ip:port/ until it returns 200. Uses the IP, not DNS, to skip propagation delay."""
    start = time.monotonic()
    while time.monotonic() - start < timeout:
        heartbeat()
        try:
            if httpx.get(f"http://{ip}:{port}/", timeout=3).status_code == 200:
                waited = round(time.monotonic() - start, 1)
                log_event(run_id, "health_ok", ip=ip, port=port, waited_s=waited)
                return waited
        except httpx.HTTPError:
            pass
        time.sleep(3)
    raise TimeoutError(f"{ip}:{port} not healthy after {timeout}s")


# ---------- Counting and cleanup (used by experiments and scripts) ----------

def count_resources(run_id: str) -> dict:
    return {"droplets": len(droplets_for_run(run_id)), "dns": len(dns_records_for_run(run_id))}


def delete_run(run_id: str) -> None:
    """Delete every Droplet and DNS record that belongs to one run."""
    do().droplets.destroy_by_tag(tag_name=run_tag(run_id))
    domain = os.environ.get("DO_DOMAIN")
    for record in dns_records_for_run(run_id):
        do().domains.delete_record(domain, record["id"])
