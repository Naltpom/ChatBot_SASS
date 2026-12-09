"""Service de copie de la base (scripts/db_backup) sans base ni S3 : faux binaires Postgres et faux client S3."""
import re
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from scripts.db_backup import __main__ as cli
from scripts.db_backup import schedule
from scripts.db_backup.config import Settings, parse_database_url
from scripts.db_backup.dump import BackupError, Pg
from scripts.db_backup.storage import S3Storage

PASSWORD = "s3cr3t-p@ss"
URL = f"postgresql+asyncpg://chapote:{PASSWORD.replace('@', '%40')}@db.internal:5432/chatbot_saas"
KEY_RE = re.compile(r"^postgres/(\d{4})/(\d{2})/chapote-\1-\2-\d{2}T\d{6}Z-[0-9a-f]{8}\.dump$")
PACKAGE = Path(__file__).resolve().parents[1] / "scripts" / "db_backup"


class ClientError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class FakeS3:
    """Imite les méthodes de boto3 utilisées ; toute autre méthode appelée (delete_*…) est notée puis refusée."""

    def __init__(self, existing=()):
        self.objects = {k: b"" for k in existing}
        self.calls = []

    def head_object(self, Bucket, Key):
        self.calls.append(("head_object", Key))
        if Key not in self.objects:
            raise ClientError("404")
        return {"Metadata": {}}

    def upload_file(self, path, bucket, key, ExtraArgs=None):
        self.calls.append(("upload_file", key))
        self.objects[key] = Path(path).read_bytes()

    def __getattr__(self, name):
        def refused(*a, **kw):
            self.calls.append((name, None))
            raise AssertionError(f"appel S3 interdit : {name}")
        return refused


class FakePg:
    """Faux binaires : versions choisies, dump écrit, requêtes psql notées (argv, env, stdin)."""

    def __init__(self, client="pg_dump (PostgreSQL) 15.10 (Debian 15.10-1.pgdg120+1)", server_num="150010"):
        self.client, self.server_num = client, server_num
        self.calls = []
        self.next_id = 0

    def __call__(self, argv, env, stdin, timeout):
        self.calls.append((list(argv), dict(env), stdin))
        name = Path(argv[0]).name
        out = ""
        if name == "pg_dump" and "--version" in argv:
            out = self.client
        elif name == "pg_dump":
            path = next(a.split("=", 1)[1] for a in argv if a.startswith("--file="))
            Path(path).write_bytes(b"PGDMP fausse copie")
        elif name == "psql" and "server_version_num" in stdin:
            out = f"{self.server_num}|15.10 (Debian 15.10-1.pgdg120+1)"
        elif name == "psql" and "RETURNING id" in stdin:
            self.next_id += 1
            out = str(self.next_id)
        return subprocess.CompletedProcess(argv, 0, out, "")

    def psql_writes(self):
        return [(argv, stdin) for argv, _, stdin in self.calls if Path(argv[0]).name == "psql"
                and ("UPDATE" in stdin or "INSERT" in stdin)]


def _settings():
    return Settings(database_url=URL, s3_endpoint="https://s3.example", s3_region="gra", s3_bucket="b",
                    s3_access_key_id="id", s3_secret_access_key="cle-secrete")


def _pg(fake):
    return Pg(parse_database_url(URL), "", fake)


def _vars(argv):
    return dict(argv[i + 1].split("=", 1) for i, a in enumerate(argv) if a == "-v")


def test_existing_key_is_refused_without_upload():
    s3, fake = FakeS3(), FakePg()
    s3.head_object = lambda Bucket, Key: (s3.calls.append(("head_object", Key)), {})[1]
    with pytest.raises(BackupError) as e:
        cli.run_backup(_settings(), S3Storage(s3, "b"), _pg(fake))
    assert e.value.code == "key_exists"
    assert [c[0] for c in s3.calls] == ["head_object"]
    assert not any(Path(argv[0]).name == "pg_dump" and "--version" not in argv for argv, _, _ in fake.calls)
    writes = fake.psql_writes()
    assert "status = 'failed'" in writes[-1][1] and _vars(writes[-1][0])["code"] == "key_exists"


