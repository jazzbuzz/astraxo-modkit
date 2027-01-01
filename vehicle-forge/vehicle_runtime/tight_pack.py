"""Packs the game's list of all vehicles into the room it has, within seconds (Astra XO Modkit).

That file has no byte to spare, and every car adds to it. Ordinary zlib comes out about one percent too big. Vehicle Forge
therefore packs the whole of it with zopfli, on one processor core, and that took minutes before the first start with a new
car. Here it is cut into pieces of a megabyte, just where zopfli starts afresh anyway, and all cores work on them at once.
Each piece is taken from zlib or from zopfli, whichever made it smaller.
"""
from concurrent.futures import ThreadPoolExecutor
import os
import zlib

PIECE = 1_000_000               # zopfli's own limit for one round of work (ZOPFLI_MASTER_BLOCK_SIZE)
FLUSH = b"\x00\x00\xff\xff"     # the end of an empty stored block. After it the next piece begins on a whole byte
END = b"\x03\x00"               # an empty last block
ORDER = (16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15)
LONG = (0,) * 8 + tuple(n for n in range(1, 6) for _ in range(4)) + (0, 0, 0)           # extra bits of the length codes 257 to 287
FAR = (0, 0) + tuple(n for n in range(14) for _ in range(2))                             # and of the distance codes 0 to 29


def pack(body, room, workers=None):
    """A zlib stream of `body`, at most `room` bytes long if that is possible at all. The caller checks both."""
    workers = workers or max(2, min(8, (os.cpu_count() or 2) - 1))
    count = max(1, -(-len(body) // PIECE))
    with ThreadPoolExecutor(workers) as pool:
        best = list(pool.map(lambda n: _zlib(body, n), range(count)))
        soft = [n for n in range(count) if len(best[n]) < .97 * len(body[n * PIECE:(n + 1) * PIECE])]          # the others are packed already
        for iterations in (2, 15):
            if 2 + sum(map(len, best)) + len(END) + 4 <= room:
                break
            for n, better in zip(soft, pool.map(lambda n: _zopfli(body, n, iterations), soft)):
                best[n] = min(best[n], better, key=len)
    return b"\x78\xda" + b"".join(best) + END + zlib.adler32(body).to_bytes(4, "big")


GAIN = 118_000                  # bytes zopfli takes off what zlib makes of the game's list, at least: 124,000 to 126,000 were measured, nearly all of it on what the game itself has in there


def fits(body, room, workers=None):
    """Will pack() get it into this room? A look of two seconds, where pack() itself would try for minutes before it gives up."""
    with ThreadPoolExecutor(workers or max(2, min(8, (os.cpu_count() or 2) - 1))) as pool:
        return 2 + sum(len(b) for b in pool.map(lambda n: _zlib(body, n), range(max(1, -(-len(body) // PIECE))))) + len(END) + 4 - GAIN <= room


def _zlib(body, n):
    at = n * PIECE
    known = {"zdict": body[max(0, at - 32768):at]} if n else {}
    c = zlib.compressobj(9, zlib.DEFLATED, -15, 9, zlib.Z_DEFAULT_STRATEGY, **known)
    return c.compress(body[at:at + PIECE]) + c.flush(zlib.Z_SYNC_FLUSH)


def _zopfli(body, n, iterations):
    import zopfli.zlib
    raw = zopfli.zlib.compress(body[n * PIECE:(n + 1) * PIECE], numiterations=iterations)[2:-4]
    last, end = last_block(raw)
    out = bytearray(raw)
    out[last >> 3] &= ~(1 << (last & 7))                    # not the last block of the whole any more
    return bytes(out).ljust((end + 3 + 7) // 8, b"\0") + FLUSH


# ------------------------------------------------------------------ finding the last block of a finished stream

def _table(lengths, value):
    """What to do for each of the 32768 ways the next 15 bits can look: value(symbol, bits) of the code they begin with."""
    import numpy as np
    out, code = np.zeros(32768, np.uint16), 0
    for bits in range(1, 16):
        for symbol, length in enumerate(lengths):
            if length == bits:
                out[int(format(code, f"0{bits}b")[::-1], 2)::1 << bits] = value(symbol, bits)
                code += 1
        code <<= 1
    return memoryview(out)


def last_block(raw):
    """(the bit where the last block begins, the bit after its end). The stream is walked through, nothing is unpacked."""
    import numpy as np
    a = np.frombuffer(raw + bytes(8), np.uint8).astype(np.uint32)
    words = a[:-3] | a[1:-2] << 8 | a[2:-1] << 16 | a[3:] << 24
    w = memoryview((words[:, None] >> np.arange(8, dtype=np.uint32)).reshape(-1))            # the next 25 bits at every single bit
    p = 0
    while True:
        begin, final, kind = p, w[p] & 1, w[p] >> 1 & 3
        p += 3
        if kind == 0:
            p = (p + 7) // 8 * 8
            p += 32 + 8 * (w[p] & 0xffff)
        else:
            if kind == 1:
                literals, distances = [8] * 144 + [9] * 112 + [7] * 24 + [8] * 8, [5] * 30
            else:
                many, far, codes = (w[p] & 31) + 257, (w[p] >> 5 & 31) + 1, (w[p] >> 10 & 15) + 4
                p += 14
                short = [0] * 19
                for i in range(codes):
                    short[ORDER[i]] = w[p] & 7
                    p += 3
                table, lengths = _table(short, lambda symbol, bits: symbol << 4 | bits), []
                while len(lengths) < many + far:
                    symbol, bits = table[w[p] & 32767] >> 4, table[w[p] & 32767] & 15
                    p += bits
                    if symbol < 16:
                        lengths.append(symbol)
                    else:
                        extra, least = {16: (2, 3), 17: (3, 3), 18: (7, 11)}[symbol]
                        lengths += [lengths[-1] if symbol == 16 else 0] * (least + (w[p] & (1 << extra) - 1))
                        p += extra
                literals, distances = lengths[:many], lengths[many:]
            one = _table(literals, lambda symbol, bits: bits << 2 if symbol < 256 else bits << 2 | 1 if symbol == 256 else bits + LONG[symbol - 257] << 2 | 2)
            two = _table(distances, lambda symbol, bits: bits + FAR[symbol])
            while True:
                step = one[w[p] & 32767]
                p += step >> 2
                if step & 3:
                    if step & 1:
                        break
                    p += two[w[p] & 32767]
        if final:
            return begin, p
