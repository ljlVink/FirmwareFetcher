#!/usr/bin/env python3

import argparse
from collections import Counter
from datetime import date, datetime
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
BEIJING = ZoneInfo("Asia/Shanghai")
SYSTEMS = {"207": "鸿蒙 7", "206": "鸿蒙 6", "104": "鸿蒙 4"}
PATCH_TARGET = re.compile(r"\S+ (\d+(?:\.\d+){2,3})\((SP\d+)?(patch\d+)\)")
COMPONENT = re.compile(r"\S+ (\d+(?:\.\d+){2,3})(?:\(([A-Z0-9]*)\))?")

def parse_date(value):
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise argparse.ArgumentTypeError("Date format should be YYYY-MM-DD") from None


def parse_since(value):
    for format_string in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(value, format_string)
        except ValueError:
            pass
    raise argparse.ArgumentTypeError("Time format should be YYYY-MM-DD HH:MM[:SS] (Beijing time)")

sqlcmd = r'''
WITH selected_records AS (
    SELECT s.* FROM firmware_submissions s
    WHERE (
        ($2::timestamp IS NULL
          AND s.created_at >= ($1::date::timestamp AT TIME ZONE 'Asia/Shanghai')
          AND s.created_at < (($1::date + 1)::timestamp AT TIME ZONE 'Asia/Shanghai'))
        OR s.created_at > ($2::timestamp AT TIME ZONE 'Asia/Shanghai')
    )
      AND s.upgrade_or_erec IN ('recovery', 'upgrade')
), devices AS (
    SELECT brand, dev, code, split_part(code, '-', 1) AS family,
           regexp_replace(split_part(code, '-', 1), '([0-9])[A-Z]+$', '\1') AS family_root,
           substring(code FROM '^[A-Z0-9]{3,}-([A-Z]+)[0-9]') AS letters,
           substring(code FROM '^[A-Z0-9]{3,}-[A-Z]+([0-9]{1,6})')::int AS digits
    FROM (SELECT DISTINCT brand, dev, upper(dev) AS code FROM selected_records) d
), models AS (
    SELECT model_name, brand, source_file = brand || '_cn' AS cn, is_manual, code, split_part(code, '-', 1) AS family,
           regexp_replace(split_part(code, '-', 1), '([0-9])[A-Z]+$', '\1') AS family_root,
           substring(code FROM '^[A-Z0-9]{3,}-([A-Z]+)[0-9]') AS letters,
           substring(code FROM '^[A-Z0-9]{3,}-[A-Z]+([0-9]{1,6})')::int AS digits
    FROM (SELECT model_name, source_file, source_file = 'manual_huawei' AS is_manual,
                 CASE source_file WHEN 'manual_huawei' THEN 'huawei' ELSE split_part(source_file, '_', 1) END AS brand,
                 upper(regexp_replace(model, '^.*\s', '')) AS code
          FROM device_models
          WHERE source_file = 'manual_huawei'
             OR starts_with(source_file, 'huawei_') OR starts_with(source_file, 'honor_')) m
), candidates AS (
    SELECT d.brand, d.dev, m.model_name,
           rank() OVER (PARTITION BY d.brand, d.dev ORDER BY
               t.tier, m.brand <> d.brand, NOT m.is_manual,
               CASE WHEN t.tier < 4 OR m.letters = d.letters THEN 0
                    WHEN left(m.letters, 1) = left(d.letters, 1) THEN 1 ELSE 2 END,
               CASE WHEN t.tier < 4 THEN 0 ELSE abs(m.digits - d.digits) END,
               NOT m.cn) AS position
    FROM devices d
    JOIN models m ON m.family_root = d.family_root
       AND (NOT m.is_manual OR (m.brand = d.brand AND m.code = d.code))
    CROSS JOIN LATERAL (SELECT CASE
        WHEN m.family <> d.family THEN 5
        WHEN m.code = d.code THEN 0
        WHEN length(d.code) = length(m.code) + 1 AND starts_with(d.code, m.code) THEN 1
        WHEN length(m.code) = length(d.code) + 1 AND starts_with(m.code, d.code) THEN 2
        WHEN d.code = m.code || 'CN' THEN 3
        ELSE 4 END AS tier) t
    WHERE t.tier = 0 OR (m.brand = d.brand AND (t.tier < 4 OR (d.letters IS NOT NULL AND m.letters IS NOT NULL)))
), names AS (
    SELECT brand, dev, string_agg(DISTINCT model_name, ' / ' ORDER BY model_name) AS model_name
    FROM candidates WHERE position = 1
    GROUP BY brand, dev
), details AS (
    SELECT s.id, s.brand, s.dev, n.model_name, s.vendor, s.upgrade_or_erec,
        s.target_bl_version_number, s.base, s.cust, s.preload,
        to_char(s.created_at AT TIME ZONE 'Asia/Shanghai', 'YYYY-MM-DD HH24:MI:SS') AS created_at_beijing
    FROM selected_records s
    LEFT JOIN names n ON n.brand = s.brand AND n.dev = s.dev
)
SELECT json_build_object(
    'report_date', $1::text, 'timezone', 'Asia/Shanghai', 'since_beijing', $2::text,
    'queried_at_beijing', to_char(now() AT TIME ZONE 'Asia/Shanghai', 'YYYY-MM-DD HH24:MI:SS'),
    'records', (SELECT coalesce(json_agg(row_to_json(d) ORDER BY d.id DESC), '[]'::json) FROM details d)
)::text;
'''