def test_no_delete_call_anywhere():
    s3 = FakeS3()
    cli.run_backup(_settings(), S3Storage(s3, "b"), _pg(FakePg()))
    assert not [c for c in s3.calls if c[0].startswith("delete")]
    for source in PACKAGE.glob("*.py"):
        assert not re.search(r"delete_object|delete_objects|\.delete\(|remove_object", source.read_text()), source.name


def test_two_backups_give_two_keys_in_the_format(tmp_path):
    s3, fake = FakeS3(), FakePg()
    now = datetime(2027, 2, 8, 2, 15, 0, tzinfo=timezone.utc)
    keys = [cli.run_backup(_settings(), S3Storage(s3, "b"), _pg(fake), now) for _ in range(2)]
    assert keys[0] != keys[1]
    assert all(KEY_RE.match(k) and "2027-02-08T021500Z" in k for k in keys)
    assert [c[0] for c in s3.calls] == ["head_object", "upload_file"] * 2
    ok = [(argv, stdin) for argv, stdin in fake.psql_writes() if "status = 'ok'" in stdin]
    assert len(ok) == 2
    v = _vars(ok[0][0])
    assert v["key"] == keys[0] and len(v["sha"]) == 64 and v["size"] == str(len(b"PGDMP fausse copie"))


def test_temp_dump_file_is_removed_after_upload():
    fake = FakePg()
    cli.run_backup(_settings(), S3Storage(FakeS3(), "b"), _pg(fake))
    dump = next(argv for argv, _, _ in fake.calls if Path(argv[0]).name == "pg_dump" and "--version" not in argv)
    path = Path(next(a.split("=", 1)[1] for a in dump if a.startswith("--file=")))
    assert not path.exists() and not path.parent.exists()
    assert "--format=custom" in dump and any(a.startswith("--lock-wait-timeout=") for a in dump)


def test_database_url_becomes_libpq_parameters_and_password_stays_in_env():
    conn = parse_database_url("postgresql+asyncpg://u:p%2Fw@h.ovh:20184/d?ssl=require")
    assert (conn.host, conn.port, conn.dbname, conn.user, conn.sslmode) == ("h.ovh", 20184, "d", "u", "require")
    assert "p/w" not in repr(conn)
    fake = FakePg()
    Pg(conn, "", fake).server_version()
    argv, env, stdin = fake.calls[0]
    assert env["PGHOST"] == "h.ovh" and env["PGPORT"] == "20184" and env["PGDATABASE"] == "d"
    assert env["PGSSLMODE"] == "require" and env["PGPASSWORD"] == "p/w"
    assert not any("p/w" in a for a in argv) and "p/w" not in (stdin or "")
    assert "DATABASE_URL" not in env and not any(k.startswith("S3_") for k in env)


def test_every_subprocess_of_a_backup_keeps_the_password_out_of_argv():
    fake = FakePg()
    cli.run_backup(_settings(), S3Storage(FakeS3(), "b"), _pg(fake))
    assert fake.calls
    for argv, env, _ in fake.calls:
        assert not any(PASSWORD in a for a in argv)
        assert env["PGPASSWORD"] == PASSWORD


def test_old_pg_dump_fails_and_sends_nothing():
    s3, fake = FakeS3(), FakePg(client="pg_dump (PostgreSQL) 15.10", server_num="160004")
    with pytest.raises(BackupError) as e:
        cli.run_backup(_settings(), S3Storage(s3, "b"), _pg(fake))
    assert e.value.code == "pg_dump_too_old"
    assert s3.calls == []
    argv, stdin = fake.psql_writes()[-1]
    assert "status = 'failed'" in stdin and _vars(argv)["code"] == "pg_dump_too_old"


