"""A small shuffle-heavy PySpark job for fault injection: two stages joined by a shuffle, slow enough to inject
into, and an optional memory hog on one partition (the memory_limit fault).

    spark-submit --master yarn workload.py --partitions 200 --rows 4000000 [--hog-mb 1500]
"""

import argparse
import time

from pyspark.sql import SparkSession


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--partitions", type=int, default=200)
    ap.add_argument("--rows", type=int, default=4_000_000)
    ap.add_argument("--hog-mb", type=int, default=0, help="allocate this much in one python worker (memory fault)")
    ap.add_argument("--sleep-ms", type=int, default=20, help="per-partition delay, so there is time to inject")
    a = ap.parse_args()
    spark = SparkSession.builder.appName("firstfault-workload").getOrCreate()
    sc = spark.sparkContext

    def stage1(i, rows):
        time.sleep(a.sleep_ms / 1000)
        if a.hog_mb and i == 7:
            hog = bytearray(a.hog_mb * 1024 * 1024)   # noqa: F841  (held until the partition ends)
            time.sleep(5)
        for r in rows:
            yield (r % 10_000, 1)

    pairs = sc.range(0, a.rows, numSlices=a.partitions).mapPartitionsWithIndex(stage1)
    counts = pairs.reduceByKey(lambda x, y: x + y, numPartitions=a.partitions)    # the shuffle
    total = counts.map(lambda kv: kv[1]).sum()
    print(f"firstfault-workload total={total}")
    spark.stop()


if __name__ == "__main__":
    main()
