#!/usr/bin/env python3
"""
Slotbound 稀有度概率 Mod — macOS 原生版打包与安装器
上游项目：https://github.com/TokioKaze/-Slotbound-OddsMod- (MIT License)
适配目标：macOS 原生版 Slotbound.app（Universal Mach-O + SBMAC006 / SBIDX006）

用法：
  python3 slotbound_odds_patcher_mac.py [游戏目录或Slotbound.app]              # 安装 / 更新
  python3 slotbound_odds_patcher_mac.py [游戏目录或Slotbound.app] --status     # 检查安装状态
  python3 slotbound_odds_patcher_mac.py [游戏目录或Slotbound.app] --restore    # 恢复原版
  python3 slotbound_odds_patcher_mac.py [游戏目录或Slotbound.app] --dry-run    # 仅内存演练校验，不改动游戏文件
"""

import argparse
import ctypes
import ctypes.util
import hashlib
import hmac
import os
import re
import stat
import struct
import subprocess
import sys

MAGIC = b"SBMAC006"
IDX_MAGIC = b"SBIDX006"
MARKER = b"SlotboundOddsMod"
TARGET = "src/game/luck.lua"
MANIFEST = "src/release_integrity_manifest.bin"
INTEGRITY = "src/release_integrity.lua"
BACKUP_DIRNAME = ".SlotboundOddsMod-backup"

CPU_TYPE_X86_64 = 0x01000007
CPU_TYPE_ARM64 = 0x0100000C

_LANG_OVERRIDE = None


def _is_zh() -> bool:
    if _LANG_OVERRIDE is not None:
        return _LANG_OVERRIDE == "zh"
    env = (os.environ.get("SLOTBOUND_LANG") or os.environ.get("LC_ALL") or os.environ.get("LANG") or "").strip().lower()
    if not env:
        try:
            r = subprocess.run(["defaults", "read", "-g", "AppleLocale"], capture_output=True, text=True, timeout=2)
            env = (r.stdout or "").strip().lower()
        except Exception:
            env = ""
    if not env:
        return False
    return env.startswith("zh")


def tr(zh: str, en: str) -> str:
    return zh if _is_zh() else en


class PatchError(Exception):
    """面向用户的可读错误信息。"""


# ---------------------------------------------------------------- AES-256-GCM 后端
class _OpenSSLAESGCM:
    EVP_CTRL_GCM_SET_IVLEN = 0x9
    EVP_CTRL_GCM_GET_TAG = 0x10
    EVP_CTRL_GCM_SET_TAG = 0x11

    def __init__(self, key: bytes, lib):
        if len(key) != 32:
            raise ValueError("AES-256-GCM 需要 32 字节密钥")
        self._key = key
        self._lib = lib

    def encrypt(self, nonce: bytes, data: bytes, aad: bytes) -> bytes:
        lib = self._lib
        ctx = lib.EVP_CIPHER_CTX_new()
        if not ctx:
            raise RuntimeError("EVP_CIPHER_CTX_new 失败")
        try:
            assert lib.EVP_EncryptInit_ex(ctx, lib.EVP_aes_256_gcm(), None, None, None) == 1
            assert lib.EVP_CIPHER_CTX_ctrl(ctx, self.EVP_CTRL_GCM_SET_IVLEN, len(nonce), None) == 1
            assert lib.EVP_EncryptInit_ex(ctx, None, None, self._key, nonce) == 1
            outlen = ctypes.c_int(0)
            if aad:
                assert lib.EVP_EncryptUpdate(ctx, None, ctypes.byref(outlen), aad, len(aad)) == 1
            out = ctypes.create_string_buffer(len(data) + 16)
            n = 0
            if data:
                assert lib.EVP_EncryptUpdate(ctx, out, ctypes.byref(outlen), data, len(data)) == 1
                n = outlen.value
            finlen = ctypes.c_int(0)
            assert lib.EVP_EncryptFinal_ex(ctx, ctypes.byref(out, n), ctypes.byref(finlen)) == 1
            tag = ctypes.create_string_buffer(16)
            assert lib.EVP_CIPHER_CTX_ctrl(ctx, self.EVP_CTRL_GCM_GET_TAG, 16, tag) == 1
            return out.raw[: n + finlen.value] + tag.raw
        finally:
            lib.EVP_CIPHER_CTX_free(ctx)

    def decrypt(self, nonce: bytes, data: bytes, aad: bytes) -> bytes:
        if len(data) < 16:
            raise ValueError("GCM 密文长度不足")
        ct, tag = data[:-16], data[-16:]
        lib = self._lib
        ctx = lib.EVP_CIPHER_CTX_new()
        if not ctx:
            raise RuntimeError("EVP_CIPHER_CTX_new 失败")
        try:
            assert lib.EVP_DecryptInit_ex(ctx, lib.EVP_aes_256_gcm(), None, None, None) == 1
            assert lib.EVP_CIPHER_CTX_ctrl(ctx, self.EVP_CTRL_GCM_SET_IVLEN, len(nonce), None) == 1
            assert lib.EVP_DecryptInit_ex(ctx, None, None, self._key, nonce) == 1
            outlen = ctypes.c_int(0)
            if aad:
                assert lib.EVP_DecryptUpdate(ctx, None, ctypes.byref(outlen), aad, len(aad)) == 1
            out = ctypes.create_string_buffer(len(ct) + 16)
            n = 0
            if ct:
                assert lib.EVP_DecryptUpdate(ctx, out, ctypes.byref(outlen), ct, len(ct)) == 1
                n = outlen.value
            tag_buf = ctypes.create_string_buffer(tag, 16)
            assert lib.EVP_CIPHER_CTX_ctrl(ctx, self.EVP_CTRL_GCM_SET_TAG, 16, tag_buf) == 1
            finlen = ctypes.c_int(0)
            rc = lib.EVP_DecryptFinal_ex(ctx, ctypes.byref(out, n), ctypes.byref(finlen))
            if rc != 1:
                raise ValueError("AES-GCM 标签校验失败")
            return out.raw[: n + finlen.value]
        finally:
            lib.EVP_CIPHER_CTX_free(ctx)


