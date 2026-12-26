from firstfault.hadoop_audit import inspect_file, run, report


def test_audit_counts_ambiguous_hosts_and_unparsed_record():
    c, events = inspect_file(
        "header\n"
        "2015-10-18 18:01:47,978 INFO [main] org.Logger: MININT-A1\n"
        "2015-10-18 18:04:11,034 ERROR [main] org.Logger: msra-sa-41\n"
        "stack continuation\n"
        "2015-10-18 18:05:28,000 unusual logger format\n")
    assert len(events) == 2
    assert c["files_multiple_host_mentions"] == 1
    assert c["orphan_nonempty_lines"] == c["unparsed_timestamp_lines"] == c["continuation_lines"] == 1


def test_parser_audit_is_aggregate_and_reports_lost_prefix(tmp_path):
    (tmp_path / "abnormal_label.txt").write_text("### WordCount\nDisk full:\n+ application_1_0002\n")
    d = tmp_path / "application_1_0002"
    d.mkdir()
    (d / "c.log").write_text(
        "2015-10-18 18:01:47,978 INFO [main] org.Logger: started\n"
        "2015-10-18 18:04:11,034 ERROR [main] org.Logger: failure\n")
    result = run(tmp_path, cutoff=1)
    assert result["totals"]["applications_first_error_after_cutoff"] == 1
    assert result["source_tree_sha256"] == run(tmp_path, cutoff=1)["source_tree_sha256"]
    assert "not event-level gold" in report(result)
