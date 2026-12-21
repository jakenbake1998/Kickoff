#!/usr/bin/env python3
"""Convert there and back: an XML written as FCPXML and read again keeps every clip at its place, nests
included; drop-frame timelines keep their timecode. Give XMLs to check them too.
    python3 check_convert.py [EDIT.xml ...]"""
import os, sys, tempfile
import xml.etree.ElementTree as ET
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import musicsync as m

TMP = tempfile.mkdtemp()
bad = 0


def say(ok, what):
    global bad
    bad += not ok
    print("ok  " if ok else "FAIL", what)


def cut(path, name=None):
    """Every media clip's (start, end, source frame) in each top sequence without nests."""
    r, out = ET.parse(path).getroot(), {}
    # adjustment layers and slugs have no media file: Convert leaves them out
    real = {f.get("id") for f in r.iter("file") if f.findtext("pathurl")}
    for sq in r.iter("sequence"):
        if sq.find("media") is None or any(len(c.findall("sequence")) for c in sq.iter("clipitem")):
            continue
        out[sq.findtext("name")] = sorted(
            (int(c.findtext("start")), int(c.findtext("end")), int(c.findtext("in"))) for t in sq.findall("media/video/track")
            for c in t.findall("clipitem") if int(c.findtext("start")) >= 0 and c.find("file") is not None and c.find("file").get("id") in real)
    return out


def there_and_back(src):
    fx, back = os.path.join(TMP, "a.fcpxml"), os.path.join(TMP, "b.xml")
    m.xml_to_fcpxml(src, fx)
    m.fcpxml_to_xml(fx, back)
    a, b = cut(src), cut(back)
    for k, v in a.items():
        w = b.get(k, [])
        near = len(v) == len(w) and all(abs(x - y) <= 1 for p, q in zip(v, w) for x, y in zip(p[:2], q[:2]))
        say(near, "%s / %s: %d clips, %d back" % (os.path.basename(src), k, len(v), len(w)))


CLIP = '<clipitem id="c%d"><name>A</name><enabled>TRUE</enabled><rate><timebase>24</timebase><ntsc>TRUE</ntsc></rate>' \
       '<start>%d</start><end>%d</end><in>%d</in><out>%d</out>%s</clipitem>'
FILE = '<file id="f1"><name>A.mov</name><pathurl>file://localhost/tmp/none/A.mov</pathurl><rate><timebase>24</timebase>' \
       '<ntsc>TRUE</ntsc></rate><duration>9000</duration><timecode><frame>86400</frame></timecode><media><video/><audio/></media></file>'
SEQ = '<sequence id="%s"><name>%s</name><duration>500</duration><rate><timebase>24</timebase><ntsc>TRUE</ntsc></rate>' \
      '<timecode><frame>86400</frame></timecode><media><video><track>%s</track></video></media></sequence>'
src = os.path.join(TMP, "nest.xml")
with open(src, "w") as fh:
    fh.write('<xmeml version="4"><project><name>P</name><children>' +
             SEQ % ("s1", "Inner", CLIP % (1, 0, 100, 10, 110, FILE) + CLIP % (2, 100, 300, 50, 250, '<file id="f1"/>')) +
             SEQ % ("s2", "Outer", CLIP % (3, 24, 224, 50, 250, '<sequence id="s1"/>')) + '</children></project></xmeml>')
there_and_back(src)
m.xml_to_fcpxml(src, os.path.join(TMP, "n.fcpxml"))
m.fcpxml_to_xml(os.path.join(TMP, "n.fcpxml"), os.path.join(TMP, "n.xml"))
got = cut(os.path.join(TMP, "n.xml"))["Outer"]
say(got == [(24, 74, 60), (74, 224, 50)], "a nest opens at the right frames: %s" % got)

dfx = os.path.join(TMP, "df.fcpxml")
with open(dfx, "w") as fh:
    fh.write('''<fcpxml version="1.11"><resources><format id="r1" frameDuration="1001/30000s" width="1920" height="1080"/>
<asset id="a1" name="A" start="3600s" duration="100s" hasVideo="1" format="r1"><media-rep src="file:///tmp/none/A.mov"/></asset>
</resources><project name="P"><sequence format="r1" duration="20s" tcStart="107999892/30000s" tcFormat="DF"><spine>
<asset-clip ref="a1" offset="107999892/30000s" duration="10s"/></spine></sequence></project></fcpxml>''')
m.fcpxml_to_xml(dfx, os.path.join(TMP, "df.xml"))
sq = next(ET.parse(os.path.join(TMP, "df.xml")).getroot().iter("sequence"))
tc = sq.find("timecode")
say(tc.findtext("string") == "01:00:00;00" and tc.findtext("displayformat") == "DF", "drop frame start %s" % tc.findtext("string"))
say(cut(os.path.join(TMP, "df.xml"))["P"] == [(0, 300, 0)], "a clip with no start plays from its media's first frame")
for f, lab in ((1799, "00:00:59;29"), (1800, "00:01:00;02"), (17981, "00:09:59;29"), (17982, "00:10:00;00"), (0, "00:00:00;00")):
    say(m.drop_label(f, 30000 / 1001) == lab, "drop label %d %s" % (f, m.drop_label(f, 30000 / 1001)))
# relinking: C0001 on two cards goes to the right card, never one file for two clips
import re, subprocess
B = os.path.join(TMP, "relink")
for p, d in (("New/Day1/C0001.mp4", 2), ("New/Day2/C0001.mp4", 4), ("New/x/R&B #1.mp4", 2), ("New/p/Same.mp4", 2), ("New/q/Same.mp4", 2)):
    os.makedirs(os.path.dirname(os.path.join(B, p)), exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=64x64:r=24:d=%d" % d, os.path.join(B, p)], check=True)


def relink(rows):
    with open(os.path.join(B, "e.fcpxml"), "w") as fh:
        fh.write('<fcpxml version="1.13"><resources>' + "".join(
            '<asset id="r%d" duration="%ds"><media-rep src="file:///Volumes/Old/%s"/></asset>' % (i, d, p)
            for i, (p, d) in enumerate(rows)) + "</resources></fcpxml>")
    m.fcpxml_prep(os.path.join(B, "e.fcpxml"), os.path.join(B, "o.fcpxml"))
    return [m.url_to_path(m.html.unescape(x)).split("relink/")[-1] for x in re.findall('src="([^"]+)"', open(os.path.join(B, "o.fcpxml")).read())]


got = relink([("Day1/C0001.mov", 2), ("Day2/C0001.mov", 4), ("x/R&amp;B%20%231.mov", 2), ("z/Same.mov", 2)])
say(got == ["New/Day1/C0001.mp4", "New/Day2/C0001.mp4", "New/x/R&B #1.mp4", "/Volumes/Old/z/Same.mov"], "relinked by name, folder and length: %s" % got)
got = relink([("Day1/C0001.mov", 2), ("Day3/C0001.mov", 9)])
say(got == ["New/Day1/C0001.mp4", "/Volumes/Old/Day3/C0001.mov"], "a card that isn't there stays offline: %s" % got)

for p in sys.argv[1:]:
    there_and_back(p)
print("%d failures" % bad)
sys.exit(bad > 0)