_AESGCM_FACTORY = None
_AESGCM_BACKEND_NAME = None


def _init_aesgcm():
    global _AESGCM_FACTORY, _AESGCM_BACKEND_NAME
    if _AESGCM_FACTORY is not None:
        return _AESGCM_FACTORY
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM as _CryptoAESGCM
        _AESGCM_FACTORY = _CryptoAESGCM
        _AESGCM_BACKEND_NAME = "cryptography"
        return _AESGCM_FACTORY
    except ImportError:
        pass

    candidates = [
        "/opt/homebrew/lib/libcrypto.3.dylib",
        "/opt/homebrew/opt/openssl@3/lib/libcrypto.3.dylib",
        "/usr/local/lib/libcrypto.3.dylib",
        "/usr/local/opt/openssl@3/lib/libcrypto.3.dylib",
        "/opt/homebrew/lib/libcrypto.dylib",
        "/usr/local/lib/libcrypto.dylib",
    ]
    found = ctypes.util.find_library("crypto")
    if found:
        candidates.append(found)

    last_err = None
    for path in candidates:
        if path.startswith("/") and not os.path.exists(path):
            continue
        try:
            lib = ctypes.CDLL(path)
            lib.EVP_CIPHER_CTX_new.restype = ctypes.c_void_p
            lib.EVP_aes_256_gcm.restype = ctypes.c_void_p
            lib.EVP_EncryptInit_ex.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p]
            lib.EVP_EncryptUpdate.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_int), ctypes.c_char_p, ctypes.c_int]
            lib.EVP_EncryptFinal_ex.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_int)]
            lib.EVP_DecryptInit_ex.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p]
            lib.EVP_DecryptUpdate.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_int), ctypes.c_char_p, ctypes.c_int]
            lib.EVP_DecryptFinal_ex.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_int)]
            lib.EVP_CIPHER_CTX_ctrl.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
            lib.EVP_CIPHER_CTX_free.argtypes = [ctypes.c_void_p]
            # 自检加解密往返
            probe = _OpenSSLAESGCM(bytes(32), lib)
            ct = probe.encrypt(bytes(12), b"slotbound-ok", b"aad")
            assert probe.decrypt(bytes(12), ct, b"aad") == b"slotbound-ok"
            _AESGCM_FACTORY = lambda k, _lib=lib: _OpenSSLAESGCM(k, _lib)
            _AESGCM_BACKEND_NAME = "OpenSSL (%s)" % path
            return _AESGCM_FACTORY
        except Exception as e:
            last_err = e

    raise PatchError(
        "未找到可用的 AES-256-GCM 加密库。\n"
        "请安装 Python cryptography（pip install cryptography）或通过 Homebrew 安装 openssl@3。\n"
        "最后一次尝试错误：%s" % last_err
    )


def AESGCM(key: bytes):
    return _init_aesgcm()(key)


# ---------------------------------------------------------------- Mach-O 解析与密钥派生
def _find_data_section(sl: bytes):
    ncmds = struct.unpack_from("<I", sl, 16)[0]
    p = 32
    for _ in range(ncmds):
        cmd, cmdsize = struct.unpack_from("<II", sl, p)
        if cmd == 0x19:  # LC_SEGMENT_64
            segname = sl[p + 8 : p + 24].rstrip(b"\x00")
            if segname == b"__DATA":
                nsects = struct.unpack_from("<I", sl, p + 64)[0]
                sp = p + 72
                for _ in range(nsects):
                    sectname = sl[sp : sp + 16].rstrip(b"\x00")
                    if sectname == b"__data":
                        addr, size, offset = struct.unpack_from("<QQI", sl, sp + 32)
                        return addr, size, offset
                    sp += 80
        p += cmdsize
    raise ValueError("Mach-O 切片中找不到 __DATA,__data 节")


