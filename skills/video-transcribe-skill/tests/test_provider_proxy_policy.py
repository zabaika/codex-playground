from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tarfile
import tempfile
import time
import tomllib
import unittest
from urllib import error, request


SKILL_ROOT = Path(__file__).resolve().parents[1]
PROXY_ENV = ("HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY")


class ProviderProxyPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.deno = shutil.which("deno")
        if not cls.deno:
            raise unittest.SkipTest("Deno is required for provider checks")
        cls.temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.root = Path(cls.temporary.name)
        config = tomllib.loads(
            (SKILL_ROOT / "config/runtime.local.toml").read_text()
        )
        manifest = tomllib.loads(
            (SKILL_ROOT / "config/vendor-manifest.toml").read_text()
        )
        cls.version = manifest["vendor"]["bgutil_provider"]["source_ref"]
        archive = Path(config["artifacts"]["root_dir"]).expanduser()
        archive /= manifest["vendor"]["bgutil_provider"]["archive"]
        with tarfile.open(archive) as handle:
            handle.extractall(cls.root, filter="data")
        cls.server = cls.root / "server"
        cls.env = {
            key: value for key, value in os.environ.items()
            if key.upper() not in (*PROXY_ENV, "NO_PROXY")
        }
        cls.env.update({
            "DENO_DIR": str(cls.root / "empty-deno-cache"),
            "XDG_CACHE_HOME": str(cls.root / "token-cache"),
            "DENO_NO_PROMPT": "1",
            "DENO_NO_UPDATE_CHECK": "1",
        })

    def command(self, entry, *, network=False):
        return [
            self.deno, "run", "--cached-only", "--frozen",
            "--allow-env", "--allow-read", "--allow-write", "--allow-ffi",
            "--allow-net=127.0.0.1" if network else "--deny-net",
            str(self.server / "src" / entry),
        ]

    def test_offline_runtime_matches_reviewed_metadata(self):
        owner = SKILL_ROOT / "third_party/bgutil-provider"
        for name in ("package.json", "package-lock.json", "deno.lock", "deno.json"):
            self.assertEqual((self.server / name).read_bytes(),
                             (owner / name).read_bytes())
        self.assertFalse((self.server / "node_modules/eslint").exists())
        result = subprocess.run(
            [*self.command("generate_once.ts"), "--version"],
            cwd=self.server, env=self.env, capture_output=True,
            text=True, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), self.version)
        probe = '''
import assert from "node:assert/strict";
import { createCanvas } from "canvas";
assert.ok(createCanvas(2, 2).getContext("2d"));
await import("./scripts/check_lockfiles.ts");
'''
        result = subprocess.run(
            [self.deno, "eval", "--cached-only", "--frozen", probe],
            cwd=self.server, env=self.env, capture_output=True,
            text=True, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def test_shared_boundary_rejects_unsafe_proxies_before_fetch(self):
        module = (self.server / "src/session_manager.ts").as_uri()
        probe = r'''
import assert from "node:assert/strict";
const { SessionManager } = await import(Deno.args[0]);
const keys = ["HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY"];
const unsafe = ["pac+ftp://127.0.0.1/proxy.pac",
    "PAC+HTTPS://127.0.0.1/proxy.pac", "pac+file:///proxy.pac",
    "pac+data:text/plain,proxy", "ftp://127.0.0.1/proxy.pac",
    "file:///proxy.pac", "data:text/plain,proxy"];
const safe = ["http", "https", "socks", "socks4", "socks4a",
    "socks5", "socks5h"].map(p => `${p}://127.0.0.1:9`);
let controls = 0;
for (const source of ["argument", ...keys]) {
    for (const proxy of [...unsafe, ...safe]) {
        for (const key of keys) Deno.env.delete(key);
        if (source !== "argument") Deno.env.set(source, proxy);
        const manager = new SessionManager(false);
        let fetches = 0;
        manager.getFetch = (spec) => {
            fetches++;
            spec.asDispatcher({ log() {} });
            throw new Error("validated-proxy");
        };
        await assert.rejects(
            manager.generatePoToken("fixture", source === "argument" ? proxy : "", true),
            (e) => unsafe.includes(proxy)
                ? e.name === "InvalidProxyError" && fetches === 0
                : e.message === "validated-proxy" && fetches === 1,
        );
        controls++;
    }
}
console.log(JSON.stringify({ controls }));
'''
        result = subprocess.run(
            [self.deno, "eval", "--cached-only", "--frozen", probe, module],
            cwd=self.server, env=self.env, capture_output=True,
            text=True, timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["controls"], 56)

    def test_cli_rejects_unsafe_argument_and_environment_without_network(self):
        for source in ("argument", *PROXY_ENV):
            with self.subTest(source=source):
                env = dict(self.env)
                args = ["-c", "fixture", "--bypass-cache"]
                proxy = "pac+ftp://127.0.0.1/proxy.pac"
                if source == "argument":
                    args += ["--proxy", proxy]
                else:
                    env[source] = proxy
                result = subprocess.run(
                    [*self.command("generate_once.ts"), *args],
                    cwd=self.server, env=env, capture_output=True,
                    text=True, timeout=15,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Unsupported proxy protocol", result.stderr)
                self.assertNotIn("NotCapable", result.stderr)

    def test_http_rejects_unsafe_body_and_environment_without_external_network(self):
        for source in ("body", *PROXY_ENV):
            with self.subTest(source=source):
                with socket.socket() as listener:
                    listener.bind(("127.0.0.1", 0))
                    port = listener.getsockname()[1]
                env = dict(self.env)
                body = {"content_binding": "fixture", "bypass_cache": True}
                proxy = "pac+ftp://127.0.0.1/proxy.pac"
                if source == "body":
                    body["proxy"] = proxy
                else:
                    env[source] = proxy
                process = subprocess.Popen(
                    [*self.command("main.ts", network=True),
                     "--host", "127.0.0.1", "--port", str(port)],
                    cwd=self.server, env=env, stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE, text=True,
                )
                try:
                    deadline = time.monotonic() + 15
                    while True:
                        try:
                            with socket.create_connection(("127.0.0.1", port), 0.2):
                                break
                        except OSError:
                            if process.poll() is not None or time.monotonic() >= deadline:
                                self.fail("Provider HTTP server did not start")
                            time.sleep(0.05)
                    call = request.Request(
                        f"http://127.0.0.1:{port}/get_pot",
                        data=json.dumps(body).encode(),
                        headers={"Content-Type": "application/json"},
                    )
                    client = request.build_opener(request.ProxyHandler({}))
                    with self.assertRaises(error.HTTPError) as raised:
                        client.open(call, timeout=5)
                    with raised.exception as response:
                        self.assertEqual(response.code, 400)
                        self.assertIn(
                            "Unsupported proxy protocol",
                            json.load(response)["error"],
                        )
                finally:
                    process.terminate()
                    process.communicate(timeout=5)
