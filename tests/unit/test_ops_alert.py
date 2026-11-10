"""Tests for ops alerts after consecutive cron/watchdog failures."""

from src.ops_alert import record_failure, record_success, should_notify_failure


class TestOpsAlert:
    def test_notifies_on_third_consecutive_failure(self, temp_data_dir):
        state = temp_data_dir / "fail_count"
        assert should_notify_failure(record_failure(state), threshold=3) is False
        assert should_notify_failure(record_failure(state), threshold=3) is False
        assert should_notify_failure(record_failure(state), threshold=3) is True

    def test_success_resets_counter(self, temp_data_dir):
        state = temp_data_dir / "fail_count"
        record_failure(state)
        record_failure(state)
        record_success(state)
        assert should_notify_failure(record_failure(state), threshold=3) is False