def parse_macho(macho: bytes):
    """解析 Universal Mach-O，计算 SBMACHO1 image_digest，并提取双架构的 k1/k2/pinned_idx_hash。"""
    if len(macho) < 0x30:
        raise ValueError("Slotbound 二进制文件过小")
    magic, nfat = struct.unpack_from(">II", macho, 0)
    if magic != 0xCAFEBABE or nfat != 2:
        raise ValueError("Slotbound 不是预期的双架构 Universal Mach-O（x86_64 + arm64）")

    outer = hashlib.sha256()
    outer.update(b"SBMACHO1")
    outer.update(struct.pack("<I", 2))

    seen_cpus = set()
    slice_data = []  # (cputype, slice_file_off, data_sect_off, data_bytes)

    for i in range(nfat):
        cputype, cpusubtype, offset, size, _align = struct.unpack_from(">IIIII", macho, 8 + i * 20)
        if cputype not in (CPU_TYPE_X86_64, CPU_TYPE_ARM64):
            raise ValueError("未知的 Mach-O CPU 类型：%s" % hex(cputype))
        seen_cpus.add(cputype)
        sl = macho[offset : offset + size]
        if len(sl) != size or struct.unpack_from("<I", sl, 0)[0] != 0xFEEDFACF:
            raise ValueError("Mach-O 切片头损坏")

        ncmds, sizeofcmds = struct.unpack_from("<II", sl, 16)
        hdr_end = 32 + sizeofcmds
        p = 32
        lc_sig_off = None
        lc_linkedit_off = None
        for _ in range(ncmds):
            cmd, cmdsize = struct.unpack_from("<II", sl, p)
            if cmd == 0x1D:  # LC_CODE_SIGNATURE
                lc_sig_off = p
            elif cmd == 0x19:  # LC_SEGMENT_64
                if sl[p + 8 : p + 24] == b"__LINKEDIT\x00\x00\x00\x00\x00\x00":
                    lc_linkedit_off = p
            p += cmdsize
        if lc_sig_off is None or lc_linkedit_off is None:
            raise ValueError("Mach-O 切片缺少 LC_CODE_SIGNATURE 或 __LINKEDIT")

        sig_dataoff, _sig_datasize = struct.unpack_from("<II", sl, lc_sig_off + 8)
        if sig_dataoff < hdr_end or sig_dataoff > size:
            raise ValueError("Mach-O 签名偏移异常")

        hdr_copy = bytearray(sl[:hdr_end])
        struct.pack_into("<Q", hdr_copy, lc_sig_off + 8, 0)
        struct.pack_into("<Q", hdr_copy, lc_linkedit_off + 0x20, 0)
        struct.pack_into("<Q", hdr_copy, lc_linkedit_off + 0x30, 0)

        h = hashlib.sha256()
        h.update(hdr_copy)
        h.update(sl[hdr_end:sig_dataoff])
        outer.update(struct.pack("<II", cputype, cpusubtype))
        outer.update(h.digest())

        _addr, dsz, doff = _find_data_section(sl)
        dsec = sl[doff : doff + dsz]
        slice_data.append((cputype, offset, doff, dsec))

    if seen_cpus != {CPU_TYPE_X86_64, CPU_TYPE_ARM64}:
        raise ValueError("Mach-O 未同时包含 x86_64 和 arm64 架构")

    # 通过双架构 __DATA,__data 公共高熵块自动定位 (k1||k2) 与 pinned_idx_hash，不依赖固定偏移
    (_, off0, doff0, d0), (_, off1, doff1, d1) = slice_data[0], slice_data[1]
    k1 = k2 = pinned_hash = None
    pinned_offsets = None
    for p0 in range(0, len(d0) - 64 + 1, 8):
        blk64 = d0[p0 : p0 + 64]
        if blk64[:8] == b"\x00" * 8 or blk64[-8:] == b"\x00" * 8:
            continue
        p1 = d1.find(blk64)
        if p1 < 0:
            continue
        # 在 k1||k2 之后寻找双架构共有的 32 字节 pinned_idx_hash
        for q0 in range(p0 + 64, len(d0) - 32 + 1, 8):
            blk32 = d0[q0 : q0 + 32]
            if blk32[:8] == b"\x00" * 8 or blk32[-8:] == b"\x00" * 8:
                continue
            q1 = d1.find(blk32, p1 + 64)
            if q1 >= 0:
                k1, k2 = blk64[:32], blk64[32:]
                pinned_hash = blk32
                pinned_offsets = [off0 + doff0 + q0, off1 + doff1 + q1]
                break
        if pinned_hash is not None:
            break

    if pinned_hash is None:
        raise ValueError("无法在双架构 __DATA,__data 中定位密钥与索引哈希槽位（游戏版本可能已变化）")

    image_digest = outer.digest()
    xor_sec = bytes(a ^ b for a, b in zip(k1, k2))
    master_key = hashlib.sha256(xor_sec + image_digest).digest()
    return {
        "image_digest": image_digest,
        "master_key": master_key,
        "pinned_idx_hash": pinned_hash,
        "pinned_offsets": pinned_offsets,
    }


