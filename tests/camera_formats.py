#!/usr/bin/env python3
"""How each camera maker packs its clips, run end to end: the same song on set, recorded the way a
Canon C100 (interlaced AVCHD), Canon XF-AVC (MXF, 4 mono channels), a Lumix (MOV, one 4-channel stream,
drop-frame timecode), a Panasonic P2 card (picture and sound in separate files) and a Canon DSLR do it.

    python3 tests/camera_formats.py [WORK_DIR] [--real DIR]

--real DIR: use the picture of real camera files instead (DIR/c100.mts, DIR/p2.mxf, ...: any of the names
in REAL below); the sound is still the synthetic song, so the right answer is known.
"""
import csv
import glob
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import make_synthetic as ms                                       # noqa: E402

REAL = {"c100": "c100.mts", "hg10": "hg10.mts", "p2": "p2.mxf", "p2b": "p2b.mxf", "dslr": "dslr.mp4", "hpx": "hpx.mov"}
real_dir = sys.argv[sys.argv.index("--real") + 1] if "--real" in sys.argv else None
args = [a for a in sys.argv[1:] if a not in ("--real", real_dir)]
work = args[0] if args else tempfile.mkdtemp(prefix="kickoff-formats-")
shoot = os.path.join(work, "shoot")
os.makedirs(os.path.join(shoot, "Music"), exist_ok=True)
song, _ = ms.make_master()
ms.write_wav(os.path.join(shoot, "Music", "Song Master.wav"), song)
bad = 0


def real(kind):
    p = os.path.join(real_dir, REAL[kind]) if real_dir and kind in REAL else ""
    return p if os.path.isfile(p) else None


def length(path):
    return float(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=duration",
                                 "-of", "csv=p=0", path], capture_output=True, text=True).stdout.split()[0].strip(","))


def wavs(name, offset, secs, channels, mic):
    """One mono WAV per channel: the scratch mic on channel `mic` (1-based), near silence on the rest."""
    out = []
    for k in range(1, channels + 1):
        x = ms.camera_audio(song, offset, secs) if k == mic else ms.rng.standard_normal(int(secs * ms.FS)) * 2e-5
        out.append(os.path.join(work, "%s_%d.wav" % (name, k)))
        ms.write_wav(out[-1], x, 1)
    return out


def video(kind, rate, secs, interlaced=False, size="640x360"):
    src = real(kind)
    if src:
        return ["-i", src], ["-map", "0:v:0", "-c:v", "copy"]
    vf = ["-vf", "interlace=lowpass=0", "-flags", "+ilme+ildct"] if interlaced else []
    r = {"60i": "60000/1001", "2997": "30000/1001", "2398": "24000/1001", "25": "25"}[rate]
    return ["-f", "lavfi", "-t", str(secs), "-i", "testsrc=s=%s:r=%s" % (size, r)], ["-map", "0:v:0"] + vf


def secs_of(kind, default):
    return length(real(kind)) if real(kind) else default


exp = {}            # file -> (offset, fps, audio channels, channels in each stream)


def path(rel):
    p = os.path.join(shoot, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    return p


def add(rel, kind, rate, offset, secs, fps, chans, mic, merge, codec, extra=(), interlaced=False, size="640x360"):
    secs = secs_of(kind, secs)
    a = wavs(kind, offset, secs, chans, mic)
    vi, vo = video(kind, rate, secs, interlaced, size)
    cmd = vi + [x for w in a for x in ("-i", w)]
    if merge:
        cmd += ["-filter_complex", "".join("[%d:a]" % (i + 1) for i in range(chans)) + "amerge=inputs=%d[a]" % chans]
        cmd += vo + ["-map", "[a]"]
    else:
        cmd += vo + [x for i in range(chans) for x in ("-map", "%d:a" % (i + 1))]
    if not real(kind):
        cmd += codec
    ms.ff(*cmd, *extra, path(rel))
    # copying a real clip's picture can start it after the sound (B-frames): the right answer moves with it
    st = [float(v) for v in subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=start_time", "-of",
                                            "default=nk=1:nw=1", path(rel)], capture_output=True, text=True).stdout.split()
          if v != "N/A"]
    late = st[0] - st[1] if rel.lower().endswith((".mp4", ".mov")) else 0.0
    exp[rel] = (offset + late, fps, chans, [chans] if merge else [1] * chans)


x264 = ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p"]
add("Canon C100/PRIVATE/AVCHD/BDMV/STREAM/00000.MTS", "c100", "60i", 12.0, 25, 29.97, 2, 1, True,
    x264 + ["-x264-params", "tff=1"], ["-c:a", "ac3"], interlaced=True)
