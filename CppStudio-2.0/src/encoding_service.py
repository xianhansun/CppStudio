#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""独立编码服务：BOM 判定、严格 UTF-8 校验、GBK/CP936 兼容、混合编码逐段识别
（UTF-8 段与 GBK 段分别解码，含紧邻无分隔 / GBK 低位尾字节）、置信度与字节保真编解码。

设计依据：Dev-C++ 5.11 UTF-8 文本编码治理方案（编码探测与转码边界见下）
  §2.1 EN-1~EN-5 / EN-13、§2.2 判定优先级、§2.3 路线 A 已知限制、§8.1 夹具规范。
与 P0 验收工具 encoding_harness.py 相互独立，不修改、不覆盖 P0 基线。
"""
from __future__ import annotations

try:
    import cppstudio_native as _native
except ModuleNotFoundError as exc:
    if exc.name != "cppstudio_native":
        raise
    _native = None

import codecs
import hashlib
from dataclasses import dataclass, replace

BOM_UTF8 = b"\xef\xbb\xbf"
BOM_UTF16LE = b"\xff\xfe"
BOM_UTF16BE = b"\xfe\xff"

BOM_TABLE = ((BOM_UTF8, "UTF-8 BOM", "utf-8"),
             (BOM_UTF16LE, "UTF-16LE BOM", "utf-16-le"),
             (BOM_UTF16BE, "UTF-16BE BOM", "utf-16-be"))

# 可显式转换的目标编码：key -> (菜单/提示名, 展示名, Python codec, BOM, BOM 名)
# 目标顺序即界面顺序：UTF-8 无 BOM 为默认（Dev-C++/GCC 与分享包推荐格式）。
ENCODING_TARGETS = {
    "utf-8": ("UTF-8（无 BOM）", "UTF-8", "utf-8", b"", "无"),
    "utf-8-bom": ("UTF-8（带 BOM）", "UTF-8", "utf-8", BOM_UTF8, "UTF-8 BOM"),
    "gbk": ("GBK/CP936", "GBK/CP936(ANSI)", "gbk", b"", "无"),
}
DEFAULT_TARGET = "utf-8"

# 判定优先级：BOM > 严格 UTF-8 > GBK 存量优先 > ACP 兜底
PRIORITY = "BOM > FileMeta > Project > Global > StrictUTF8 > Legacy"


@dataclass
class EncodingInfo:
    encoding: str          # 展示名
    codec: str             # Python 编解码器名
    bom: bytes             # 原始 BOM 字节（写回时原样保留）
    bom_name: str
    line_ending: str       # CRLF / LF / MIXED / NONE
    final_newline: bool
    confidence: str        # High / Medium / Low
    note: str
    mixed: bool = False
    replace_count: int = 0

    @property
    def needs_confirm(self) -> bool:
        return self.mixed or self.confidence == "Low" or self.replace_count > 0


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _line_stats(payload: bytes) -> tuple[str, bool]:
    crlf = payload.count(b"\r\n")
    lf = payload.count(b"\n") - crlf
    if crlf and not lf:
        ending = "CRLF"
    elif lf and not crlf:
        ending = "LF"
    elif crlf:
        ending = "MIXED"
    else:
        ending = "NONE"
    return ending, payload.endswith(b"\n") or payload == b""


# 判定「可信文本」的码位区间：CJK、扩展汉字、全角标点、常见标点/箭头/符号、emoji。
# 用于区分「真实中文/符号」与「另一种编码被误读出的生僻字乱码」。
_PLAUSIBLE_RANGES = ((0x2000, 0x27BF), (0x3000, 0x303F), (0x3400, 0x4DBF),
                     (0x4E00, 0x9FFF), (0xFF00, 0xFFEF), (0x1F300, 0x1FAFF))

# 逐段识别的编码状态：UTF-8 / GBK / 未知（也用作起始状态）
_ST_UTF8, _ST_GBK, _ST_NONE = 0, 1, 2
_NEG = float("-inf")
# 安全切块上限：字节 < 0x40 不可能是 GBK 尾字节（0x40-0xFE）或 UTF-8 续字节（0x80-0xBF），
# 因此在这些字节之后切块不会截断多字节字符，可把大文件拆成小块做动态规划。
_SAFE_CHUNK = 16384


def _is_plausible_char(ch: str) -> bool:
    o = ord(ch)
    for a, b in _PLAUSIBLE_RANGES:
        if a <= o <= b:
            return True
    return False


def _plausible_text(text: str) -> float:
    """非 ASCII 字符中可信字符（中文/全角标点/符号/emoji）的占比。

    用于区分「真实中文内容」与「GBK 字节被按 UTF-8 误读出的拉丁乱码」：
    真正的中文内容该占比高，乱码段接近 0。
    """
    chars = [ch for ch in text if ord(ch) >= 0x80]
    if not chars:
        return 1.0
    return sum(1 for ch in chars if _is_plausible_char(ch)) / len(chars)


def _utf8_seq_at(buf: bytes, i: int) -> tuple[str, int] | None:
    """尝试在 i 处解析一个严格合法的 UTF-8 序列，返回 (字符, 字节数) 或 None。"""
    b0 = buf[i]
    if 0xC2 <= b0 <= 0xDF:
        size = 2
    elif 0xE0 <= b0 <= 0xEF:
        size = 3
    elif 0xF0 <= b0 <= 0xF4:
        size = 4
    else:
        return None
    if i + size > len(buf):
        return None
    try:
        ch = buf[i:i + size].decode("utf-8")
    except UnicodeDecodeError:
        return None
    return (ch, size) if len(ch) == 1 else None


def _gbk_char_at(buf: bytes, i: int) -> str | None:
    """尝试在 i 处解析一个合法 GBK 双字节字符（尾字节允许 0x40-0x7E 的 ASCII 区间）。"""
    if i + 2 > len(buf):
        return None
    b0, b1 = buf[i], buf[i + 1]
    if not (0x81 <= b0 <= 0xFE and 0x40 <= b1 <= 0xFE and b1 != 0x7F):
        return None
    try:
        ch = buf[i:i + 2].decode("gbk")
    except UnicodeDecodeError:
        return None
    return ch if len(ch) == 1 else None


def _dp_decode_chunk(chunk: bytes) -> list[tuple[str, str]]:
    """对一段字节做动态规划，取「UTF-8 序列 / GBK 双字节 / 未知字节」总得分最高的切分。

    评分规则（每字符）：
      - UTF-8 合法序列：可信字符 2.0 + 0.2×(长度-2)，非可信（拉丁等）0.6 + 0.1×(长度-2)；
      - GBK 合法双字节：可信字符 0.8，非可信 0.3；
      - 连续使用同一编码有 0.4 加成（避免在两套编码间逐字符抖动）；
      - 都无法解码的单字节记 U+FFFD（unknown）并扣 3.0 分。
    这样「UTF-8 中文」不会被拆成两个 GBK 乱码，「GBK 中文」也不会被误当成 UTF-8；
    两者紧邻（中间没有 ASCII 分隔）时同样能正确拆开。
    """
    n = len(chunk)
    dp = [[_NEG, _NEG, _NEG] for _ in range(n + 1)]
    back = [None] * (n + 1)          # back[i][state] = (prev_i, prev_state, codec, char)
    dp[0][_ST_NONE] = 0.0
    for i in range(n):
        d0, d1, d2 = dp[i]
        if d0 == _NEG and d1 == _NEG and d2 == _NEG:
            continue
        b = chunk[i]
        if b < 0x80:
            # ASCII 字节恒为单字节，保持上一个非 ASCII 判定状态（一致性加成跨 ASCII 延续）
            for ps, base in ((_ST_UTF8, d0), (_ST_GBK, d1), (_ST_NONE, d2)):
                if base == _NEG or base <= dp[i + 1][ps]:
                    continue
                dp[i + 1][ps] = base
                if back[i + 1] is None:
                    back[i + 1] = [None, None, None]
                back[i + 1][ps] = (i, ps, "ascii", chr(b))
            continue
        cands = []                   # (长度, 新状态, codec, 字符, 得分)
        u = _utf8_seq_at(chunk, i)
        if u is not None:
            ch, size = u
            score = (2.0 + 0.2 * (size - 2)) if _is_plausible_char(ch) \
                else (0.6 + 0.1 * (size - 2))
            cands.append((size, _ST_UTF8, "utf-8", ch, score))
        g = _gbk_char_at(chunk, i)
        if g is not None:
            cands.append((2, _ST_GBK, "gbk", g, 0.8 if _is_plausible_char(g) else 0.3))
        cands.append((1, _ST_NONE, "unknown", "\ufffd", -3.0))
        for ps, base in ((_ST_UTF8, d0), (_ST_GBK, d1), (_ST_NONE, d2)):
            if base == _NEG:
                continue
            for size, ns, codec, ch, score in cands:
                val = base + score + (0.4 if ns == ps and ns != _ST_NONE else 0.0)
                nxt = dp[i + size]
                if val <= nxt[ns]:
                    continue
                nxt[ns] = val
                if back[i + size] is None:
                    back[i + size] = [None, None, None]
                back[i + size][ns] = (i, ps, codec, ch)
    end = max((_ST_UTF8, _ST_GBK, _ST_NONE), key=lambda s: dp[n][s])
    tokens = []
    pos, ps = n, end
    while pos > 0:
        item = back[pos][ps] if back[pos] is not None else None
        if item is None:             # 理论上不可达：unknown 候选保证每个位置都有路径
            tokens.append(("unknown", "\ufffd"))
            pos -= 1
            ps = _ST_NONE
            continue
        pi, prev, codec, ch = item
        tokens.append((codec, ch))
        pos, ps = pi, prev
    tokens.reverse()
    out: list[tuple[str, str]] = []
    for codec, text in tokens:
        if out and out[-1][0] == codec:
            out[-1] = (codec, out[-1][1] + text)
        else:
            out.append((codec, text))
    return out


def _iter_safe_chunks(payload: bytes):
    """按安全边界把 payload 切成不超过 _SAFE_CHUNK 的块（<0x40 的字节之后）。"""
    start, n = 0, len(payload)
    while start < n:
        end = n
        if n - start > _SAFE_CHUNK:
            j = start + _SAFE_CHUNK
            while j < n and payload[j] >= 0x40:
                j += 1
            if j < n:
                end = j + 1
        yield payload[start:end]
        start = end


def analyze_segments(payload: bytes) -> list[tuple[str, str]]:
    """把字节流逐段识别为 ascii / utf-8 / gbk / unknown，返回 [(codec, 文本)]。

    纯 ASCII 与整块合法 UTF-8 走快速路径；其余进入动态规划逐字节判定，
    因此「UTF-8 与 GBK 紧邻、中间没有 ASCII 分隔」以及「GBK 尾字节落在 0x40-0x7E」
    的情况都能正确识别。unknown 段即无法用任一编码解码的字节（每字节一个 U+FFFD）。
    """
    if _native is not None:
        return _native.analyze_segments(payload)
    segs: list[tuple[str, str]] = []

    def add(codec: str, text: str):
        if not text:
            return
        if segs and segs[-1][0] == codec:
            segs[-1] = (codec, segs[-1][1] + text)
        else:
            segs.append((codec, text))

    for chunk in _iter_safe_chunks(payload):
        if not chunk:
            continue
        if chunk.isascii():
            add("ascii", chunk.decode("ascii"))
            continue
        try:
            t = chunk.decode("utf-8")
        except UnicodeDecodeError:
            t = None
        if t is not None and _plausible_text(t) >= 0.5:
            add("utf-8", t)
            continue
        for codec, text in _dp_decode_chunk(chunk):
            add(codec, text)
    return segs


def decode_hybrid(payload: bytes) -> tuple[str, int]:
    """混合编码逐段解码：UTF-8 段按 UTF-8、GBK 段按 GBK，无法识别字节记 U+FFFD。

    返回 (合并后的文本, 无法识别的字节数)。不会把 UTF-8 段按 GBK 误读成乱码（反之亦然）。
    """
    segs = analyze_segments(payload)
    text = "".join(t for _codec, t in segs)
    unknown = sum(len(t) for codec, t in segs if codec == "unknown")
    return text, unknown


def _inspect(data: bytes):
    if _native is not None:
        return _native.inspect_bytes(data)
    skip = next((len(raw) for raw, _, _ in BOM_TABLE if data.startswith(raw)), 0)
    payload = data[skip:]
    ending, final = _line_stats(payload)
    if skip == 2:
        kind = "utf16"
    elif payload.isascii():
        kind = "ascii"
    else:
        try:
            text = payload.decode("utf-8")
        except UnicodeDecodeError:
            kind = "invalid"
        else:
            kind = "utf8" if skip or _plausible_text(text) >= 0.5 else "ambiguous"
    return skip, ending, final, kind


def detect(data: bytes) -> EncodingInfo:
    skip, ending, final, kind = _inspect(data)
    bom, payload = data[:skip], data[skip:]
    bom_name, codec = next(((name, c) for raw, name, c in BOM_TABLE if bom == raw),
                           ("无", ""))
    if bom and bom != BOM_UTF8:
        return EncodingInfo(bom_name.replace(" BOM", ""), codec, bom, bom_name,
                            ending, final, "High", "UTF-16 需显式转换为 UTF-8/GBK")
    if bom == BOM_UTF8 and kind == "invalid":
        return EncodingInfo("UTF-8", "utf-8", bom, bom_name, ending, final,
                            "Low", "BOM 声明 UTF-8 但正文含非法字节, 需用户确认",
                            mixed=True)
    if kind == "ascii" and not bom:
        return EncodingInfo("ASCII/UTF-8(编码无关)", "utf-8", bom, bom_name,
                            ending, final, "High", "")
    if kind in ("ascii", "utf8"):
        return EncodingInfo("UTF-8", "utf-8", bom, bom_name, ending, final, "High", "")
    if kind == "ambiguous":
        segs = analyze_segments(payload)
        if any(c == "gbk" for c, _t in segs) and not any(c == "utf-8" for c, _t in segs):
            return EncodingInfo("GBK/CP936(ANSI)", "gbk", bom, bom_name, ending, final,
                                "Low", "歧义: 存量优先, 需用户确认")
        return EncodingInfo("UTF-8", "utf-8", bom, bom_name, ending, final,
                            "High", "")

    # 严格 UTF-8 失败：逐段识别 UTF-8 / GBK 字节序列（EN-3 / EN-13）。
    # 混合编码不再整篇按 GBK 解码，而是打开时逐段解码、转换时统一编码。
    segs = analyze_segments(payload)
    has_u = any(c == "utf-8" for c, _t in segs)
    has_g = any(c == "gbk" for c, _t in segs)
    has_unk = any(c == "unknown" for c, _t in segs)
    if has_u and has_g:
        return EncodingInfo("混合编码", "gbk", bom, bom_name, ending, final,
                            "Low", "同时检出 UTF-8 与 GBK 字节序列；打开时按段识别显示，转换时统一编码",
                            mixed=True)
    if has_u and not has_g:
        return EncodingInfo("UTF-8", "utf-8", bom, bom_name, ending, final,
                            "Low", "含无法识别的字节, 打开时按段识别并保留替换符",
                            mixed=True)
    if has_g and not has_u:
        if has_unk:
            return EncodingInfo("GBK/CP936(ANSI)", "gbk", bom, bom_name, ending, final,
                                "Low", "含无法识别的字节, 打开时按段识别并保留替换符",
                                mixed=True)
        return EncodingInfo("GBK/CP936(ANSI)", "gbk", bom, bom_name, ending, final,
                            "Medium", "")
    return EncodingInfo("GBK/CP936(ANSI)", "gbk", bom, bom_name, ending, final,
                        "Low", "按 ACP 原样打开, 不转码; 需用户确认",
                        mixed=True)


def normalize_lines(text: str) -> str:
    """把编辑器/文档的段落分隔符统一成 \\n，用于「是否修改」判定。"""
    return text.replace("\r\n", "\n").replace("\r", "\n").replace("\u2029", "\n")


def decode_document(data: bytes, info: EncodingInfo | None = None) -> tuple[str, EncodingInfo]:
    info = info or detect(data)
    payload = data[len(info.bom):] if info.bom else data
    if info.mixed and info.codec in ("utf-8", "gbk"):
        # 混合编码 / 含非法字节：逐段解码（UTF-8 段按 UTF-8、GBK 段按 GBK），
        # 避免整篇单编码解码把另一编码的段落变成乱码；无法识别字节才记 U+FFFD。
        text, _unknown = decode_hybrid(payload)
        text = normalize_lines(text)
        info.replace_count = text.count("\ufffd")
        return text, info
    text = _native.decode_body(payload, info.codec) if _native is not None else None
    if text is None:  # UTF-16 或手工指定的错误编码，沿用原有替换符行为
        text = payload.decode(info.codec, errors="replace")
    info.replace_count = text.count("\ufffd")
    return normalize_lines(text), info


def target_info(target: str, base: EncodingInfo) -> EncodingInfo:
    """按目标编码生成新的 EncodingInfo；保留原换行/末尾换行策略。

    target 取值见 ENCODING_TARGETS（utf-8 / utf-8-bom / gbk）。
    """
    if target not in ENCODING_TARGETS:
        raise ValueError("未知目标编码: %r" % (target,))
    _label, name, codec, bom, bom_name = ENCODING_TARGETS[target]
    return replace(base, encoding=name, codec=codec, bom=bom, bom_name=bom_name,
                   confidence="High", note="", mixed=False, replace_count=0)


def encode_as(text: str, info: EncodingInfo) -> bytes:
    """按 info 的编码 / BOM / 换行 / 末尾换行直接编码，不做「未修改原字节短路」。

    供编码转换（如 GBK → UTF-8）与按新编码强制写回使用。
    """
    body = normalize_lines(text)
    eol = "\r\n" if info.line_ending in ("CRLF", "MIXED") else "\n"
    body = body.replace("\n", eol)
    has_final = body.endswith(eol)
    if info.final_newline and not has_final:
        body += eol
    elif not info.final_newline and has_final:
        body = body[:-len(eol)]
    encoded = _native.encode_body(body, info.codec) if _native is not None else None
    if encoded is None:  # 保留 UnicodeEncodeError 的具体字符和位置
        encoded = body.encode(info.codec, errors="strict")
    return info.bom + encoded


def encode_document(text: str, info: EncodingInfo, original_bytes: bytes,
                    original_text: str | None = None) -> bytes:
    """字节保真写回：未修改时原样返回原字节（sha256 100% 全等）。

    已修改时按原编码 / 原 BOM / 原换行 / 原末尾换行策略重建，避免 BOM 增殖与换行漂移。
    """
    if original_text is not None and normalize_lines(text) == normalize_lines(original_text):
        return original_bytes
    return encode_as(text, info)


def decode_output(data: bytes, policy: str = "UTF8ThenACP") -> str:
    """编译/运行输出解码：UTF-8 优先，ACP(936) 兜底（方案 G13 / EN-11 / R8）。"""
    if policy == "UTF8ThenACP":
        for codec in ("utf-8", "gbk"):
            try:
                return data.decode(codec)
            except UnicodeDecodeError:
                continue
        return data.decode("utf-8", errors="replace")
    return data.decode("gbk", errors="replace")


def _looks_truncated_utf8(buf: bytes) -> bool:
    """buf 是否只是在末尾被截断了一个合法 UTF-8 多字节序列。"""
    n = len(buf)
    for cut in (1, 2, 3):
        if cut > n:
            break
        head, tail = buf[:-cut], buf[-cut:]
        try:
            head.decode("utf-8")
        except UnicodeDecodeError:
            continue
        b0 = tail[0]
        need = (2 if 0xC2 <= b0 <= 0xDF else 3 if 0xE0 <= b0 <= 0xEF
                else 4 if 0xF0 <= b0 <= 0xF4 else 0)
        if need and len(tail) < need and all(0x80 <= b < 0xC0 for b in tail[1:]):
            return True
    return False


class StreamDecoder:
    """流式输出解码器：跨多次 read 保持多字节字符完整，自动判定 UTF-8 / GBK。

    与 decode_output 的优先级一致（UTF-8 优先、GBK 兜底），但 QProcess/管道每次
    read 可能把中文字符切成两半：本类按块累积、用增量解码器缓存残缺尾字节，避免
    在块边界产生 U+FFFD。判定规则：
    - 纯 ASCII 直接提交（两种编码等价）；
    - 严格 UTF-8 且内容像正常中文/符号 → 选定 UTF-8；
    - 严格 UTF-8 但解出的是不可信字符、同时 GBK 能解出可信中文 → 暂存等下一块
      （应对 GBK 双字节恰好构成合法 UTF-8 序列的情况）；
    - 末尾只是残缺 UTF-8 序列 → 暂存等下一块；
    - 其他情况按 GBK 流式解码。
    final=True 时强制判定并冲刷解码器缓存。
    """

    _PROBE_LIMIT = 64

    def __init__(self, policy: str = "UTF8ThenACP"):
        self.policy = policy
        self._codec: str | None = None
        self._decoder = None
        self._buf = bytearray()

    def feed(self, data: bytes, final: bool = False) -> str:
        if self._codec is not None:
            try:
                return self._decoder.decode(data or b"", final)
            except UnicodeDecodeError:
                return (data or b"").decode(self._codec, errors="replace")
        self._buf.extend(data or b"")
        buf = bytes(self._buf)
        if not buf:
            return ""
        if buf.isascii():
            self._buf.clear()
            return buf.decode("ascii")
        if final:
            codec = self._decide(buf)
        else:
            codec = self._probe(buf)
            if codec is None:
                return ""                  # 信息不足，继续缓冲
        self._codec = codec
        self._decoder = codecs.getincrementaldecoder(codec)(errors="replace")
        self._buf.clear()
        return self._decoder.decode(buf, final)

    def flush(self) -> str:
        """冲刷尚未提交的缓存（等价于 feed(b"", final=True)）。"""
        return self.feed(b"", final=True)

    def _decide(self, buf: bytes) -> str:
        if self.policy != "UTF8ThenACP":
            return "gbk"
        try:
            buf.decode("utf-8")
        except UnicodeDecodeError:
            return "gbk"
        return "utf-8"

    def _probe(self, buf: bytes) -> str | None:
        try:
            text8 = buf.decode("utf-8")
        except UnicodeDecodeError:
            if _looks_truncated_utf8(buf):
                return None
            return "gbk"
        if self.policy != "UTF8ThenACP":
            return "gbk"
        if _plausible_text(text8) >= 0.5:
            return "utf-8"
        if len(buf) < self._PROBE_LIMIT and self._gbk_plausible(buf):
            return None
        return "utf-8"

    @staticmethod
    def _gbk_plausible(buf: bytes) -> bool:
        try:
            return _plausible_text(buf.decode("gbk")) >= 0.5
        except UnicodeDecodeError:
            return False


def gbk_outside_report(text: str) -> int:
    """统计 GBK 字符集外字符数。

    保留方案 §2.3 / R14 的说明：路线 A 的 ANSI 内核无法覆盖这些字符。
    本 IDE 为 Unicode 内核，显示与 UTF-8 保存不受限；仅在「导出为 GBK」时需要显式标注。
    """
    if _native is not None:
        return _native.gbk_outside_report(text)
    n = 0
    for ch in text:
        try:
            ch.encode("gbk")
        except UnicodeEncodeError:
            n += 1
    return n


CODEC_TO_CHARSET_ARG = {"utf-8": "UTF-8", "gbk": "GBK", "utf-16-le": "UTF-16LE"}
