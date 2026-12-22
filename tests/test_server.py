"""python -m unittest discover tests     (Windows, with the packages in requirements.txt)"""
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

os.environ["HIVE_CONFIG"] = os.path.join(tempfile.gettempdir(), "hive-no-such-config.json")      # the defaults
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import server  # noqa: E402


class FakeLlama(BaseHTTPRequestHandler):
    decoded = 100

    def log_message(self, *args):
        pass

    def do_GET(self):
        FakeLlama.decoded += 50
        body = json.dumps({
            "/props": {"build_info": "b13024-abc1234", "model_path": "D:\\models\\Some-Model-35B-Q4_K_M.gguf", "total_slots": 2},
            "/slots": [{"id": 0, "n_ctx": 65536, "is_processing": True, "id_task": 7, "n_prompt_tokens": 900, "prompt": "never read this",
                        "n_prompt_tokens_processed": 900, "next_token": [{"n_decoded": FakeLlama.decoded}]},
                       {"id": 1, "n_ctx": 65536, "is_processing": False}],
        }[self.path]).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class Names(unittest.TestCase):
    def test_models(self):
        self.assertEqual(server.short_name(r"C:\m\Some-Model-Instruct-Q4_K_M.gguf"), "Some-Model-Instruct")
        self.assertEqual(server.short_name("Big-Model-UD-Q5_K_XL-00001-of-00003.gguf"), "Big-Model")
        with mock.patch.dict(server.CONFIG, hide_in_name=["Qwen4-35B-A3B"]):
            self.assertEqual(server.short_name("Qwen4-35B-A3B-Agent-v1-NVFP4.basalt"), "Agent-v1")
            self.assertEqual(server.short_name("Qwen4-35B-A3B-Q4_K_M.gguf"), "Qwen4-35B-A3B")

    def test_quant(self):
        self.assertEqual(server.quant_of("Some-Model-Q4_K_M.gguf"), "Q4_K_M")
        self.assertEqual(server.quant_of("Big-Model-UD-Q5_K_XL-00001-of-00003.gguf"), "UD-Q5_K_XL")
        self.assertIsNone(server.quant_of(None))

    def test_hardware(self):
        self.assertEqual(server.hardware_name("NVIDIA GeForce RTX 5090 Laptop GPU"), "RTX 5090 Laptop")
        self.assertEqual(server.hardware_name("Intel(R) Core(TM) Ultra 9 275HX"), "Ultra 9 275HX")
        self.assertEqual(server.hardware_name("AMD Ryzen 9 7950X 16-Core Processor"), "Ryzen 9 7950X")


class LlamaServer(unittest.TestCase):
    def test_poll(self):
        srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeLlama)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            with mock.patch.object(server, "LLAMA", f"http://127.0.0.1:{srv.server_address[1]}"):
                model, tail = server.Model(), server.LogTail()
                model.poll(tail)
                m = model.poll(tail)
        finally:
            srv.shutdown()
            srv.server_close()
        self.assertEqual((m["backend"], m["phase"], m["generating"]), ("llama", "generating", 1))
        self.assertGreater(m["tps"], 0)
        self.assertEqual({k: m["specs"][k] for k in ("name", "quant", "version", "ctx", "sessions")},
                         {"name": "Some-Model-35B", "quant": "Q4_K_M", "version": "b13024", "ctx": 65536, "sessions": 2})
        self.assertNotIn("never read this", json.dumps(m))
        rows = server.Sessions().update(m, None)
        self.assertEqual([(r["phase"], r["ctx"]) for r in rows], [("generating", m["ctx"])])

    def test_nobody_there(self):
        with mock.patch.object(server, "LLAMA", "http://127.0.0.1:9"):
            self.assertFalse(server.Model().poll(server.LogTail())["online"])


class Log(unittest.TestCase):
    def test_finished_request(self):
        t = server.LogTail()
        for line in ("slot print_timing: id 0 | task 5 | prompt eval time =     100.00 ms /   1000 tokens",
                     "slot print_timing: id 0 | task 5 |        eval time =    2000.00 ms /    300 tokens",
                     "slot release: id  0 | task 5 | stop processing: n_tokens = 1300"):
            t.parse(line)
        self.assertEqual((t.last["prefill_tps"], t.last["gen_tps"], t.last["context"]), (10000, 150, 1300))


class Programs(unittest.TestCase):
    def test_defaults(self):
        with mock.patch.object(server.psutil, "process_iter", return_value=[mock.Mock(info={"name": "opencode.exe"})]):
            v = server.Services().poll()
        self.assertTrue(v["agent"])
        self.assertEqual([x.get("label", "model") for x in v["list"]], ["OC", "model", "Docker"])
        self.assertEqual([x.get("on") for x in v["list"]], [True, None, False])


if __name__ == "__main__":
    unittest.main()
