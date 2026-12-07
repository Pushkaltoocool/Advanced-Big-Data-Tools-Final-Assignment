#!/bin/bash
# EMR 7.x Python lacks numpy, which pyspark.ml imports on the driver.
sudo python3 -m pip install -q numpy