# ---------------------------------------------------------------- 解包与打包
def unpack_macos(macho: bytes, pak: bytes):
    if len(pak) < 0x4C or pak[:8] != MAGIC or pak[-0x18:] != pak[:0x18]:
        raise ValueError("Slotbound.sbpak 头/尾不符合 SBMAC006 格式（游戏可能已更新）")
    payload, reserved = struct.unpack_from("<QQ", pak, 8)
    if reserved != 0 or payload + 0x4C != len(pak):
        raise ValueError("Slotbound.sbpak 大小字段不一致")

    minfo = parse_macho(macho)
    m = minfo["master_key"]
    nonce = pak[0x18:0x24]
    tag = pak[0x24:0x34]
    L = struct.unpack_from("<I", pak, 0x34)[0]
    if L < 48 or 0x38 + L > len(pak) - 0x18:
        raise ValueError("Slotbound.sbpak 索引长度异常")
    aad = pak[:0x18] + pak[0x34:0x38]
    try:
        idx_key = hmac.new(m, b"slotbound:index:v6", hashlib.sha256).digest()
        idx = AESGCM(idx_key).decrypt(nonce, pak[0x38 : 0x38 + L] + tag, aad)
    except Exception:
        raise ValueError("索引解密失败：Mach-O 与 Slotbound.sbpak 密钥不匹配，或文件已损坏")

    if hashlib.sha256(idx[:-32]).digest() != minfo["pinned_idx_hash"]:
        raise ValueError("索引头 SHA256 与 Mach-O 预埋哈希不匹配")
    if idx[:8] != IDX_MAGIC or struct.unpack_from("<I", idx, 12)[0] != 0:
        raise ValueError("索引魔数不符合 SBIDX006")

    n = struct.unpack_from("<I", idx, 8)[0]
    base = 0x38 + L
    data_region = pak[base : len(pak) - 0x18]
    if hashlib.sha256(data_region).digest() != idx[-32:]:
        raise ValueError("数据区 SHA256 与索引不符")

    files, p, expect_off, prev = [], 16, 0, None
    for i in range(n):
        nl = struct.unpack_from("<H", idx, p)[0]
        rec = idx[p : p + nl + 0x3E]
        name = rec[2 : 2 + nl]
        off, sz = struct.unpack_from("<QQ", rec, 2 + nl)
        fnonce, h = rec[nl + 0x12 : nl + 0x1E], rec[nl + 0x1E : nl + 0x3E]
        if off != expect_off:
            raise ValueError("文件偏移不连续：%r" % name)
        if i == 0 and name != b"@bootstrap":
            raise ValueError("第一个条目不是 @bootstrap")
        if prev is not None and not prev < name:
            raise ValueError("文件名未严格递增：%r" % name)
        blob = data_region[off : off + 16 + sz]
        k = hmac.new(m, b"slotbound:file:v6" + rec, hashlib.sha256).digest()
        pt = AESGCM(k).decrypt(fnonce, blob[16:] + blob[:16], rec)
        if hashlib.sha256(pt).digest() != h:
            raise ValueError("文件哈希不符：%r" % name)
        files.append((name.decode(), pt))
        p += nl + 0x3E
        expect_off += 16 + sz
        prev = name

    if p != len(idx) - 32 or expect_off != len(data_region):
        raise ValueError("索引/数据区长度不符")
    if not (6 <= len(files[0][1]) <= 0x100000):
        raise ValueError("@bootstrap 大小异常")
    return minfo, files


def repack_macos(macho_template: bytes, files):
    """
    重打包 macOS 版 Slotbound（Mach-O）与 Slotbound.sbpak：
      1) 先构造 idx_prefix（不依赖 master_key）并算出新 pinned_idx_hash；
      2) 将新 pinned_idx_hash 写入 Mach-O 双架构切片；
      3) 用新 Mach-O 重算 image_digest 与新 master_key；
      4) 用新 master_key 加密数据区与完整索引。
    """
    old_info = parse_macho(macho_template)

    entries, per_file, off = [], [], 0
    for name, pt in files:
        nb = name.encode()
        fnonce = os.urandom(12)
        rec = (
            struct.pack("<H", len(nb))
            + nb
            + struct.pack("<QQ", off, len(pt))
            + fnonce
            + hashlib.sha256(pt).digest()
        )
        entries.append(rec)
        per_file.append((rec, fnonce, pt))
        off += 16 + len(pt)

    idx_prefix = IDX_MAGIC + struct.pack("<II", len(files), 0) + b"".join(entries)
    new_pinned = hashlib.sha256(idx_prefix).digest()

    new_macho = bytearray(macho_template)
    for po in old_info["pinned_offsets"]:
        new_macho[po : po + 32] = new_pinned
    new_macho_bytes = bytes(new_macho)

    new_info = parse_macho(new_macho_bytes)
    assert new_info["pinned_idx_hash"] == new_pinned
    m = new_info["master_key"]

    blobs = []
    for rec, fnonce, pt in per_file:
        k = hmac.new(m, b"slotbound:file:v6" + rec, hashlib.sha256).digest()
        ct = AESGCM(k).encrypt(fnonce, pt, rec)  # ct || tag
        blobs.append(ct[-16:] + ct[:-16])

    data_region = b"".join(blobs)
    idx = idx_prefix + hashlib.sha256(data_region).digest()
    L = len(idx)
    hdr = MAGIC + struct.pack("<QQ", 4 + L + len(data_region), 0)
    nonce = os.urandom(12)
    ik = hmac.new(m, b"slotbound:index:v6", hashlib.sha256).digest()
    ct = AESGCM(ik).encrypt(nonce, idx, hdr + struct.pack("<I", L))
    new_pak = b"".join([hdr, nonce, ct[-16:], struct.pack("<I", L), ct[:-16], data_region, hdr])
    return new_macho_bytes, new_pak


# ---------------------------------------------------------------- LuaJIT 2.1 字节码加载器
OPS = (
    "ISLT ISGE ISLE ISGT ISEQV ISNEV ISEQS ISNES ISEQN ISNEN ISEQP ISNEP ISTC ISFC IST ISF ISTYPE ISNUM "
    "MOV NOT UNM LEN ADDVN SUBVN MULVN DIVVN MODVN ADDNV SUBNV MULNV DIVNV MODNV ADDVV SUBVV MULVV DIVVV "
    "MODVV POW CAT KSTR KCDATA KSHORT KNUM KPRI KNIL UGET USETV USETS USETN USETP UCLO FNEW TNEW TDUP GGET "
    "GSET TGETV TGETS TGETB TGETR TSETV TSETS TSETB TSETM TSETR CALLM CALL CALLMT CALLT ITERC ITERN VARG "
    "ISNEXT RETM RET RET0 RET1"
).split()
OP = {n: i for i, n in enumerate(OPS)}
OP["JMP"] = OPS.index("RET1") + 1 + 11


