# gl.sh TEST: one test, or the chip's own twelve (chip), or those with the wire delays of a corner (sdf:CORNER), on the routed netlist
set -o pipefail; t=$1; cd "$(dirname "$0")/.."; w=$PWD/glw/${t//:/_}; rm -rf "$w"; mkdir -p "$w"; cp -r src test sw isa firmware contracts packages protocols macro "$w/"; cp sdf/gate_level_netlist.v "$w/test/"
m=test_firmware_pins; x=(); case $t in chip) m=test;; sdf:*) m=test; x=("SDF=$PWD/sdf/tt_um_escapement__${t#sdf:}.sdf" CLK_NS=20);; *) export COCOTB_TEST_FILTER="$t\$";; esac
cd "$w/test"; make -B GATES=yes FST=-none PYTHON=python COCOTB_TEST_MODULES=$m COCOTB_RESULTS_FILE=$w/r.xml "${x[@]}" 2>&1 | tee "$w/sim.log" | tail -25
[ ${#x[@]} = 0 ] || python sdf_audit.py "$w/sim.log" sim_build/gl_sdf_prep || exit 1
python - "$w/r.xml" "$t" <<'Q'
import sys, xml.etree.ElementTree as E
r = [t for t in E.parse(sys.argv[1]).getroot().iter("testcase") if not any(x.tag == "skipped" for x in t)]; f = sum(any(x.tag in ("failure", "error") for x in t) for t in r)
print(sys.argv[2], len(r), "tests,", f, "failed"); sys.exit(bool(f) or not r)
Q
