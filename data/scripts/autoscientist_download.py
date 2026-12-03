#!/usr/bin/env python3
"""Download the best AutoScientist checkpoint (python autoscientist_download.py RUN_ID OUT_PATH)."""
import sys
from adaption import Adaption
r = Adaption(timeout=1800).autoscientist.download(sys.argv[1])
r.write_to_file(sys.argv[2])
print("saved", sys.argv[2])