def load_env(path):
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        os.environ.setdefault(key.strip(), value)


def require_env(name):
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"Missing {name}, please set it in .env")
    return value


def fetch_records(report_date, since=None):
    request = urllib.request.Request(
        require_env("NEON_CONNECTION_ENDPOINT"),
        data=json.dumps({"queries": [
            {"query": "SELECT current_setting('transaction_read_only')", "params": []},
            {"query": sqlcmd, "params": [report_date.isoformat(), since.isoformat(sep=" ") if since else None]},
        ]}).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Neon-Connection-String": require_env("NEON_CONNECTION_STRING"),
            "Neon-Raw-Text-Output": "true",
            "Neon-Array-Mode": "true",
            "Neon-Batch-Read-Only": "true",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            result = json.load(response)
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"Database check failed, HTTP {error.code}") from None
    except urllib.error.URLError:
        raise RuntimeError("Cannot connect to database, please check network and Neon configuration") from None
    try:
        if result["results"][0]["rows"][0][0] != "on":
            raise RuntimeError("Database is not in read-only mode, generation stopped")
        return json.loads(result["results"][1]["rows"][0][0])
    except (KeyError, IndexError, TypeError, json.JSONDecodeError):
        raise RuntimeError("Invalid data format returned by database") from None


def full_version(record):
    target = record["target_bl_version_number"]
    patch_target = PATCH_TARGET.fullmatch(target)
    base, cust, preload = (COMPONENT.fullmatch(record[key]) for key in ("base", "cust", "preload"))
    if not (patch_target and base and cust and preload):
        return target
    number, sp, patch = patch_target.groups()
    region = cust[2] or ""
    revision = (preload[2] or "").removeprefix(region)
    if (number, sp) != base.groups() or not re.fullmatch(r"[A-Z]*C\d+", region) or not re.fullmatch(r"R\d+", revision):
        return target
    return (f"{record['dev']} {number}({sp or ''}{region}E{cust[1].rsplit('.', 1)[1]}"
            f"{revision}P{preload[1].rsplit('.', 1)[1]}{patch})")


def summarize(data):
    records = data["records"]
    for record in records:
        record["target_bl_version_number"] = full_version(record)
        record["display_model_name"] = (
            record["model_name"]
            or "未收录机型"
        ).replace("HUAWEI ", "")
        match = re.search(r"\s(\d+)\.", record["target_bl_version_number"])
        record["system_prefix"] = match.group(1) if match else "unknown"
    counts = Counter(record["upgrade_or_erec"] for record in records)
    data["counts"] = {
        "firmware_records": len(records),
        "full": counts["recovery"],
        "delta": counts["upgrade"],
        "device_codes": len({(r["brand"], r["dev"]) for r in records}),
    }
    data["system_summary"] = []
    prefixes = list(SYSTEMS) + sorted({r["system_prefix"] for r in records} - SYSTEMS.keys())
    for prefix in prefixes:
        group = [r for r in records if r["system_prefix"] == prefix]
        actions = Counter(r["upgrade_or_erec"] for r in group)
        data["system_summary"].append({
            "prefix": prefix,
            "label": SYSTEMS.get(prefix, "其他" if prefix == "unknown" else f"其他（{prefix}）"),
            "full": actions["recovery"],
            "delta": actions["upgrade"],
            "models": len({(r["brand"], r["dev"]) for r in group}),
        })
    return data


