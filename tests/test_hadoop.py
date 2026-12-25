from firstfault.hadoop import LABEL_TO_CAUSES, load_job, parse_labels, parse_lines

# Synthetic lines in Loghub Hadoop's format (no real Loghub data is committed).
SAMPLE = """2015-10-18 18:01:47,978 INFO [main] org.apache.hadoop.mapreduce.v2.app.MRAppMaster: Created MRAppMaster for application appattempt_1_0001_000001
2015-10-18 18:04:11,034 ERROR [RMCommunicator Allocator] org.apache.hadoop.mapreduce.v2.app.rm.RMContainerAllocator: ERROR IN CONTACTING RM.
java.net.ConnectException: Connection refused
\tat sun.nio.ch.SocketChannelImpl.checkConnect(Native Method)
2015-10-18 18:05:27,570 WARN [LeaseRenewer:msrabi@msra-sa-41:9000] org.apache.hadoop.hdfs.LeaseRenewer: Failed to renew lease for [DFSClient_NONMAPREDUCE_1_1] for 30 seconds.  Will retry shortly ...
"""

LABELS = """### WordCount
Normal:
+ application_1_0001
Machine down:
+ application_1_0002
### PageRank
Disk full: application_1_0003, application_1_0004
"""


def test_parse_lines_joins_stack_traces():
    rows = parse_lines(SAMPLE, "h1")
    assert [r["level"] for r in rows] == ["INFO", "ERROR", "WARN"]
    assert "Connection refused" in rows[1]["msg"] and "checkConnect" in rows[1]["msg"]
    assert rows[1]["cls"].endswith("RMContainerAllocator")


def test_parse_labels_both_layouts():
    lab = parse_labels(LABELS)
    assert lab["application_1_0001"] == {"workload": "WordCount", "label": "normal"}
    assert lab["application_1_0002"]["label"] == "machine down"
    assert lab["application_1_0004"] == {"workload": "PageRank", "label": "disk full"}
    assert set(lab) == {f"application_1_000{i}" for i in range(1, 5)}


def test_load_job(tmp_path):
    d = tmp_path / "application_1_0002"
    d.mkdir()
    (d / "container_01.log").write_text(SAMPLE)
    inc = load_job(d, "application_1_0002", {"workload": "WordCount", "label": "machine down"})
    assert len(inc.events) == 3 and inc.events[0].ts == 0.0
    assert inc.events[2].host == "msra-sa-41"
    assert set(inc.meta["acceptable_causes"]) == LABEL_TO_CAUSES["machine down"]
    assert inc.meta["synthetic"] is False
