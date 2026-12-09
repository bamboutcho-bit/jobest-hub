#!/usr/bin/env python3
"""
Entrypoint.

Usage:
  python scripts/run_pipeline.py            # run once and exit
  python scripts/run_pipeline.py --loop      # run on a schedule (configurable)
"""
import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from apscheduler.schedulers.blocking import BlockingScheduler

from config.settings import settings
from src.orchestrator import run_pipeline

logger = logging.getLogger(__name__)


def run_full_cycle() -> None:
    """One scheduled cycle: job search (and freelance, if offered) for every user who is ready.

    A user is included only when their profile is complete AND they switched the automation on in
    the dashboard (see src/candidate/readiness.py). Nobody gets a profile created for them.
    """
    logger.info("==================================================")
    logger.info("Starting Unified Job & Freelance Automation Cycle")
    logger.info("==================================================")

    from src.candidate.readiness import users_ready_for_automation
    try:
        user_ids = users_ready_for_automation()
    except Exception as exc:
        logger.error("Could not list users ready for automation: %s", exc)
        return
    if not user_ids:
        logger.info("No user has a complete profile with automation switched on; nothing to do this cycle.")
        return

    logger.info("Running the automated cycle for %s user(s): %s", len(user_ids), user_ids)
    from src.candidate.profile_manager import get_active_profile
    for uid in user_ids:
        logger.info("--- Running pipeline for user_id=%s ---", uid)
        try:
            run_pipeline(user_id=uid)
        except Exception as exc:
            logger.error("Job search pipeline error for user %s: %s", uid, exc)

        # Freelance lead hunting only for people who listed freelance services in their profile.
        if not (get_active_profile(user_id=uid).get("freelance_services") or []):
            continue
        try:
            from src.freelance.orchestrator import run_freelance_pipeline
            summary = run_freelance_pipeline(user_id=uid)
            logger.info("Freelance run for user %s finished: %s", uid, summary)
        except Exception as exc:
            logger.error("Freelance automation error for user %s: %s", uid, exc)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--loop", action="store_true", help="Run continuously on a schedule")
    parser.add_argument("--interval-hours", type=int, default=settings.pipeline_interval_hours, help="Hours between runs in --loop mode")
    args = parser.parse_args()

    if not args.loop:
        run_full_cycle()
        return

    scheduler = BlockingScheduler()
    scheduler.add_job(run_full_cycle, "interval", hours=args.interval_hours, next_run_time=None)
    logger.info("Scheduler started: running every %s hours. Ctrl+C to stop.", args.interval_hours)
    run_full_cycle()  # run immediately once, then let the interval take over
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        pass


if __name__ == "__main__":
    main()