def test_failure_message_hides_the_password():
    fake = FakePg()

    def failing(argv, env, stdin, timeout):
        if Path(argv[0]).name == "pg_dump" and "--version" not in argv:
            return subprocess.CompletedProcess(argv, 1, "", f"connection to {URL} failed: password {PASSWORD}\nbad")
        return fake(argv, env, stdin, timeout)

    with pytest.raises(BackupError) as e:
        cli.run_backup(_settings(), S3Storage(FakeS3(), "b"), Pg(parse_database_url(URL), "", failing))
    assert e.value.code == "dump_failed"
    assert PASSWORD not in e.value.message and "\n" not in e.value.message
    argv, _ = fake.psql_writes()[-1]
    assert PASSWORD not in _vars(argv)["err"]


def test_missing_storage_settings_is_noted_as_failed():
    fake = FakePg()
    with pytest.raises(BackupError) as e:
        cli.run_backup(Settings(URL, "", "", "", "", ""), None, _pg(fake))
    assert e.value.code == "config_missing" and "S3_BUCKET_BACKUPS" in e.value.message


def test_unexpected_error_of_the_restore_check_is_noted_as_failed(monkeypatch):
    fake = FakePg()

    def broken(*a, **kw):
        raise RuntimeError(f"temp dir full, password {PASSWORD}")
    monkeypatch.setattr(cli.restore_check, "check", broken)
    key, result = cli.run_and_check(_settings(), S3Storage(FakeS3(), "b"), _pg(fake))
    assert (result.ok, result.code) == (False, "restore_unexpected") and PASSWORD not in result.message
    argv, stdin = fake.psql_writes()[-1]
    assert "restore_ok = false" in stdin
    assert _vars(argv)["key"] == key and _vars(argv)["code"] == "restore_unexpected"
    assert PASSWORD not in _vars(argv)["err"]


PARIS = "Europe/Paris"


@pytest.mark.parametrize("now, expected", [
    # Hiver (UTC+1).
    (datetime(2027, 1, 10, 1, 0, tzinfo=timezone.utc), datetime(2027, 1, 10, 2, 15, tzinfo=timezone.utc)),
    (datetime(2027, 1, 10, 2, 15, tzinfo=timezone.utc), datetime(2027, 1, 11, 2, 15, tzinfo=timezone.utc)),
    # Nuit du passage à l'heure d'été (02:00 → 03:00) : 03:15 heure d'été = 01:15 UTC.
    (datetime(2027, 3, 27, 3, 0, tzinfo=timezone.utc), datetime(2027, 3, 28, 1, 15, tzinfo=timezone.utc)),
    (datetime(2027, 3, 28, 1, 15, tzinfo=timezone.utc), datetime(2027, 3, 29, 1, 15, tzinfo=timezone.utc)),
    # Nuit du retour à l'heure d'hiver (03:00 → 02:00) : 03:15 heure d'hiver = 02:15 UTC.
    (datetime(2027, 10, 30, 12, 0, tzinfo=timezone.utc), datetime(2027, 10, 31, 2, 15, tzinfo=timezone.utc)),
])
def test_next_run_follows_paris_time(now, expected):
    assert schedule.next_run(now, "03:15", PARIS) == expected


def test_next_run_on_a_skipped_local_hour_falls_after_the_jump():
    now = datetime(2027, 3, 27, 12, 0, tzinfo=timezone.utc)
    assert schedule.next_run(now, "02:30", PARIS) == datetime(2027, 3, 28, 1, 30, tzinfo=timezone.utc)


def test_catch_up_at_start_without_a_good_copy_in_24_hours():
    now = datetime(2027, 2, 8, 12, 0, tzinfo=timezone.utc)
    assert schedule.needs_catch_up(None, now)
    assert schedule.needs_catch_up(now - timedelta(hours=24), now)
    assert not schedule.needs_catch_up(now - timedelta(hours=23, minutes=59), now)


def test_last_ok_is_read_from_the_runs_table():
    from scripts.db_backup import runs

    def answer(argv, env, stdin, timeout):
        return subprocess.CompletedProcess(argv, 0, "2027-02-07T02:16:40\n", "")

    assert runs.last_ok(Pg(parse_database_url(URL), "", answer)) == datetime(2027, 2, 7, 2, 16, 40,
                                                                             tzinfo=timezone.utc)
