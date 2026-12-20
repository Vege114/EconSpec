"""Offline custody steps for the paired study. This does not dispatch, score or upload.

'lock' checks a completed review against the original deliveries and projections,
without reading any answer key. Publish only blind-lock.json at that stage.
'pack' requires the published lock and the custodian's released materials. Check
the disclosures and proposed bundle before sharing. No arbitrary file globbing.
"""

import argparse
import os
import re
import sys
import unicodedata
import zipfile
from io import BytesIO
from pathlib import Path

if __package__:
    from . import trial_release as pub
    from .trial_transport import encode, write
else:
    if sys.flags.isolated:
        sys.path.append(str(Path(__file__).resolve().parent))
    import trial_release as pub
    from trial_transport import encode, write

need, digest, binary, decode = pub.need, pub.digest, pub.binary, pub.decode
review = pub.review

# A last tripwire for accidental credentials and host metadata. It does not
# replace a separate editorial inspection of all files before publication.
PRIVATE = re.compile(
    r"(?i)(?:\bsk-[\w-]{14,}|\b(?:proj_|org-|resp_|req_|fc_|rs_)[a-z0-9_-]{14,}|"
    r"gh[pousr]_[a-z0-9]{24,}|github_pat_|AKIA[A-Z0-9]{16}|"
    r"-----BEGIN (?:[A-Z ]+)?PRIVATE KEY|Bearer\s+\S{8,}|"
    r"OPENAI_API_KEY|encrypted_content|authorization\s*[=:]|"
    r"/(?:users|home|private/(?:tmp|var)|var/folders)/|[a-z]:[\\]+users[\\]+|"
    r"(?<![\w.+-])[\w.+-]{1,64}@[\w.-]{1,253}\.[a-z]{2,})"
)


def screen(files):
    for name, data in files.items():
        if name == "seed.bin":
            need(len(data) == 32, "Unexpected seed length")
            continue
        text = unicodedata.normalize("NFKC", data.decode("utf-8"))
        need(not PRIVATE.search(text), f"Check possible private material in {name}")


def read(path):
    return decode(binary(path))


def save(files, output):
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    for name, raw in files.items():
        dest = output / name
        dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        write(dest, raw)


def deliveries(study, mapping):
    """Project the raw first text and the minimum receipt fields. No API envelopes."""
    result = {}
    keys = ("receipt_status", "received_at", "source_sha256", "error")
    originals = {}
    for run in sorted(mapping):
        directory = study / "sessions" / run
        receipt = read(directory / "receipt.json")
        session = read(directory / "session.json")
        need(receipt["run"] == run, "Receipt identifier mismatch")
        originals[run] = receipt
        result[run] = {k: receipt[k] for k in keys} | {"raw_submission": session["raw_submission"]}
    texts, reconstructed = pub.raw_receipts(mapping, result)
    need(
        review.digest(review.index(reconstructed, mapping.keys(), "reparsed"))
        == review.digest(originals),
        "First delivery projection changed a receipt",
    )
    return result, texts, originals


