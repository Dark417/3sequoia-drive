"""Writes the test vectors the Java `common` tests check, from the Python reference functions.

Run from the repo root after changing an input list or the Python behaviour, then commit the JSON:
    python 1java/tools/make_vectors.py
Output: 1java/common/src/test/resources/vectors/{datetime,ids}.json
"""
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "2python"))

from sequoia_common.ids import parse_id  # noqa: E402
from sequoia_common.scalars import format_datetime, parse_datetime  # noqa: E402

OUT = ROOT / "1java/common/src/test/resources/vectors"
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)

DATETIME_INPUTS = [
    # plain, Z vs offsets
    "2040-05-01T10:00:00Z", "2040-05-01T10:00:00+00:00", "2040-05-01T10:00:00-00:00",
    "2040-05-01T10:00:00+05:30", "2040-05-01T10:00:00-08:00", "2040-05-01T00:30:00+01:00",
    # offsets at and beyond 18 hours, bad minutes
    "2040-05-01T10:00:00+18:00", "2040-05-01T10:00:00-18:00", "2040-05-01T10:00:00+18:01",
    "2040-05-01T10:00:00-18:01", "2040-05-01T10:00:00+17:59", "2040-05-01T10:00:00+23:59",
    "2040-05-01T10:00:00+19:00", "2040-05-01T10:00:00+05:60", "2040-05-01T10:00:00+05:99",
    "2040-05-01T10:00:00+24:00", "2040-05-01T10:00:00+99:00",
    # fractions: 1 to 9 digits accepted, 10 rejected, extra digits truncated not rounded
    "2040-05-01T10:00:00.5Z", "2040-05-01T10:00:00.123456Z", "2040-05-01T10:00:00.1234567Z",
    "2040-05-01T10:00:00.999999999Z", "2040-05-01T10:00:00.9999999999Z", "2040-05-01T10:00:00.Z",
    "2040-05-01T23:59:59.999999999+00:00", "2040-05-01T10:00:00,5Z",
    # leap seconds and out-of-range fields
    "2016-12-31T23:59:60Z", "2040-05-01T24:00:00Z", "2040-05-01T23:60:00Z", "2040-13-01T10:00:00Z",
    "2040-00-01T10:00:00Z", "2040-05-00T10:00:00Z", "2040-02-30T10:00:00Z", "2040-02-29T10:00:00Z",
    "2041-02-29T10:00:00Z", "2000-02-29T00:00:00Z", "1900-02-29T00:00:00Z", "2040-04-31T00:00:00Z",
    # year range: 0000 rejected, offsets that push the UTC instant past year 1 or 9999
    "0000-01-01T00:00:00Z", "0001-01-01T00:00:00Z", "0001-01-01T00:00:00+01:00",
    "0001-01-01T00:00:00-01:00", "9999-12-31T23:59:59Z", "9999-12-31T23:00:00-01:00",
    "9999-12-31T23:00:00+01:00", "0999-06-15T12:00:00Z", "1969-12-31T23:59:59Z", "1970-01-01T00:00:00Z",
    # shapes that are not RFC 3339 as this project reads it
    "garbage", "", "2040-05-01T10:00:00", "2040-05-01t10:00:00Z", "2040-05-01T10:00:00z",
    "2040-05-01 10:00:00Z", "2040-05-01T10:00Z", "2040-05-01T10:00:00+0530", "2040-05-01T10:00:00+05",
    "2040-5-01T10:00:00Z", "40-05-01T10:00:00Z", "+2040-05-01T10:00:00Z", "12040-05-01T10:00:00Z",
    " 2040-05-01T10:00:00Z", "2040-05-01T10:00:00Z ", "2040-05-01T10:00:00Z\n", "2040-05-01T10:00:00ZZ",
    "2040-05-01T10:00:00+05:30:00", "2040-05-01T10:00:00GMT", "2040-05-01T10:00:00UTC",
    "2040-05-01", "10:00:00Z", "2040-05-01T1:00:00Z", "2040-05-01T10:00:00.+00:00",
    "２０４０-05-01T10:00:00Z", "2040-05-01T10:00:00−05:00", "2040-05-01T10:00:00.١Z",
]

# Instants (microseconds since the epoch) for the output side alone.
FORMAT_MICROS = [
    0, 1, 999_999, 1_000_000, -1, -1_000_000, 2_219_565_600_000_000, 2_219_565_600_999_999,
    -62_135_596_800_000_000,  # 0001-01-01T00:00:00Z
    253_402_300_799_999_999,  # 9999-12-31T23:59:59.999999Z
    -30_610_224_000_000_000,  # 1000-01-01
    -30_610_224_000_000_001,  # 0999-12-31T23:59:59.999999Z
    951_782_400_000_000,      # 2000-02-29
]

ID_INPUTS = [
    "0", "1", "7", "42", "1000", "9223372036854775807", "9223372036854775808", "9223372036854775806",
    "99999999999999999999", "18446744073709551616", "1" + "0" * 18, "1" + "0" * 19, "9" * 4400,
    "00", "007", "01", "-0", "-1", "-7", "+7", "+0", " 7", "7 ", "\t7", "7\n", "7.0", "7e0", "0x7",
    "1_000", "1,000", "", " ", "abc", "seven", "٧", "７", "¹", "-9223372036854775808", "0" * 19, "0" * 20,
]


def micros(value: datetime) -> int:
    return (value - EPOCH) // timedelta(microseconds=1)


def datetime_vectors() -> dict:
    parse = []
    for text in DATETIME_INPUTS:
        try:
            value = parse_datetime(text)
        except ValueError as e:
            parse.append({"input": text, "ok": False, "message": str(e)})
            continue
        parse.append({"input": text, "ok": True, "epochMicros": micros(value), "output": format_datetime(value)})
    formats = [{"epochMicros": m, "output": format_datetime(EPOCH + timedelta(microseconds=m))} for m in FORMAT_MICROS]
    return {"parse": parse, "format": formats}


def id_vectors() -> list:
    return [{"input": text, "output": parse_id(text)} for text in ID_INPUTS]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, data in (("datetime", datetime_vectors()), ("ids", id_vectors())):
        path = OUT / f"{name}.json"
        path.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"wrote {path.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    main()
