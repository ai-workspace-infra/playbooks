"""Contract checks for the JuiceFS-backed obs_archive role and legacy cleanup."""

from pathlib import Path
import re
import unittest

import jinja2
import yaml


ROOT = Path(__file__).resolve().parents[1]
ROLE = ROOT / "roles/vhosts/obs_archive"


def _ansible_bool(value):
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _regex_replace(value, pattern, replacement=""):
    return re.sub(pattern, replacement, str(value))


class ObsArchiveRoleContractTests(unittest.TestCase):
    def test_deprecated_s3fs_victoria_archive_role_is_removed(self):
        self.assertFalse((ROOT / "pull_victoria_archive.yml").exists())
        self.assertFalse((ROOT / "roles/vhosts/victoria_archive").exists())

    def test_entrypoint_targets_localhost_and_dispatches_obs_archive(self):
        playbook = yaml.safe_load((ROOT / "pull_obs_archive.yml").read_text(encoding="utf-8"))
        self.assertEqual(playbook[0]["hosts"], "localhost")
        self.assertEqual(playbook[0]["connection"], "local")
        self.assertTrue(playbook[0]["become"])
        self.assertEqual(playbook[0]["roles"], [{"role": "vhosts/obs_archive"}])

    def test_defaults_enforce_s3_request_cost_optimization_and_no_hardcoded_targets(self):
        defaults = yaml.safe_load((ROLE / "defaults/main.yml").read_text(encoding="utf-8"))

        self.assertFalse(defaults["obs_archive_enabled"])
        self.assertFalse(defaults["obs_archive_decommission"])
        self.assertEqual(defaults["obs_archive_target"], "")
        self.assertEqual(defaults["obs_archive_ingest_domain"], "")
        self.assertEqual(defaults["obs_archive_reader_domain"], "")
        self.assertEqual(defaults["obs_archive_jfs_url"], "")
        self.assertEqual(defaults["obs_archive_jfs_sha256"], "")
        self.assertEqual(defaults["obs_archive_otlp_url"], "")
        self.assertEqual(defaults["obs_archive_otlp_sha256"], "")

        # S3 request-cost defaults
        self.assertNotEqual(defaults["obs_archive_jfs_cache_dir"], "memory")
        self.assertGreaterEqual(defaults["obs_archive_jfs_cache_size_mb"], 1024)
        self.assertTrue(defaults["obs_archive_jfs_writeback"])
        self.assertEqual(defaults["obs_archive_jfs_upload_delay"], "60s")
        self.assertLessEqual(defaults["obs_archive_jfs_max_uploads"], 8)
        self.assertTrue(defaults["obs_archive_jfs_cache_large_write"])
        self.assertEqual(defaults["obs_archive_jfs_cache_eviction"], "lru")
        self.assertEqual(defaults["obs_archive_jfs_attr_cache"], "30s")
        self.assertEqual(defaults["obs_archive_jfs_entry_cache"], "30s")
        self.assertEqual(defaults["obs_archive_jfs_dir_entry_cache"], "30s")
        self.assertEqual(defaults["obs_archive_jfs_open_cache"], "60s")
        self.assertTrue(defaults["obs_archive_jfs_readdir_cache"])
        self.assertEqual(defaults["obs_archive_jfs_prefetch"], 1)
        self.assertLessEqual(defaults["obs_archive_ingest_concurrency"], 8)

    def test_all_yaml_files_parse(self):
        for rel in [
            "defaults/main.yml",
            "handlers/main.yml",
            "tasks/main.yml",
            "tasks/services.yml",
            "tasks/verify.yml",
            "tasks/decommission.yml",
        ]:
            data = yaml.safe_load((ROLE / rel).read_text(encoding="utf-8"))
            self.assertIsNotNone(data, f"{rel} should not be empty")

    def test_templates_render_with_s3_cost_flags_and_least_privilege_isolation(self):
        defaults = yaml.safe_load((ROLE / "defaults/main.yml").read_text(encoding="utf-8"))
        ctx = {
            **defaults,
            "obs_archive_ingest_domain": "obs-ingest.example.test",
            "obs_archive_reader_domain": "obs-archive.example.test",
            "item": {
                "domain": "obs-archive.example.test",
                "cert": "/etc/fluxgate/tls/obs-archive.example.test.fullchain.pem",
                "key": "/etc/fluxgate/tls/obs-archive.example.test.key",
                "port": defaults["obs_archive_reader_port"],
            },
        }
        env = jinja2.Environment(undefined=jinja2.StrictUndefined)
        env.filters["bool"] = _ansible_bool
        env.filters["regex_replace"] = _regex_replace

        juicefs_unit = env.from_string(
            (ROLE / "templates/obs-archive-juicefs.service.j2").read_text(encoding="utf-8")
        ).render(**ctx)
        self.assertIn("--cache-dir=/var/cache/victoria-archive-jfs", juicefs_unit)
        self.assertIn("--cache-size=4096", juicefs_unit)
        self.assertIn("--writeback --upload-delay=60s", juicefs_unit)
        self.assertIn("--cache-large-write", juicefs_unit)
        self.assertIn("--readdir-cache", juicefs_unit)
        self.assertIn("--attr-cache=30s --entry-cache=30s --dir-entry-cache=30s --open-cache=60s", juicefs_unit)
        self.assertIn("--prefetch=1", juicefs_unit)
        self.assertIn("Environment=AWS_EC2_METADATA_DISABLED=true", juicefs_unit)
        self.assertIn("AssertPathExists=/var/lib/victoria-archive-jfs/meta.db", juicefs_unit)
        self.assertIn("ExecStop=/usr/local/bin/juicefs umount /srv/victoria_archive", juicefs_unit)

        ingest_unit = env.from_string(
            (ROLE / "templates/obs-ingest-receiver.service.j2").read_text(encoding="utf-8")
        ).render(**ctx)
        self.assertIn("BindsTo=obs-archive-juicefs.service", ingest_unit)
        self.assertIn("User=victoria-archive", ingest_unit)
        self.assertIn("LoadCredentialEncrypted=auth.yaml:/etc/credstore.encrypted/obs-ingest-auth", ingest_unit)
        self.assertIn("-mode=ingest -port=18438 -concurrency=4", ingest_unit)
        self.assertIn("ReadWritePaths=/srv/victoria_archive", ingest_unit)
        self.assertIn("NoNewPrivileges=yes", ingest_unit)

        reader_unit = env.from_string(
            (ROLE / "templates/obs-archive-reader.service.j2").read_text(encoding="utf-8")
        ).render(**ctx)
        self.assertIn("BindsTo=obs-archive-juicefs.service", reader_unit)
        self.assertIn("User=victoria-archive", reader_unit)
        self.assertIn("LoadCredentialEncrypted=auth.yaml:/etc/credstore.encrypted/obs-archive-auth", reader_unit)
        self.assertIn("-mode=read -port=18439", reader_unit)
        self.assertIn("ReadOnlyPaths=/srv/victoria_archive", reader_unit)

        backup_script = env.from_string(
            (ROLE / "templates/obs-archive-jfs-backup.sh.j2").read_text(encoding="utf-8")
        ).render(**ctx)
        self.assertIn("/usr/local/bin/juicefs dump sqlite3:///var/lib/victoria-archive-jfs/meta.db", backup_script)
        self.assertIn("-mtime +7 -delete", backup_script)

        backup_service = env.from_string(
            (ROLE / "templates/obs-archive-jfs-backup.service.j2").read_text(encoding="utf-8")
        ).render(**ctx)
        self.assertIn("ExecStart=/usr/local/libexec/obs-archive-jfs-backup", backup_service)

        backup_timer = env.from_string(
            (ROLE / "templates/obs-archive-jfs-backup.timer.j2").read_text(encoding="utf-8")
        ).render(**ctx)
        self.assertIn("OnCalendar=daily", backup_timer)

        fluxgate_conf = env.from_string(
            (ROLE / "templates/fluxgate-site.conf.j2").read_text(encoding="utf-8")
        ).render(**ctx)
        self.assertIn("obs-archive.example.test {", fluxgate_conf)
        self.assertIn("reverse_proxy 127.0.0.1:18439", fluxgate_conf)


if __name__ == "__main__":
    unittest.main()
