import argparse
import os
import sys
from pathlib import Path

from app_publishing.play import build as play_build
from app_publishing.play import facts as play_facts
from app_publishing.play import signing as play_keystore
from app_publishing.play import metadata as play_metadata
from app_publishing.play import preflight as play_preflight
from app_publishing.play import doctor as play_doctor
from app_publishing.play import pipeline as play_pipeline
from app_publishing.core.gradle import GradlePatchError
from app_publishing.core.keystore import KeystoreError
from app_publishing.play.console import check as console_check
from app_publishing.play.console import content_rating as console_content_rating
from app_publishing.play.console import countries as console_countries
from app_publishing.play.console import create_app as console_create_app
from app_publishing.play.console import forms as console_forms
from app_publishing.play.console import listing as console_listing
from app_publishing.play.console import login as console_login
from app_publishing.play.console import release as console_release
from app_publishing.play.console import send as console_send
from app_publishing.play.console.session import ConsoleError
from app_publishing.play.console import chrome
from app_publishing.play.console.chrome import ChromeError
from app_publishing.play.build import BuildError
from app_publishing.core.project import ProjectError, find_flutter_project


def build_parser():
    parser = argparse.ArgumentParser(prog="app-publishing")
    stores = parser.add_subparsers(dest="store", required=True)

    play = stores.add_parser("play", help="Google Play Store setup steps")
    steps = play.add_subparsers(dest="step", required=True)

    keystore_step = steps.add_parser("keystore", help="Generate a signing key and wire it into Gradle")
    keystore_step.add_argument("--project", default=".", help="Flutter project path (default: current directory)")

    preflight_step = steps.add_parser("preflight", help="Check store assets exist and match Play requirements")
    preflight_step.add_argument("--project", default=".", help="Flutter project path (default: current directory)")

    facts_step = steps.add_parser("facts", help="Collect app facts into runs/<package>/facts.json")
    facts_step.add_argument("--project", default=".", help="Flutter project path (default: current directory)")
    facts_step.add_argument("--print", action="store_true", dest="print_json", help="Also print the JSON")

    metadata_step = steps.add_parser("metadata", help="Validate or approve the generated store metadata")
    metadata_actions = metadata_step.add_subparsers(dest="action", required=True)
    for action, help_text in (("check", "Validate metadata.json against Play limits and policy rules"),
                              ("approve", "Approve metadata.json after it passes validation")):
        sub = metadata_actions.add_parser(action, help=help_text)
        sub.add_argument("--project", default=".", help="Flutter project path (default: current directory)")

    build_step = steps.add_parser("build", help="Check gates, build the signed release AAB and verify its signature")
    build_step.add_argument("--project", default=".", help="Flutter project path (default: current directory)")

    doctor_step = steps.add_parser("doctor", help="Check the tools the pipeline needs (Flutter, JDK, Chrome, browser tooling)")
    doctor_step.add_argument("--fix", action="store_true", help="Apply the safe automatic fixes (installs the browser tooling)")

    assets_step = steps.add_parser("assets", help="Show or set where the store images are, or find likely files with --find")
    assets_step.add_argument("--project", default=".", help="Flutter project path (default: current directory)")
    assets_step.add_argument("--find", action="store_true", help="List PNGs in the app that match each required size")
    assets_step.add_argument("--icon", help="Icon file (512x512 PNG)")
    assets_step.add_argument("--feature-graphic", help="Feature graphic file (1024x500 PNG)")
    assets_step.add_argument("--phone", help="Folder of phone screenshots (1080x1920 PNGs, 2 to 8)")
    assets_step.add_argument("--tablet", help="Folder of tablet screenshots (1600x2560 PNGs, optional)")

    run_step = steps.add_parser("run", help="Run every remaining phase in order, skipping what is done (stops at human gates)")
    run_step.add_argument("--project", default=".", help="Flutter project path (default: current directory)")
    run_step.add_argument("--until", default=None, help="Stop after this phase (for example: build)")
    run_step.add_argument("--dry-run", action="store_true", help="Only list the phases that would run")

    status_step = steps.add_parser("status", help="Show every publishing phase and the next step (offline)")
    status_step.add_argument("--project", default=".", help="Flutter project path (default: current directory)")

    console_step = steps.add_parser("console", help="Play Console browser automation")
    console_actions = console_step.add_subparsers(dest="action", required=True)
    login_action = console_actions.add_parser("login", help="Open Chrome, log in once, save the developer account ID")
    login_action.add_argument("--check", action="store_true", help="Only verify an existing login, never wait")
    login_action.add_argument("--timeout", type=int, default=console_login.DEFAULT_TIMEOUT_SECONDS, help="Seconds to wait for login")
    create_action = console_actions.add_parser("create-app", help="Create the app in Play Console (needs approved metadata)")
    create_action.add_argument("--project", default=".", help="Flutter project path (default: current directory)")
    create_action.add_argument("--preview", action="store_true", help="Fill the form and check the package, submit nothing")
    check_action = console_actions.add_parser("check", help="Read-only: record outstanding declarations and content rating state")
    check_action.add_argument("--project", default=".", help="Flutter project path (default: current directory)")
    rating_action = console_actions.add_parser("content-rating", help="Submit the IARC content rating questionnaire (All Other App Types, all No)")
    rating_action.add_argument("--project", default=".", help="Flutter project path (default: current directory)")
    send_action = console_actions.add_parser("send", help="Confirm the production release and send the app to Google for review")
    send_action.add_argument("--project", default=".", help="Flutter project path (default: current directory)")
    countries_action = console_actions.add_parser("countries", help="Target all available countries / regions on the production track")
    countries_action.add_argument("--project", default=".", help="Flutter project path (default: current directory)")
    release_action = console_actions.add_parser("release", help="Upload the verified AAB and save the release as a draft")
    release_action.add_argument("--project", default=".", help="Flutter project path (default: current directory)")
    listing_action = console_actions.add_parser("listing", help="Set category, contact details and listing text in Play Console")
    listing_action.add_argument("--project", default=".", help="Flutter project path (default: current directory)")
    forms_action = console_actions.add_parser("forms", help="Fill the simple App content declarations (needs approved answers)")
    forms_action.add_argument("--project", default=".", help="Flutter project path (default: current directory)")
    forms_action.add_argument("--only", default=None, help="Run a single declaration by name")
    forms_action.add_argument("--approve", action="store_true", help="Approve the shown answers for this app")
    return parser


