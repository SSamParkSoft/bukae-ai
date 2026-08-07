import json
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path


REPO = Path(__file__).resolve().parents[1]
SCHEMA_BOOTSTRAP = REPO / "ops" / "production" / "scripts" / "schema-bootstrap.sh"


class ProductionBootstrapContractTest(unittest.TestCase):
    def test_schema_helpers_preserve_database_and_tool_arguments(self):
        with tempfile.TemporaryDirectory(prefix="bukae-schema-contract-") as temp:
            root = Path(temp)
            fake_bin = root / "bin"
            fake_bin.mkdir()
            secrets = root / "secrets"
            secrets.mkdir()
            (root / "compose.yaml").write_text("name: fake\n", encoding="utf-8")
            for name in (
                "postgres_superuser_password",
                "temporal_schema_admin_db_password",
            ):
                secret = secrets / name
                secret.write_text("dummy-value\n", encoding="utf-8")
                secret.chmod(stat.S_IRUSR | stat.S_IWUSR)

            log = root / "calls.log"
            state = root / "schema-state.json"
            (fake_bin / "docker").write_text(
                """#!/usr/bin/env python3
import os
import subprocess
import sys

args = sys.argv[1:]
service = args[args.index('--entrypoint') + 2]
command_index = args.index('-c')
script = args[command_index + 1].replace('/run/secrets/', os.environ['FAKE_SECRET_DIR'] + '/')
positionals = args[command_index + 2:]
env = os.environ.copy()
env['PATH'] = os.environ['FAKE_BIN'] + ':' + env['PATH']
result = subprocess.run(['/bin/sh', '-eu', '-c', script, *positionals], env=env)
sys.exit(result.returncode)
""",
                encoding="utf-8",
            )
            (fake_bin / "psql").write_text(
                """#!/usr/bin/env python3
import json
import os
import sys

args = sys.argv[1:]
with open(os.environ['FAKE_LOG'], 'a', encoding='utf-8') as handle:
    handle.write('psql ' + json.dumps(args) + '\\n')
database = args[args.index('-d') + 1]
sql = args[args.index('-c') + 1]
try:
    with open(os.environ['FAKE_STATE'], encoding='utf-8') as handle:
        state = json.load(handle)
except FileNotFoundError:
    state = {}
if 'to_regclass' in sql:
    if database in state:
        print('public.schema_version')
elif 'curr_version::text' in sql:
    print(state[database])
""",
                encoding="utf-8",
            )
            (fake_bin / "temporal-sql-tool").write_text(
                """#!/usr/bin/env python3
import json
import os
import sys

args = sys.argv[1:]
with open(os.environ['FAKE_LOG'], 'a', encoding='utf-8') as handle:
    handle.write('temporal-sql-tool ' + json.dumps(args) + '\\n')
assert '--plugin=postgres12_pgx' in args
assert '--ep=temporal-postgres' in args
database = next(value.split('=', 1)[1] for value in args if value.startswith('--db='))
command = next(value for value in args if value in ('setup-schema', 'update-schema'))
if command == 'setup-schema':
    version = '0.0'
else:
    version = '1.19' if database == 'temporal' else '1.14'
with open(os.environ['FAKE_STATE'], 'w', encoding='utf-8') as handle:
    json.dump({database: version}, handle)
""",
                encoding="utf-8",
            )
            for executable in fake_bin.iterdir():
                executable.chmod(stat.S_IRUSR | stat.S_IWUSR | stat.S_IXUSR)

            environment = os.environ.copy()
            environment.update(
                {
                    "TEMPORAL_ROOT": str(root),
                    "FAKE_BIN": str(fake_bin),
                    "FAKE_SECRET_DIR": str(secrets),
                    "FAKE_LOG": str(log),
                    "FAKE_STATE": str(state),
                    "PATH": f"{fake_bin}:{environment['PATH']}",
                }
            )
            result = subprocess.run(
                ["/bin/bash", str(SCHEMA_BOOTSTRAP)],
                env=environment,
                text=True,
                capture_output=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("SCHEMA_BOOTSTRAP=PASS", result.stdout)
            calls = log.read_text(encoding="utf-8")
            self.assertIn('"-d", "temporal"', calls)
            self.assertIn('"-d", "temporal_visibility"', calls)
            self.assertNotIn('"-d", "db_query"', calls)
            self.assertEqual(calls.count("temporal-sql-tool"), 4)
            self.assertNotIn("--plugin ", calls)


if __name__ == "__main__":
    unittest.main()
