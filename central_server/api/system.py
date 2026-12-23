"""Live laptop stats (CPU, RAM, disk, battery) for the Cypher dashboard.

Needs: pip install psutil
Place this file at central_server/api/system.py
"""

import os

import psutil
from fastapi import APIRouter, Depends

from central_server.api.dependencies import verify_owner

router = APIRouter(
    prefix="/system",
    tags=["System"],
    dependencies=[Depends(verify_owner)],
)


@router.get("")
def system_stats():
    """Return current CPU, RAM and disk usage (percent) plus battery info."""
    vm = psutil.virtual_memory()
    disk = psutil.disk_usage(os.path.abspath(os.sep))
    battery = psutil.sensors_battery()
    return {
        "cpu": psutil.cpu_percent(interval=0.2),
        "ram": vm.percent,
        "disk": disk.percent,
        "battery": battery.percent if battery else None,
        "charging": battery.power_plugged if battery else None,
        "cores": psutil.cpu_count(logical=True),
        "ram_gb": round(vm.total / 1024**3),
    }
