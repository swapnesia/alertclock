"""Rebuild the two first-use guides from the checked-in fixtures and real CLI."""
import argparse
import html
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
CFG = {
  "brand": "AlertClock",
  "area": "On-call routing",
  "short": "Who gets the Berlin handoff?",
  "lede": "Two matching routes share the same clock. Advance it by one second. Predict which receiver is eligible before opening each receipt.",
  "fixture": "examples/team.yml",
  "req": "From the repository root, use Python 3.10+ with the project's dependencies installed (see README).",
  "bound": "Eligibility is not delivery. Silences, inhibition and grouping still affect what actually gets sent.",
  "next": "Use a synthetic routing rule first. Check both sides of a handoff using --expect-eligible before putting it in CI.",
  "cases": [
    [
      "16:59:59 in Berlin",
      "One second before the window closes",
      "Both routes match team=payments. The weekday desk is inside its active window; the matching mute window holds back on-call.",
      "alertclock examples/team.yml --label team=payments --at 2026-03-30T14:59:59Z",
      0
    ],
    [
      "17:00:00 in Berlin",
      "The clock advances one second",
      "The end of the window is exclusive. The same labels now leave the weekday desk inactive and on-call eligible.",
      "alertclock examples/team.yml --label team=payments --at 2026-03-30T15:00:00Z",
      0
    ]
  ]
}
e = html.escape

STYLE = """
:root{color-scheme:dark;--ink:#f1edf7;--dim:#b9b6c8;--line:#444158;--accent:#d9c2ff}
*{box-sizing:border-box}body{margin:0;background:#15151b;color:var(--ink);font:17px/1.55 system-ui,sans-serif}
main{max-width:50rem;margin:auto;padding:clamp(20px,5vw,66px) clamp(16px,4vw,36px)}header{border-bottom:1px solid var(--line);padding-bottom:1rem}
.kicker,dt,.micro{font:600 .77rem/1.45 ui-monospace,monospace;text-transform:uppercase;letter-spacing:.07em;color:var(--accent)}
h1{font-size:clamp(2rem,6vw,3.4rem);line-height:1.07;letter-spacing:-.045em;max-width:23ch;margin:.75rem 0}
.intro{color:var(--dim);max-width:62ch}h2{font-size:1.14rem;margin:1.8rem 0 .3rem}h3{font-size:1rem}
article{border:1px solid var(--line);border-left:4px solid #9f83c7;border-radius:5px;margin:1rem 0;padding:1rem 1.2rem;background:#1c1c26}
article h2{margin:.2rem 0}summary{color:var(--accent);cursor:pointer;font-weight:600;padding:.4rem 0}
summary:focus-visible,pre:focus-visible{outline:2px solid #96e6d2;outline-offset:3px}pre{background:#101015;color:#def2df;border-radius:4px;white-space:pre-wrap;overflow-wrap:anywhere;padding:1rem;font: .88rem/1.55 ui-monospace,monospace}
aside{margin:1.5rem 0;color:var(--dim)}footer{border-top:1px solid var(--line);padding-top:1rem;color:var(--dim);font-size:.87rem}
"""
def render():
    md = [f"# {CFG['short']}", "", CFG["lede"], "", CFG["req"], "",
          "Both examples use the shipped synthetic fixtures. On Windows, use \x60py -3\x60 if \x60python\x60 is unavailable; on Unix, \x60python3\x60 also works.", ""]
    cards = []
    for i,(title,delta,note,args,expected) in enumerate(CFG["cases"],1):
        proc = subprocess.run([sys.executable, "-B", "-m", *args.split()], cwd=ROOT,
                              capture_output=True, encoding="utf-8")
        if proc.returncode != expected:
            raise SystemExit(f"Demo command exited {proc.returncode}, expected {expected}: {proc.stderr}")
        output = proc.stdout.rstrip()
        if not output:
            raise SystemExit("Empty transcript")
        cmd = "python -m " + args
        md.extend([f"## {i}. {title}", "", delta + ".", "", "\x60\x60\x60sh", cmd, "\x60\x60\x60", "",
                   "<details><summary>Reveal the result</summary>", "", note, "", "\x60\x60\x60text",
                   output, "\x60\x60\x60", "", f"Exit code: **{expected}**.", "", "</details>", ""])
        cards.append(f'<article><div class="micro">Case {i:02}</div><h2>{e(title)}</h2><p>{e(delta)}.</p>'
                     f'<pre><code>{e(cmd)}</code></pre><details><summary>Reveal the result</summary><p>{e(note)}</p>'
                     f'<pre><samp>{e(output)}</samp></pre><p>Exit code: <strong>{expected}</strong></p></details></article>')
    md.extend(["## What this does not prove", "", CFG["bound"], "", "## Try it on your own evidence", "",
               CFG["next"], "", f"[View the first input](../{CFG['fixture']}) · [Full CLI instructions](../README.md)", ""])
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="description" content="{e(CFG['lede'])}"><title>{e(CFG['brand'])} | {e(CFG['short'])}</title><style>{STYLE}</style></head>
<body><main><header><div class="kicker">{e(CFG['brand'])} / {e(CFG['area'])}</div><h1>{e(CFG['short'])}</h1>
<p class="intro">{e(CFG['lede'])}</p></header><aside>{e(CFG['req'])} On Windows use <code>py -3</code> if needed; on Unix <code>python3</code> also works.</aside>
{''.join(cards)}<h2>What this does not prove</h2><p>{e(CFG['bound'])}</p><h2>Try it on your own evidence</h2><p>{e(CFG['next'])}</p>
<footer>Synthetic fixtures · Recorded CLI output, not a live service · Works offline</footer></main></body></html>
"""
    return {"walkthrough.md": "\n".join(md), "index.html": page}

if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--check", action="store_true", help="fail if the tracked guides differ from the CLI output")
    options = cli.parse_args()
    for filename, value in render().items():
        dest = ROOT / "docs" / filename
        if options.check:
            if not dest.exists() or dest.read_text(encoding="utf-8") != value:
                raise SystemExit(f"{dest.name} is stale; run python tools/build_walkthrough.py")
        else:
            with dest.open("w", encoding="utf-8", newline="\n") as handle:
                handle.write(value)