def lock(args):
    if __package__:
        from . import trial_meter as meter
        from . import trial_replay_log as replay
    else:
        import trial_meter as meter
        import trial_replay_log as replay

    reg = pub.registration()
    ids = pub.design.item_ids(pub.design.read(pub.design.PUBLIC))
    raw_plan = binary(args.study / "allocation.json")
    need(digest(raw_plan) == reg["schedule"]["schedule_sha256"], "Wrong schedule")
    plan = decode(raw_plan)
    mapping = review.registry(plan, ids)
    flags_raw = binary(args.eligibility)
    need(digest(flags_raw) == reg["eligibility"]["eligible.json"], "Eligibility changed")
    flags = decode(flags_raw)
    manifest_bytes = binary(args.audit / "manifest.json")
    need(digest(manifest_bytes) == args.audit_manifest_sha256, "Unexpected audit manifest")
    manifest = decode(manifest_bytes)
    findings = binary(args.findings)
    audit_raw = binary(args.audit / "audits.json")
    need(
        manifest["count"] == 2160
        and manifest["ledger_tip"] == args.ledger_tip
        and manifest["registration_sha256"] == pub.REGISTRATION
        and manifest["findings_sha256"] == digest(findings)
        and manifest["audits_sha256"] == digest(audit_raw)
        and manifest["batch_sha256"] == digest(binary(args.audit / "originals.json")),
        "Audit inputs changed",
    )
    audits = decode(audit_raw)
    # This exporter validates the complete private snapshot and the archived
    # requests, original responses and tools. It never executes a submission.
    accounting = meter.export(
        args.study,
        registration_sha256=pub.REGISTRATION,
        ledger_tip=args.ledger_tip,
        eligibility=args.eligibility,
    )
    projected, texts, originals = deliveries(args.study, mapping)
    raw_batch = review.digest(originals)
    changes = read(args.forms / "changes.json")
    receipts = pub.packets.redact(list(originals.values()), mapping, changes, raw_batch)
    need(
        review.digest(receipts) == review.digest(read(args.forms / "receipts.json")),
        "Prepared receipts differ from the original plus masking log",
    )
    replays = replay.export(
        args.reports,
        decode(findings),
        plan=plan,
        receipts=receipts,
        audits=audits,
        submissions=texts,
    )
    meter.verify(
        accounting,
        registration=reg,
        plan=plan,
        audits=audits,
        ledger_tip=args.ledger_tip,
        receipts=receipts,
    )
    pub.bind_logs(replays, accounting, args.ledger_tip)
    replay.verify(replays, plan=plan, receipts=receipts, audits=audits, submissions=texts)
    deviations = read(args.deviations)
    need(isinstance(deviations, dict) and deviations, "No deviation register")
    files = {
        "deliveries.json": encode(projected),
        "changes.json": encode(changes),
        "reviews/first.json": encode(read(args.joined / "first.json")),
        "reviews/second.json": encode(read(args.joined / "second.json")),
        "reviews/third.json": encode(read(args.third) if args.third else None),
        "audits.json": audit_raw,
        "accounting.json": encode(accounting),
        "replays.json": encode(replays),
        "deviations.json": encode(deviations),
    }
    screen(files)
    document = {
        "schema": pub.LOCK,
        "registration_sha256": pub.REGISTRATION,
        "ledger_tip": args.ledger_tip,
        "audit_manifest_sha256": args.audit_manifest_sha256,
        "findings_sha256": digest(findings),
        "raw_batch": raw_batch,
        "batch": review.prepare(mapping, receipts)["batch"],
        "reviewed_sha256": review.digest(read(args.merged / "reviewed.json")),
        "agreement_sha256": review.digest(read(args.merged / "agreement.json")),
        "files": {k: digest(v) for k, v in files.items()},
    }
    pub.verify_lock(document, files)
    pub.audit_binding(document, replays)
    pub.reconstruct(plan, flags, files, document)
    save(files, args.output)
    sha = write(args.output / "blind-lock.json", pub.pretty(document).encode())
    return {"blind_lock_sha256": sha, "sessions": len(plan), "ledger_tip": args.ledger_tip}


def zip_bytes(files):
    """Strip creation times and owner names and never follow archive-provided paths."""
    need(sum(map(len, files.values())) <= pub.MAX_EXPANDED, "Exceeds expanded size limit")
    data = BytesIO()
    with zipfile.ZipFile(data, "w", allowZip64=False) as bundle:
        for name, raw in sorted(files.items()):
            need(len(raw) <= pub.MAX_FILE, "File too large")
            entry = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            bundle.writestr(entry, raw, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    need(data.tell() <= pub.MAX_ZIP, "Split or review the oversized package")
    return data.getvalue()


def pack(args):
    locked = binary(args.lock)
    need(digest(locked) == args.lock_sha256, "Wrong independently recorded blind lock")
    document = decode(locked)
    files = {name: binary(args.sealed / name) for name in pub.BOUND}
    pub.verify_lock(document, files)
    reg = pub.registration()
    ids = pub.design.item_ids(pub.design.read(pub.design.PUBLIC))
    for name in pub.members(ids):
        if name.startswith("opening/"):
            files[name] = binary(args.opening / name.removeprefix("opening/"))
    files.update(
        {
            "seed.bin": binary(args.seed, 32),
            "eligible.json": binary(args.eligibility),
            "theorem-review.json": binary(args.theorem_review),
            "disputed-ids.json": binary(args.disputed_ids),
        }
    )
    need(set(files) == pub.members(ids), "Unexpected release inventory")
    screen(files)
    pub.verify_design(files, reg, ids)
    blob = zip_bytes(files)
    save({"replication.zip": blob}, args.output)
    return {"archive_sha256": digest(blob), "bytes": len(blob), "files": len(files)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    before = commands.add_parser("lock")
    for field in (
        "study",
        "eligibility",
        "reports",
        "forms",
        "joined",
        "audit",
        "findings",
        "merged",
        "deviations",
        "output",
    ):
        before.add_argument("--" + field, type=Path, required=True)
    before.add_argument("--third", type=Path)
    before.add_argument("--ledger-tip", required=True)
    before.add_argument("--audit-manifest-sha256", required=True)
    after = commands.add_parser("pack")
    for field in (
        "sealed",
        "lock",
        "opening",
        "seed",
        "eligibility",
        "theorem-review",
        "disputed-ids",
        "output",
    ):
        after.add_argument("--" + field, type=Path, required=True)
    after.add_argument("--lock-sha256", required=True)
    args = parser.parse_args()
    os.umask(0o077)
    result = lock(args) if args.mode == "lock" else pack(args)
    print(pub.pretty(result), end="")


if __name__ == "__main__":
    main()
