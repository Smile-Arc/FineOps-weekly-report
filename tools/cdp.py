# -*- coding: utf-8 -*-
"""最小 CDP(Chrome DevTools Protocol) 客户端：手写 RFC6455 WebSocket + CDP 消息层。
只依赖标准库，可打包进 exe。"""
import base64
import hashlib
import json
import os
import socket
import struct
import time


class WSClient:
    """极简 WebSocket 客户端（文本帧，自动处理分片/ping/pong/close）"""

    def __init__(self, host, port, path):
        self.sock = socket.create_connection((host, port), timeout=30)
        self.sock.settimeout(30)
        key = base64.b64encode(os.urandom(16)).decode()
        req = (f"GET {path} HTTP/1.1\r\n"
               f"Host: {host}:{port}\r\n"
               "Upgrade: websocket\r\n"
               "Connection: Upgrade\r\n"
               f"Sec-WebSocket-Key: {key}\r\n"
               "Sec-WebSocket-Version: 13\r\n\r\n")
        self.sock.sendall(req.encode())
        # 读握手响应头
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.sock.recv(4096)
        head, _, rest = buf.partition(b"\r\n\r\n")
        status = head.split(b"\r\n")[0].decode()
        if "101" not in status:
            raise RuntimeError(f"WebSocket 握手失败: {status}")
        accept = base64.b64encode(
            hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
        if accept.encode() not in head:
            raise RuntimeError("Sec-WebSocket-Accept 校验失败")
        self._buf = rest          # 握手响应可能已带部分帧数据
        self._recv_buf = b""

    # ---------- 帧收发 ----------
    def _send_frame(self, opcode: int, payload: bytes):
        mask = os.urandom(4)
        n = len(payload)
        header = bytes([0x80 | opcode])
        if n < 126:
            header += bytes([0x80 | n])
        elif n < 65536:
            header += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            header += bytes([0x80 | 127]) + struct.pack(">Q", n)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(header + mask + masked)

    def _recv_exact(self, n: int) -> bytes:
        while len(self._recv_buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ConnectionError("连接被关闭")
            self._recv_buf += chunk
        out, self._recv_buf = self._recv_buf[:n], self._recv_buf[n:]
        return out

    def _recv_frame(self):
        b1, b2 = self._recv_exact(2)
        fin, opcode = b1 & 0x80, b1 & 0x0F
        masked, ln = b2 & 0x80, b2 & 0x7F
        if ln == 126:
            ln = struct.unpack(">H", self._recv_exact(2))[0]
        elif ln == 127:
            ln = struct.unpack(">Q", self._recv_exact(8))[0]
        mask = self._recv_exact(4) if masked else None
        payload = self._recv_exact(ln)
        if mask:
            payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        return fin, opcode, payload

    def send_json(self, obj):
        self._send_frame(0x1, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def recv_message(self, timeout: float = 60):
        """收完整消息（处理分片/ping），返回 dict；超时抛 socket.timeout"""
        self.sock.settimeout(timeout)
        frags, opcode0 = [], None
        while True:
            fin, opcode, payload = self._recv_frame()
            if opcode == 0x9:                     # ping → pong
                self._send_frame(0xA, payload)
                continue
            if opcode == 0x8:
                raise ConnectionError("收到 close 帧")
            if opcode in (0x1, 0x2):
                opcode0 = opcode
            frags.append(payload)
            if fin:
                data = b"".join(frags)
                if opcode0 == 0x2:
                    return {"__binary__": data}
                return json.loads(data.decode("utf-8"))

    def close(self):
        try:
            self._send_frame(0x8, b"")
        except Exception:
            pass
        self.sock.close()


class CDPPage:
    """连接某个 target 的 CDP 会话（支持页面/Worker 多会话，支持调方法和收事件）"""

    def __init__(self, ws_url: str, sid: str | None = None, sock: "WSClient | None" = None):
        if sock is not None:
            self.ws = sock
        else:
            rest = ws_url.split("://", 1)[1]
            host, _, path = rest.partition("/")
            path = "/" + path
            h, _, p = host.partition(":")
            self.ws = WSClient(h, int(p or 80), path)
        self.sid = sid
        self._id = 0
        self._events = []          # (method, params)
        self.event_handlers = []

    def call(self, method: str, params: dict | None = None, timeout: float = 30):
        self._id += 1
        mid = self._id
        msg = {"id": mid, "method": method, "params": params or {}}
        if self.sid:
            msg["sessionId"] = self.sid
        self.ws.send_json(msg)
        deadline = time.time() + timeout
        while time.time() < deadline:
            m = self.ws.recv_message(timeout=max(1, deadline - time.time()))
            if m.get("id") == mid:
                if "error" in m:
                    raise RuntimeError(f"CDP {method} 错误: {m['error']}")
                return m.get("result", {})
            if "method" in m:
                if self.sid and m.get("sessionId") not in (None, self.sid):
                    continue
                self._events.append((m["method"], m.get("params", {})))
                for h in self.event_handlers:
                    try:
                        h(m["method"], m.get("params", {}))
                    except Exception:
                        pass
        raise TimeoutError(f"等待 {method} 响应超时")

    def attach(self, target_id: str) -> "CDPPage":
        """附加到另一个 target（flatten 模式），返回共享同一条 WS 的新会话"""
        res = self.call("Target.attachToTarget", {"targetId": target_id, "flatten": True})
        return CDPPage(None, sid=res["sessionId"], sock=self.ws)

    def eval_js(self, expression: str, timeout: float = 30):
        res = self.call("Runtime.evaluate", {"expression": expression,
                                             "returnByValue": True}, timeout=timeout)
        return res.get("result", {}).get("value")

    def drain(self, seconds: float, on_event=None):
        """纯收事件 seconds 秒；on_event(method, params) 可选"""
        end = time.time() + seconds
        self.ws.sock.settimeout(1)
        while time.time() < end:
            try:
                msg = self.ws.recv_message(timeout=1)
            except socket.timeout:
                continue
            except TimeoutError:
                continue
            if "method" in msg:
                if on_event:
                    on_event(msg["method"], msg.get("params", {}))

    def close(self):
        self.ws.close()