def run_keystore(args):
    project = find_flutter_project(Path(args.project))
    config = play_keystore.load_config()
    result = play_keystore.setup_keystore(project, config)
    root = project.root
    print(f"Application ID : {result.application_id}")
    print(f"Key alias      : {result.alias}")
    print(f"Keystore       : {result.keystore_file.relative_to(root)}")
    print(f"Properties     : {result.properties_file.relative_to(root)}")
    print(f"Gradle patched : {result.gradle_file.relative_to(root)}")
    if result.archive_dir:
        print(f"Old key archived to: {result.archive_dir.relative_to(root)}")
    print(f"SHA-1          : {result.fingerprints.sha1}")
    print(f"SHA-256        : {result.fingerprints.sha256}")


def run_preflight(args):
    project = find_flutter_project(Path(args.project))
    report = play_preflight.run_preflight(project)
    for line in report.ok:
        print(f"  ok       {line}")
    for line in report.warnings:
        print(f"  warning  {line}")
    for line in report.errors:
        print(f"  ERROR    {line}")
    print("Preflight passed" if report.passed else f"Preflight failed ({len(report.errors)} errors)")
    return 0 if report.passed else 1


def run_assets(args):
    project = find_flutter_project(Path(args.project))
    chosen = {"icon": args.icon, "feature_graphic": args.feature_graphic,
              "phone_screenshots": args.phone, "tablet_screenshots": args.tablet}
    if any(chosen.values()):
        target = play_preflight.save_assets(project, **chosen)
        print(f"Saved asset locations to {target}")
    elif args.find:
        for key, files in play_preflight.find_candidates(project).items():
            print(f"{key}: " + (", ".join(files[:12]) if files else "none of the right size found"))
        return 0
    locations = play_preflight.resolve_assets(project)
    print(f"icon={locations.icon} feature_graphic={locations.feature_graphic} "
          f"phone_screenshots={locations.phone_dir} tablet_screenshots={locations.tablet_dir}")
    return run_preflight(args)


def run_facts(args):
    project = find_flutter_project(Path(args.project))
    facts = play_facts.collect_facts(project, play_keystore.load_config())
    target = play_facts.write_facts(facts)
    if args.print_json:
        print(target.read_text(), end="")
    print(f"Facts written to {target}")
    for warning in facts["warnings"]:
        print(f"  warning  {warning}")


def run_metadata(args):
    project = find_flutter_project(Path(args.project))
    path = play_metadata.metadata_path(project)
    try:
        facts = play_metadata.load_json(play_metadata.facts_path(project))
    except FileNotFoundError:
        print("error: facts.json missing, run `app-publishing play facts` first", file=sys.stderr)
        return 1
    try:
        metadata = play_metadata.load_json(path)
    except FileNotFoundError:
        print(f"error: {path} missing, run /play-metadata first", file=sys.stderr)
        return 1

    if args.action == "approve":
        report, approved = play_metadata.approve(path, facts)
    else:
        report = play_metadata.check_metadata(metadata, facts)
    for line in report.ok:
        print(f"  ok       {line}")
    for line in report.warnings:
        print(f"  warning  {line}")
    for line in report.errors:
        print(f"  ERROR    {line}")
    if not report.passed:
        print(f"Metadata check failed ({len(report.errors)} errors)")
        return 1
    if args.action == "approve":
        print(f"Metadata approved: {path}")
    else:
        print(f"Metadata check passed (state: {play_metadata.approval_state(metadata, facts)})")
    return 0