if real("hg10"):
    add("Canon HG10/PRIVATE/AVCHD/BDMV/STREAM/00001.MTS", "hg10", "25", 40.0, 25, 25, 2, 2, True, x264, ["-c:a", "ac3"])
add("Canon C300/CONTENTS/CLIPS001/A003C001_261221AB_CANON.MXF", "xf", "2398", 20.0, 30, 23.976, 4, 3, False,
    ["-c:v", "mpeg2video", "-b:v", "8M", "-pix_fmt", "yuv422p"], ["-c:a", "pcm_s24le"])
add("Lumix GH5/DCIM/100_PANA/P1000001.MOV", "gh5", "2997", 5.0, 30, 29.97, 4, 4, True, x264,
    ["-c:a", "pcm_s24le", "-timecode", "10:20:30;12"])
add("Canon R6/DCIM/100CANON/MVI_0001.MP4", "dslr", "2398", 33.0, 25, 25 if real("dslr") else 23.976, 2, 1, True,
    x264, ["-c:a", "aac"])
if real("hpx"):
    add("Panasonic HPX301/0004WX.mov", "hpx", "25", 50.0, 25, 25, 4, 2, False, x264, ["-c:a", "pcm_s16le"])

for kind, name, offset, rate, fps, mic in (("p2", "0007Z8", 25.0, "25", 25, 1), ("p2b", "00530I", 8.0, "2997", 29.97, 3)):
    secs = secs_of(kind, 25)
    v = path("P2 %s/CONTENTS/VIDEO/%s.MXF" % (name, name))
    if real(kind):
        if not os.path.exists(v):
            os.link(real(kind), v)
    else:
        vi, vo = video(kind, rate, secs, size="1920x1080")
        ms.ff(*vi, *vo, "-c:v", "dnxhd", "-b:v", {"25": "120M", "2997": "145M"}[rate], "-pix_fmt", "yuv422p",
              "-f", "mxf_opatom", v)
    for k, w in enumerate(wavs(kind, offset, secs, 4, mic)):
        ms.ff("-i", w, "-c:a", "pcm_s16le", "-f", "mxf_opatom", path("P2 %s/CONTENTS/AUDIO/%s%02d.MXF" % (name, name, k)))
    ms.write_wav(path("P2 %s/CONTENTS/VOICE/%s00.WAV" % (name, name)), song[:ms.FS * 3], 1)      # a voice memo
    exp["P2 %s/CONTENTS/VIDEO/%s.MXF" % (name, name)] = (offset, fps, 4, [1] * 4)

out = os.path.join(work, "out")
r = subprocess.run([sys.executable, os.path.join(HERE, "..", "musicsync.py"), shoot, "--rebuild", "--xml-dir", out],
                   capture_output=True, text=True)
if r.returncode:
    sys.exit(r.stdout[-2000:] + r.stderr[-2000:])
rows = {x["file"]: x for x in csv.DictReader(open(glob.glob(out + "/**/sync_report.csv", recursive=True)[0]))}
files = {}
for f in ET.parse(next(p for p in glob.glob(out + "/*.xml") if "Resolve" not in p)).getroot().iter("file"):
    if f.find("media") is not None:
        files[f.findtext("name")] = f
for rel, (offset, fps, chans, _) in exp.items():
    row, f, why = rows.get(rel), files.get(os.path.basename(rel)), []
    if row is None:
        why.append("not in the report")
    elif row["status"] != "placed":
        why.append("not placed: " + row["reason"])
    elif abs(float(row["offset_seconds"]) - offset) > 0.045:
        why.append("WRONG SPOT by %.3f s" % (float(row["offset_seconds"]) - offset))
    if f is None:
        why.append("not in the XML")
    else:
        got = int(f.findtext("rate/timebase")) * (1000 / 1001 if f.findtext("rate/ntsc") == "TRUE" else 1)
        if abs(got - fps) > 0.01:
            why.append("frame rate %.3f, should be %g" % (got, fps))
        n = len(f.findall("media/audio/audiochannel"))
        if n != chans:
            why.append("%d sound channels in the XML, should be %d" % (n, chans))
    err = "" if row is None or not row["offset_seconds"] else " (%+.1f ms)" % ((float(row["offset_seconds"]) - offset) * 1000)
    print("%-4s %s%s%s" % ("FAIL" if why else "ok", rel, err, "" if not why else "  " + "; ".join(why)))
    bad += bool(why)
extra = set(rows) - set(exp)
if extra:
    bad += 1
    print("FAIL clips that shouldn't be there: %s" % sorted(extra))
print("%d failures" % bad)
sys.exit(bool(bad))
