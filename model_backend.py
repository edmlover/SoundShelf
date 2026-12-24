"""Keeps one optional CLAP2 worker warm without adding Torch to the main engine."""

import ctypes
import json
import os
import queue
import subprocess
import sys
import threading
from pathlib import Path

import numpy as np
import soxr

from analyze import Encoder
from catalog import HOME


TIERS = ("xxs", "xs", "small", "medium", "large")


class Clap2Encoder(Encoder):
    def __init__(self, params):
        tier = params["model"]
        labels = HOME / "models" / "clap2-labels" / f"{tier}.npz"
        self.load_labels(labels)
        args = [
            params["python"], "-X", "utf8", "-u", str(HOME / "clap2_worker.py"),
            "--model", params["modelPath"], "--threads", str(params["threads"]),
            "--device", params["device"],
        ]
        frozen = os.name == "nt" and getattr(sys, "frozen", False)
        if frozen:
            ctypes.windll.kernel32.SetDllDirectoryW(None)
        try:
            self.process = subprocess.Popen(
                args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        finally:
            if frozen:
                ctypes.windll.kernel32.SetDllDirectoryW(sys._MEIPASS)
        self.messages = queue.Queue()
        self.hot = False
        threading.Thread(target=self.read, daemon=True).start()
        try:
            ready = self.receive()
            self.device = ready["device"]
        except Exception:
            self.close()
            raise

    def read(self):
        try:
            for line in self.process.stdout:
                self.messages.put(json.loads(line))
        finally:
            self.messages.put({"error": "CLAP2 运行进程已退出，请到模型管理检查运行环境"})

    def receive(self):
        try:
            response = self.messages.get(timeout=120)
        except queue.Empty:
            self.close()
            raise RuntimeError("CLAP2 响应超时，检查模型盘和运行环境") from None
        if response.get("error"):
            raise RuntimeError(response["error"])
        return response

    def encode(self, data):
        samples = np.ascontiguousarray(soxr.resample(data.ravel(), 48000, 32000), dtype="<f4")[:960000]
        self.process.stdin.write(f"{len(samples)}\n".encode("ascii"))
        self.process.stdin.write(memoryview(samples).cast("B"))
        self.process.stdin.flush()
        result = np.asarray(self.receive()["vector"], dtype=np.float32)
        self.hot = True
        return result

    def close(self):
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait()
        self.process.stdin.close()
        self.process.stdout.close()


class Models:
    def __init__(self):
        self.legacy = None
        self.remote = None

    def key(self, params):
        return tuple(params.get(k) for k in ("model", "device", "threads", "python", "modelPath"))

    def ready(self, params):
        if params["model"] == "clap":
            entry = self.legacy
            return bool(entry and entry[0] == params["threads"])
        entry = self.match(params)
        return bool(entry and entry.hot)

    def match(self, params):
        entry = self.remote
        if entry and entry[0] == self.key(params) and entry[1].process.poll() is None:
            return entry[1]
        return None

    def open(self, params):
        if params["model"] == "clap":
            self.close()
            if not self.ready(params):
                self.legacy = (params["threads"], Encoder(params["threads"]))
            return self.legacy[1], "cpu"
        worker = self.match(params)
        if worker is None:
            self.close()
            worker = Clap2Encoder(params)
            self.remote = (self.key(params), worker)
        return worker, worker.device

    def close(self):
        if self.remote:
            entry, self.remote = self.remote, None
            entry[1].close()
