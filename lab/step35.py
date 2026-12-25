"""The line unit's bounded proof at step 35: step35.py CASE TREE WORK. Writes WORK/formal/c.sby.
v342, txs-off, whole, whole-bitwuzla, or mode-K (the slow case, txs 0 at the last step, in state K)."""
import shutil, sys
from pathlib import Path

case, tree, work = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
for d in ("src", "formal"):
    shutil.copytree(tree / d, work / d)
p, sby = work / "src/esc_line.v", work / "formal/esc_line.sby"
s, c = p.read_text(encoding="utf-8"), sby.read_text(encoding="utf-8")
if case == "txs-off":
    b = "always @(*) assume (!w4[26]);"
elif case.startswith("mode-"):
    b = ("reg [6:0] f_case = 7'd0; always @(posedge clk) f_case <= f_case + 7'd1;\n"
         f"  always @(*) if (f_case == 7'd35) assume (!w4[26] && mode == 3'd{int(case[5:])});")
else:
    b = ""
if b:
    i = s.rindex("endmodule")
    q = s.rfind("\nmodule ", 0, i)
    assert "esc_line" in s[q:q + 40]
    p.write_text(s[:i] + "`ifdef FORMAL\n  " + b + "\n`endif\n" + s[i:], encoding="utf-8", newline="\n")
if not case.startswith("whole"):
    assert c.count("bmc: depth 40") == 1
    c = c.replace("bmc: depth 40", "bmc: depth 36\nbmc: skip 35")
if case == "whole-bitwuzla":
    assert c.count("bmc: smtbmc boolector") == 1
    c = c.replace("bmc: smtbmc boolector", "bmc: smtbmc bitwuzla")
(work / "formal/c.sby").write_text(c, encoding="utf-8", newline="\n")