def uleb(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def build_stub(mod_src: bytes, orig: bytes) -> bytes:
    consts = [b"loadstring", mod_src, b"=SlotboundOddsMod", orig]

    def AD(op, a, d):
        return OP[op] | a << 8 | d << 16

    def ABC(op, a, b, c):
        return OP[op] | a << 8 | c << 16 | b << 24

    bc = [
        AD("GGET", 0, 0),
        AD("KSTR", 2, 1),
        AD("KSTR", 3, 2),
        ABC("CALL", 0, 2, 3),
        AD("ISF", 0, 0),
        AD("JMP", 1, 0x8000 + 3),
        AD("KSTR", 2, 3),
        ABC("VARG", 3, 0, 0),
        AD("CALLMT", 0, 1),
        AD("GGET", 0, 0),
        AD("KSTR", 2, 3),
        ABC("CALL", 0, 2, 2),
        ABC("VARG", 2, 0, 0),
        AD("CALLMT", 0, 0),
    ]
    body = bytearray([0x02, 0, 8, 0])
    body += uleb(len(consts)) + uleb(0) + uleb(len(bc))
    body += b"".join(struct.pack("<I", i) for i in bc)
    for c in reversed(consts):
        body += uleb(len(c) + 5) + c
    return b"\x1bLJ\x02\x0a" + uleb(len(body)) + bytes(body) + b"\x00"


def patch_files(files, mod_src: bytes):
    d = dict(files)
    luck = d[TARGET]
    if MARKER in luck:
        raise ValueError("Slotbound.sbpak 已经打过补丁，请基于原版备份重新打包")
    if luck[:3] != b"\x1bLJ" or luck[4] != 0x0A:
        raise ValueError("luck.lua 不是预期的 LuaJIT 2.1 字节码（游戏可能已更新）")
    stub = build_stub(mod_src, luck)

    man = d[MANIFEST]
    old_line = hashlib.sha256(luck).hexdigest().encode() + b"\t" + str(len(luck)).encode() + b"\t" + TARGET.encode()
    if man.count(old_line) != 1:
        raise ValueError("完整性清单中找不到 luck.lua 条目（游戏可能已更新）")
    new_line = hashlib.sha256(stub).hexdigest().encode() + b"\t" + str(len(stub)).encode() + b"\t" + TARGET.encode()
    cur = dict(d)
    cur[TARGET] = stub
    cur[MANIFEST] = man.replace(old_line, new_line)

    chain = []
    pending = [MANIFEST]
    seen = set()
    while pending:
        name = pending.pop(0)
        old_hex = hashlib.sha256(d[name]).hexdigest().encode()
        old_raw = hashlib.sha256(d[name]).digest()
        new_hex = hashlib.sha256(cur[name]).hexdigest().encode()
        new_raw = hashlib.sha256(cur[name]).digest()
        for other in cur:
            if other == name:
                continue
            c = cur[other]
            n = c.count(old_hex) + c.count(old_hex.upper()) + c.count(old_raw)
            if n:
                c = c.replace(old_hex, new_hex).replace(old_hex.upper(), new_hex.upper()).replace(old_raw, new_raw)
                cur[other] = c
                chain.append("%s 中引用 %s 的哈希 x%d" % (other, name, n))
                if other in seen and other != MANIFEST:
                    raise ValueError("哈希链出现循环：" + other)
                seen.add(other)
                pending.append(other)

    changed = [n for n in cur if cur[n] != d[n]]
    for name in changed:
        old_hex = hashlib.sha256(d[name]).hexdigest().encode()
        old_raw = hashlib.sha256(d[name]).digest()
        for other, c in cur.items():
            if old_hex in c or old_hex.upper() in c or old_raw in c:
                raise ValueError("自检失败：%s 仍包含 %s 的旧哈希" % (other, name))
    out = [(name, cur[name]) for name, _ in files]
    return out, {"stub": stub, "changed": changed, "chain": chain}


# ---------------------------------------------------------------- 路径、状态、签名与原子写入
def resource_path(name: str) -> str:
    cands = []
    if getattr(sys, "frozen", False):
        cands.append(os.path.dirname(os.path.abspath(sys.executable)))
        if getattr(sys, "_MEIPASS", None):
            cands.append(sys._MEIPASS)
    cands.append(os.path.dirname(os.path.abspath(__file__)))
    for d in cands:
        q = os.path.join(d, name)
        if os.path.isfile(q):
            return q
    raise PatchError(tr("找不到资源文件：%s", "Resource file not found: %s") % name)


def resolve_paths(target: str | None):
    """解析游戏根目录（含 Slotbound.app）以及内部 Mach-O / sbpak / 备份路径。"""
    if not target:
        target = find_default_game_dir()
        if not target:
            raise PatchError(
                tr(
                    "未自动找到 macOS 版 Slotbound.app。\n"
                    "请手动传入游戏目录，例如：\n"
                    '  python3 slotbound_odds_patcher_mac.py "$HOME/Library/Application Support/Steam/steamapps/common/Slotbound"',
                    "Could not auto-detect macOS Slotbound.app.\n"
                    "Please pass the game directory manually, e.g.:\n"
                    '  python3 slotbound_odds_patcher_mac.py "$HOME/Library/Application Support/Steam/steamapps/common/Slotbound"',
                )
            )

    p = os.path.abspath(os.path.expanduser(target))
    if p.endswith(".app") and os.path.isdir(p):
        app_path = p
        game_dir = os.path.dirname(p)
    else:
        game_dir = p
        app_path = os.path.join(p, "Slotbound.app")

    bin_path = os.path.join(app_path, "Contents", "MacOS", "Slotbound")
    pak_path = os.path.join(app_path, "Contents", "Resources", "Slotbound.sbpak")
    if not os.path.isfile(bin_path) or not os.path.isfile(pak_path):
        raise PatchError(
            tr(
                "目录中未找到 macOS 版 Slotbound.app（需要 Contents/MacOS/Slotbound 与 Contents/Resources/Slotbound.sbpak）：\n  %s",
                "macOS Slotbound.app not found (requires Contents/MacOS/Slotbound and Contents/Resources/Slotbound.sbpak):\n  %s",
            )
            % app_path
        )

    bak_dir = os.path.join(game_dir, BACKUP_DIRNAME)
    return {
        "game_dir": game_dir,
        "app_path": app_path,
        "bin_path": bin_path,
        "pak_path": pak_path,
        "bak_dir": bak_dir,
        "bak_bin": os.path.join(bak_dir, "Slotbound.orig"),
        "bak_pak": os.path.join(bak_dir, "Slotbound.sbpak.orig"),
        "ini_path": os.path.join(game_dir, "SlotboundOddsMod.ini"),
    }


def find_default_game_dir() -> str:
    steam_root = os.path.expanduser("~/Library/Application Support/Steam")
    libs = [steam_root]
    vdf = os.path.join(steam_root, "steamapps", "libraryfolders.vdf")
    if os.path.isfile(vdf):
        try:
            txt = open(vdf, encoding="utf-8", errors="replace").read()
            for m in re.finditer(r'"path"\s+"([^"]+)"', txt):
                libs.append(os.path.normpath(m.group(1)))
        except OSError:
            pass
    for lib in libs:
        cand = os.path.join(lib, "steamapps", "common", "Slotbound")
        if os.path.isfile(os.path.join(cand, "Slotbound.app", "Contents", "Resources", "Slotbound.sbpak")):
            return cand
    return ""


KIND_CN = {
    "missing": "不存在",
    "original": "原版（与 Mach-O 匹配）",
    "modded": "已安装 Mod",
    "invalid": "无法解密（不匹配或已损坏）",
}
KIND_EN = {
    "missing": "missing",
    "original": "original (matches Mach-O)",
    "modded": "mod installed",
    "invalid": "unreadable (version mismatch or corrupted)",
}


def kind_label(kind: str) -> str:
    return KIND_CN[kind] if _is_zh() else KIND_EN[kind]


class BundlePair:
    def __init__(self, bin_path: str, pak_path: str):
        self.bin_path, self.pak_path = bin_path, pak_path
        self.kind, self.err = "missing", ""
        self.macho = self.pak = self.info = self.files = None
        self.sha = None
        if not (os.path.isfile(bin_path) and os.path.isfile(pak_path)):
            return
        self.macho = open(bin_path, "rb").read()
        self.pak = open(pak_path, "rb").read()
        self.sha = hashlib.sha256(self.macho + self.pak).hexdigest()
        try:
            self.info, self.files = unpack_macos(self.macho, self.pak)
            self.kind = "modded" if MARKER in dict(self.files)[TARGET] else "original"
        except Exception as e:
            self.kind, self.err = "invalid", str(e)


def _write_atomic(data: bytes, dest: str, mode: int | None = None):
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    tmp = dest + ".new"
    try:
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if mode is not None:
            os.chmod(tmp, mode)
        os.replace(tmp, dest)
    except PermissionError:
        _rm(tmp)
        raise PatchError("无法写入 %s：权限不足或文件被占用，请先关闭游戏。" % dest)
    except OSError as e:
        _rm(tmp)
        raise PatchError("写入 %s 失败：%s" % (dest, e))


def _rm(path: str):
    try:
        os.remove(path)
    except OSError:
        pass


def _resign_app(app_path: str, log=print):
    # 严禁加 --deep：不能改动 Contents/Frameworks/ 下的 11 个框架，否则会触发 _verify_runtime 失败
    res = subprocess.run(
        ["codesign", "--force", "--sign", "-", app_path],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise PatchError(tr("顶层 ad-hoc 重签名失败：%s", "Top-level ad-hoc re-signing failed: %s") % (res.stderr or res.stdout).strip())
    chk = subprocess.run(
        ["codesign", "--verify", app_path],
        capture_output=True,
        text=True,
    )
    if chk.returncode != 0:
        raise PatchError(tr("代码签名验证失败：%s", "Code signature verification failed: %s") % (chk.stderr or chk.stdout).strip())
    log(tr("顶层 ad-hoc 重签名与校验：通过（未触动 Frameworks）", "Top-level ad-hoc re-sign & verify: OK (Frameworks untouched)"))


def build_patched_macos(src: BundlePair, mod_src: bytes, log=print):
    if MARKER not in mod_src:
        raise PatchError(tr("Mod 源码文件不对（SlotboundOddsMod.lua）", "Invalid mod source file (SlotboundOddsMod.lua)"))
    log(
        tr(
            "解密并校验 %d 个包内文件：通过（加密后端：%s）",
            "Decrypted & verified %d files: OK (crypto backend: %s)",
        )
        % (len(src.files), _AESGCM_BACKEND_NAME)
    )
    new_files, pinfo = patch_files(src.files, mod_src)
    new_macho, new_pak = repack_macos(src.macho, new_files)

    # 完整回读校验
    info2, chk = unpack_macos(new_macho, new_pak)
    assert [n for n, _ in chk] == [n for n, _ in src.files]
    cd = dict(chk)
    assert cd[TARGET] == pinfo["stub"]
    for (n, a_), (_, b_) in zip(src.files, chk):
        if n not in pinfo["changed"]:
            assert a_ == b_, n
    man = cd[MANIFEST]
    assert hashlib.sha256(man).hexdigest().encode() in cd[INTEGRITY]
    assert hashlib.sha256(cd[INTEGRITY]).hexdigest().encode() in cd["main.lua"]
    for line in man.split(b"\n")[2:]:
        if not line:
            continue
        h, sz, name = line.split(b"\t")
        pt = cd[name.decode()]
        assert hashlib.sha256(pt).hexdigest().encode() == h and int(sz) == len(pt), name

    log(tr("改动的文件：", "Modified files: ") + ", ".join(pinfo["changed"]))
    log(
        tr(
            "新包回读校验：通过（Mach-O pinned_idx_hash=%s…，索引/GCM/逐文件 SHA256/完整性清单 %d 项）",
            "Round-trip verification: OK (Mach-O pinned_idx_hash=%s..., index/GCM/SHA-256/%d manifest entries)",
        )
        % (info2["pinned_idx_hash"].hex()[:12], len(man.split(b"\n")) - 2)
    )
    return new_macho, new_pak


def cmd_status(target=None, log=print):
    paths = resolve_paths(target)
    cur = BundlePair(paths["bin_path"], paths["pak_path"])
    bak = BundlePair(paths["bak_bin"], paths["bak_pak"])
    log(tr("游戏目录：", "Game directory: ") + paths["game_dir"])
    log(tr("加密后端：", "Crypto backend: ") + (_AESGCM_BACKEND_NAME or tr("未初始化", "uninitialized")))
    log(tr("当前 Slotbound.app：", "Current Slotbound.app: ") + kind_label(cur.kind) + (("  " + cur.err) if cur.err else ""))
    log(tr("原版备份（%s）：%s", "Original backup (%s): %s") % (BACKUP_DIRNAME, kind_label(bak.kind)))
    if cur.kind == "modded":
        try:
            src = dict(cur.files)[TARGET]
            k = src.find(b'MOD_VERSION = "')
            if k >= 0:
                log(tr("已安装的 Mod 版本：", "Installed mod version: ") + src[k + 15 : src.index(b'"', k + 15)].decode())
        except Exception:
            pass
        log(
            tr("配置文件：", "Config file: ")
            + (paths["ini_path"] if os.path.isfile(paths["ini_path"]) else tr("尚未生成（将使用默认配置）", "not created yet (defaults will be used)"))
        )
        log(tr("结论：Mod 已安装。", "Status: Mod is installed."))
    elif cur.kind == "original":
        log(tr("结论：当前是原版，Mod 未安装。", "Status: Original game, mod not installed."))
    else:
        log(tr("结论：当前游戏包无法解密，可能是游戏版本更新或文件损坏。", "Status: Unable to decrypt game package (game updated or files corrupted)."))
    return cur.kind


def cmd_install(target=None, mod_path=None, dry_run=False, log=print):
    paths = resolve_paths(target)
    mod_src = open(mod_path or resource_path("SlotboundOddsMod.lua"), "rb").read()
    cur = BundlePair(paths["bin_path"], paths["pak_path"])
    bak = BundlePair(paths["bak_bin"], paths["bak_pak"])
    log(tr("游戏目录：", "Game directory: ") + paths["game_dir"])
    log(tr("当前 Slotbound.app：", "Current Slotbound.app: ") + kind_label(cur.kind))
    log(tr("原版备份：", "Original backup: ") + kind_label(bak.kind))

    if cur.kind == "original":
        src = cur
        need_backup = not (bak.kind == "original" and bak.sha == cur.sha)
    elif bak.kind == "original":
        src, need_backup = bak, False
        log(tr("使用已校验的原版备份重新打包", "Rebuilding from verified original backup"))
    elif cur.kind == "modded":
        raise PatchError(
            tr(
                "当前已安装 Mod，但缺少可用的原版备份。\n"
                "请在 Steam 中右键《转运军团》→ 属性 → 已安装文件 → 验证游戏文件的完整性，然后重试。",
                "Mod is currently installed, but no valid original backup was found.\n"
                "In Steam, right-click Slotbound -> Properties -> Installed Files -> Verify integrity of game files, then retry.",
            )
        )
    else:
        raise PatchError(tr("无法解密当前 Slotbound.app：%s", "Cannot decrypt current Slotbound.app: %s") % cur.err)

    new_macho, new_pak = build_patched_macos(src, mod_src, log=log)

    if dry_run:
        log(
            tr(
                "【Dry-Run 演练模式】所有解包、打补丁、重打包与回读校验均已通过，未改动任何游戏文件。",
                "[Dry-Run] Unpack, patch, repack, and round-trip verification all passed. No game files were modified.",
            )
        )
        return

    bin_mode = stat.S_IMODE(os.stat(paths["bin_path"]).st_mode) | 0o111
    pak_mode = stat.S_IMODE(os.stat(paths["pak_path"]).st_mode)

    if need_backup:
        _write_atomic(src.macho, paths["bak_bin"], mode=bin_mode)
        _write_atomic(src.pak, paths["bak_pak"], mode=pak_mode)
        log(tr("已备份原版到：", "Backed up original files to: ") + paths["bak_dir"])

    _write_atomic(new_macho, paths["bin_path"], mode=bin_mode)
    _write_atomic(new_pak, paths["pak_path"], mode=pak_mode)
    _resign_app(paths["app_path"], log=log)

    if not os.path.exists(paths["ini_path"]):
        try:
            default_ini = open(resource_path("SlotboundOddsMod.ini"), "rb").read()
            _write_atomic(default_ini, paths["ini_path"])
            log(tr("已写入默认配置：", "Wrote default config: ") + paths["ini_path"])
        except (PatchError, OSError):
            log(tr("（未写入默认 ini，不影响使用：可在游戏内概率面板调整并保存）", "(Skipped default ini; you can configure and save in-game)"))
    else:
        log(tr("保留已有配置：", "Kept existing config: ") + paths["ini_path"])

    log(
        tr(
            "安装完成！现在可以从 Steam 正常启动《转运军团》，点击右上角「概率设置」或按 F8 打开面板。",
            "Installation complete! Launch Slotbound from Steam and click 'Odds Settings' (top-right) or press F8.",
        )
    )


def cmd_restore(target=None, log=print):
    paths = resolve_paths(target)
    cur = BundlePair(paths["bin_path"], paths["pak_path"])
    bak = BundlePair(paths["bak_bin"], paths["bak_pak"])
    log(tr("当前 Slotbound.app：", "Current Slotbound.app: ") + kind_label(cur.kind))
    log(tr("原版备份：", "Original backup: ") + kind_label(bak.kind))
    if cur.kind == "original":
        log(tr("当前已经是原版，无需恢复。", "Already original, nothing to restore."))
        return
    if bak.kind != "original":
        raise PatchError(
            tr(
                "找不到有效的原版备份。\n"
                "请在 Steam 中右键《转运军团》→ 属性 → 已安装文件 → 验证游戏文件的完整性。",
                "No valid original backup found.\n"
                "In Steam, right-click Slotbound -> Properties -> Installed Files -> Verify integrity of game files.",
            )
        )
    bin_mode = stat.S_IMODE(os.stat(paths["bin_path"]).st_mode) | 0o111
    pak_mode = stat.S_IMODE(os.stat(paths["pak_path"]).st_mode)
    _write_atomic(bak.macho, paths["bin_path"], mode=bin_mode)
    _write_atomic(bak.pak, paths["pak_path"], mode=pak_mode)
    _resign_app(paths["app_path"], log=log)
    log(tr("已恢复原版 Slotbound.app（配置文件 SlotboundOddsMod.ini 与备份均已保留）。", "Restored original Slotbound.app (config and backup preserved)."))


def run_interactive_menu(target=None, mod_path=None):
    print("==========================================")
    print(tr(" 转运军团 (Slotbound) 概率 Mod · macOS 原生版", " Slotbound Odds Mod · macOS Native"))
    print("==========================================")
    print(tr("1) 安装 / 更新 Mod", "1) Install / Update Mod"))
    print(tr("2) 检查安装状态", "2) Check Status"))
    print(tr("3) 仅演练校验 (Dry-Run，不改动游戏文件)", "3) Dry-Run Verify (no game files modified)"))
    print(tr("4) 恢复原版", "4) Restore Original"))
    print(tr("0) 退出", "0) Exit"))
    print("")
    try:
        choice = input(tr("请输入选项 [1/2/3/4/0]: ", "Enter choice [1/2/3/4/0]: ")).strip()
    except EOFError:
        return
    try:
        if choice == "1":
            cmd_install(target, mod_path=mod_path, dry_run=False)
        elif choice == "2":
            cmd_status(target)
        elif choice == "3":
            cmd_install(target, mod_path=mod_path, dry_run=True)
        elif choice == "4":
            cmd_restore(target)
        elif choice == "0":
            return
        else:
            print(tr("无效选项", "Invalid choice"))
    except PatchError as e:
        print(tr("[失败] ", "[Error] ") + str(e), file=sys.stderr)
    print("")
    try:
        input(tr("按回车键关闭窗口...", "Press Enter to close..."))
    except EOFError:
        pass


def main():
    global _LANG_OVERRIDE
    ap = argparse.ArgumentParser(description="Slotbound Odds Mod macOS Native Installer / 转运军团概率 Mod macOS 安装器")
    ap.add_argument("target", nargs="?", help="Game directory or Slotbound.app path (auto-detected by default)")
    ap.add_argument("--status", action="store_true", help="Check installation status")
    ap.add_argument("--restore", action="store_true", help="Restore original files")
    ap.add_argument("--dry-run", action="store_true", help="Run full unpack/patch/repack/verify without modifying files")
    ap.add_argument("--menu", action="store_true", help="Open interactive terminal menu")
    ap.add_argument("--mod", help="Custom SlotboundOddsMod.lua path")
    ap.add_argument("--lang", choices=("zh", "en"), help="Force CLI language (zh or en)")
    a = ap.parse_args()
    if a.lang:
        _LANG_OVERRIDE = a.lang
    if a.menu or (getattr(sys, "frozen", False) and len(sys.argv) == 1):
        run_interactive_menu(a.target, mod_path=a.mod)
        return
    try:
        if a.status:
            cmd_status(a.target)
        elif a.restore:
            cmd_restore(a.target)
        else:
            cmd_install(a.target, mod_path=a.mod, dry_run=a.dry_run)
    except PatchError as e:
        print(tr("[失败] ", "[Error] ") + str(e), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