def typst_command(typst, args):
    result = subprocess.run([typst, *args], capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError("Typst execution failed:\n" + result.stderr.strip())
    return result.stdout


def generate(data, output, typst):
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".firmware-report-", dir=output.parent) as temporary:
        staging = Path(temporary)
        (staging / "firmware-data.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )
        source = staging / "firmware-daily.typ"
        shutil.copyfile(ROOT / "report.typ", source)
        available_fonts = typst_command(typst, ["fonts"])
        if "Yozai" not in available_fonts.splitlines():
            raise RuntimeError("Missing system font Yozai, please install the Yozai font first")
        layout = json.loads(typst_command(
            typst, ["eval", "query(<report-layout>).map(it => it.value)", "--in", str(source)],
        ))
        expected_pages = max(1, (layout[0]["rows"] + 29) // 30) if len(layout) == 1 else 0
        if len(layout) != 1 or layout[0]["pages"] != expected_pages:
            raise RuntimeError("Page layout is abnormal, please adjust report.typ to ensure no more than 30 entries per page")
        image_name = "firmware-daily.png" if expected_pages == 1 else "firmware-daily-{p}.png"
        typst_command(typst, [
            "compile", "--format", "png", "--ppi", "350", str(source),
            str(staging / image_name),
        ])
        images = ["firmware-daily.png"] if expected_pages == 1 else [
            f"firmware-daily-{page}.png" for page in range(1, expected_pages + 1)
        ]
        output.mkdir(parents=True, exist_ok=True)
        for filename in ("firmware-data.json", "firmware-daily.typ", *images):
            os.replace(staging / filename, output / filename)
        for previous in output.glob("firmware-daily*.png"):
            if re.fullmatch(r"firmware-daily(?:-\d+)?\.png", previous.name) and previous.name not in images:
                previous.unlink()
    return layout[0]["rows"]


def main():
    parser = argparse.ArgumentParser(description="Generate firmware report by date or since a Beijing timestamp")
    period = parser.add_mutually_exclusive_group()
    period.add_argument("--date", type=parse_date, help="Beijing time date, default is today")
    period.add_argument("--since", type=parse_since, metavar='"YYYY-MM-DD HH:MM[:SS]"',
                        help="Only records strictly after this Beijing time, including later dates")
    parser.add_argument("--output", type=Path, help="Output directory, default is <script directory>/YYYY-MM-DD or since-YYYY-MM-DD_HH-MM-SS")
    args = parser.parse_args()
    report_date = args.date or (args.since or datetime.now(BEIJING)).date()
    try:
        load_env(ROOT / ".env")
        typst = shutil.which("typst")
        if not typst:
            raise RuntimeError("Cannot find typst, please install the Typst command-line tool first")
        data = summarize(fetch_records(report_date, args.since))
        output_name = f"since-{args.since:%Y-%m-%d_%H-%M-%S}" if args.since else report_date.isoformat()
        output = (args.output or ROOT / output_name).resolve()
        rows = generate(data, output, typst)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"Failed to generate report: {error}", file=sys.stderr)
        return 1
    counts = data["counts"]
    period_label = f"Since {args.since} (Beijing time)" if args.since else str(report_date)
    print(f"{period_label}: {counts['firmware_records']} sets, full {counts['full']} sets, delta {counts['delta']} sets, {counts['device_codes']} device models; details merged into {rows} rows.")
    print(f"Query time: {data['queried_at_beijing']}")
    pages = max(1, (rows + 29) // 30)
    if pages == 1:
        print(f"Image: {output / 'firmware-daily.png'}")
    else:
        for page in range(1, pages + 1):
            print(f"Page {page}: {output / f'firmware-daily-{page}.png'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
