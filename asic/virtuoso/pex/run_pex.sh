#!/usr/bin/env bash
# Parasitic extraction of the neuron macro with Quantus, after LVS has run
# with -rc_data. Writes nz_neuron_rc.dspf: every wire's resistance and its
# capacitance to ground and to its neighbours. Run from asic/virtuoso/pex.
#
# The AMS kit's QRC setup (RCXspiceINIT, RCXdspfINIT) repeats
# -extract_mos_diffusion_res_by_device once per device, which Quantus 21.2
# refuses ("can be specified only once ... comma separated"). So extract
# from a local copy of the kit's QRC-typical folder with those merged into
# one comma-separated option; the PDK itself is left untouched.
set -u
QRC=/home/usr/cad_tools/PDK/AMS410/pvs/c35b3/c35b3/QRC-typical
rm -rf qrc_tmp qrc_tech nz_neuron_rc*
cp -r "$QRC" qrc_tech && chmod -R u+w qrc_tech
python3 - <<'PY'
import re
opt = "-extract_mos_diffusion_res_by_device"
for f in ("qrc_tech/RCXspiceINIT", "qrc_tech/RCXdspfINIT"):
    s = open(f).read()
    def merge(m):
        devs = re.findall(re.escape(opt) + r"\s+(\S+)", m.group(0))
        return "%s %s" % (opt, ",".join(devs))
    s = re.sub(r"(?:%s\s+\S+\s*)+" % re.escape(opt), lambda m: merge(m) + " ", s)
    open(f, "w").write(s)
PY
grep -o -- "-extract_mos_diffusion_res_by_device [^ ]*" qrc_tech/RCXdspfINIT | head -2
quantus -cmd quantus.cmd < /dev/null > quantus.out 2>&1
echo "quantus exit $?"