def run_build(args):
    project = find_flutter_project(Path(args.project))
    record, record_path = play_build.build(project)
    print(f"AAB            : {record.aab} ({record.size_bytes / (1024 * 1024):.1f} MB)")
    print(f"Version        : {record.version} ({record.build})")
    print(f"Signed with    : {record.signer_sha1} (matches release key)")
    print(f"SHA-256        : {record.sha256}")
    print(f"Build record   : {record_path}")


def run_doctor(args):
    checks = play_doctor.run_checks()
    if args.fix and play_doctor.failures(checks):
        attempted = play_doctor.fix(checks)
        if attempted:
            print("Tried to fix: " + ", ".join(attempted))
            checks = play_doctor.run_checks()
    print(play_doctor.render(checks))
    broken = play_doctor.failures(checks)
    print("Environment ready." if not broken else f"{len(broken)} problem(s) to fix.")
    return 1 if broken else 0


def run_all(args):
    project = find_flutter_project(Path(args.project))
    run = play_pipeline.Run(project, play_keystore.load_config(), play_pipeline.package_of(project))
    result = play_pipeline.run_pipeline(run, until=args.until, dry_run=args.dry_run)
    if result.skipped:
        print(f"Already done: {', '.join(result.skipped)}")
    if result.ran:
        total = sum(result.timings.values())
        print("Ran: " + ", ".join(f"{key} ({result.timings[key]}s)" for key in result.ran) + f"  [{total:.0f}s total]")
    if result.code == play_pipeline.EXIT_NEEDS_HUMAN:
        print(f"Stopped at '{result.stopped_at}': {result.message}")
    elif not args.dry_run:
        print("All requested phases are done.")
    return result.code


def run_status(args):
    project = find_flutter_project(Path(args.project))
    package, phases = play_pipeline.collect_status(project)
    print(play_pipeline.render(package, phases))


def run_console(args):
    if args.action == "login":
        console_login.run_login(check_only=args.check, timeout_seconds=args.timeout)
    elif args.action == "check":
        project = find_flutter_project(Path(args.project))
        console_check.run_check(play_pipeline.package_of(project))
    elif args.action == "content-rating":
        project = find_flutter_project(Path(args.project))
        console_content_rating.run_content_rating(play_pipeline.package_of(project), play_keystore.load_config())
    elif args.action == "send":
        project = find_flutter_project(Path(args.project))
        console_send.run_send(play_pipeline.package_of(project))
    elif args.action == "countries":
        project = find_flutter_project(Path(args.project))
        console_countries.run_countries(play_pipeline.package_of(project))
    elif args.action == "release":
        project = find_flutter_project(Path(args.project))
        console_release.run_release(project, play_keystore.load_config(), play_pipeline.package_of(project))
    elif args.action == "forms":
        project = find_flutter_project(Path(args.project))
        console_forms.run_forms(project, play_keystore.load_config(), only=args.only, do_approve=args.approve)
    elif args.action == "listing":
        project = find_flutter_project(Path(args.project))
        console_listing.run_listing(project, play_keystore.load_config())
    elif args.action == "create-app":
        project = find_flutter_project(Path(args.project))
        console_create_app.run_create_app(project, preview=args.preview)


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        if args.store == "play" and args.step == "keystore":
            run_keystore(args)
        elif args.store == "play" and args.step == "preflight":
            return run_preflight(args)
        elif args.store == "play" and args.step == "assets":
            return run_assets(args)
        elif args.store == "play" and args.step == "facts":
            run_facts(args)
        elif args.store == "play" and args.step == "metadata":
            return run_metadata(args)
        elif args.store == "play" and args.step == "build":
            run_build(args)
        elif args.store == "play" and args.step == "doctor":
            return run_doctor(args)
        elif args.store == "play" and args.step == "run":
            return run_all(args)
        elif args.store == "play" and args.step == "status":
            run_status(args)
        elif args.store == "play" and args.step == "console":
            run_console(args)
    except (ProjectError, GradlePatchError, KeystoreError, BuildError, ConsoleError, ChromeError, play_pipeline.PipelineError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    finally:
        if not os.environ.get("APP_PUBLISHING_KEEP_CHROME"):
            chrome.close_automation_chrome()
    return 0


if __name__ == "__main__":
    sys.exit(main())
