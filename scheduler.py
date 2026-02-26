"""Cron job scheduling for automated pipeline runs."""

import logging
import subprocess
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

CRON_COMMENT = "opportunity-engine-weekly"


def get_cron_command() -> str:
    """Get the full cron command for running the pipeline."""
    venv_python = Path(sys.executable).resolve()
    run_script = Path(__file__).resolve().parent / "run.py"
    log_file = Path(__file__).resolve().parent / "data" / "cron.log"
    return f"{venv_python} {run_script} full >> {log_file} 2>&1"


def install_cron(schedule: str = "0 6 * * 1"):
    """Install a cron job. Default: every Monday at 6 AM."""
    cmd = get_cron_command()
    cron_line = f"{schedule} {cmd} # {CRON_COMMENT}"

    # Get existing crontab
    try:
        result = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
        existing = result.stdout if result.returncode == 0 else ""
    except FileNotFoundError:
        logger.error("crontab not found — cron scheduling not available")
        return False

    # Remove old entry if exists
    lines = [l for l in existing.strip().split("\n") if CRON_COMMENT not in l and l.strip()]
    lines.append(cron_line)

    # Write new crontab
    new_crontab = "\n".join(lines) + "\n"
    result = subprocess.run(
        ["crontab", "-"],
        input=new_crontab,
        capture_output=True,
        text=True,
    )

    if result.returncode == 0:
        logger.info(f"Cron job installed: {schedule}")
        return True
    else:
        logger.error(f"Failed to install cron: {result.stderr}")
        return False


def uninstall_cron():
    """Remove the opportunity-engine cron job."""
    try:
        result = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
        if result.returncode != 0:
            return True
        lines = [l for l in result.stdout.strip().split("\n") if CRON_COMMENT not in l and l.strip()]
        new_crontab = "\n".join(lines) + "\n" if lines else ""
        subprocess.run(["crontab", "-"], input=new_crontab, capture_output=True, text=True)
        logger.info("Cron job removed")
        return True
    except FileNotFoundError:
        return True


def show_cron():
    """Show current cron status."""
    try:
        result = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
        if result.returncode == 0:
            for line in result.stdout.strip().split("\n"):
                if CRON_COMMENT in line:
                    return line
        return None
    except FileNotFoundError:
        return None
