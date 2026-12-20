"""System Health — detailed metrics snapshot of the machine."""
from __future__ import annotations

import platform
import time
from pathlib import Path

import psutil
import streamlit as st


@st.fragment(run_every="3s")
def _live_metrics() -> None:
    st.subheader("⚡ Live Metrics")
    st.caption("Refreshes every 3 seconds.")

    cpu = psutil.cpu_percent(interval=None)
    cpu_per_core = psutil.cpu_percent(interval=None, percpu=True)
    mem = psutil.virtual_memory()
    swap = psutil.swap_memory()
    disk_path = Path.home().anchor or "/"
    disk = psutil.disk_usage(disk_path)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("CPU", f"{cpu:.1f}%", f"{psutil.cpu_count(logical=True)} threads")
    c2.metric(
        "RAM", f"{mem.percent:.1f}%",
        f"{mem.used / (1024**3):.1f} / {mem.total / (1024**3):.1f} GB",
        delta_color="off",
    )
    c3.metric(
        "Disk", f"{disk.percent:.1f}%",
        f"{disk.used / (1024**3):.1f} / {disk.total / (1024**3):.1f} GB",
        delta_color="off",
    )
    c4.metric(
        "Swap", f"{swap.percent:.1f}%",
        f"{swap.used / (1024**3):.1f} / {swap.total / (1024**3):.1f} GB",
        delta_color="off",
    )

    # CPU per core
    with st.expander("CPU per core", expanded=False):
        cols = st.columns(min(len(cpu_per_core), 8))
        for i, pct in enumerate(cpu_per_core[:8]):
            cols[i].metric(f"Core {i}", f"{pct:.1f}%")

    st.divider()
    st.subheader("🌐 Network")
    net = psutil.net_io_counters()
    n1, n2 = st.columns(2)
    n1.metric("Bytes sent", f"{net.bytes_sent / (1024**2):.1f} MB")
    n2.metric("Bytes received", f"{net.bytes_recv / (1024**2):.1f} MB")


def render() -> None:
    st.header("💻 System Health")
    st.caption("Machine, storage, network, and process overview.")

    _live_metrics()

    st.divider()
    st.subheader("💾 Disk Partitions")
    try:
        partitions = psutil.disk_partitions(all=False)
    except Exception:
        partitions = []
    if partitions:
        for p in partitions:
            try:
                usage = psutil.disk_usage(p.mountpoint)
                st.markdown(
                    f"**{p.device}** · {p.fstype} · "
                    f"{usage.percent:.1f}% used "
                    f"({usage.used / (1024**3):.1f} / "
                    f"{usage.total / (1024**3):.1f} GB)"
                )
                st.progress(min(1.0, usage.percent / 100.0))
            except PermissionError:
                st.caption(f"{p.device} — permission denied")
            except Exception as exc:
                st.caption(f"{p.device} — {exc}")
    else:
        st.caption("No partitions found.")

    st.divider()
    st.subheader("🖥️ System Information")

    uptime_seconds = time.time() - psutil.boot_time()
    hours = int(uptime_seconds // 3600)
    minutes = int((uptime_seconds % 3600) // 60)

    c1, c2, c3 = st.columns(3)
    c1.metric("Uptime", f"{hours}h {minutes}m")
    c2.metric("Processes", psutil.pids().__len__())
    c3.metric("Hostname", platform.node())

    c4, c5, c6 = st.columns(3)
    c4.metric("OS", f"{platform.system()} {platform.release()}")
    c5.metric("Python", platform.python_version())
    c6.metric("Architecture", platform.machine())

    st.divider()
    st.subheader("🔝 Top Processes by Memory")
    try:
        procs = []
        for p in psutil.process_iter(["pid", "name", "memory_info", "cpu_percent"]):
            try:
                info = p.info
                rss = (info.get("memory_info").rss if info.get("memory_info") else 0)
                procs.append({
                    "PID": info["pid"],
                    "Name": info["name"] or "?",
                    "RAM (MB)": round(rss / (1024**2), 1),
                    "CPU %": round(info.get("cpu_percent") or 0, 1),
                })
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        procs.sort(key=lambda x: x["RAM (MB)"], reverse=True)
        st.dataframe(procs[:10], width="stretch", hide_index=True)
    except Exception as exc:
        st.caption(f"Could not enumerate processes: {exc}")