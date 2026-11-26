"""A small QR code encoder (byte mode, error correction level M, versions 1 to 10), standard library only.

The helper shows the iPhone's address as a QR code so nobody has to type an IP address on a 4-inch keyboard.
`matrix(text)` returns rows of booleans (True is a dark module); `svg()` and `terminal()` draw it.
"""

# version: (error correction codewords per block, [(blocks, data codewords per block), ...])
_BLOCKS = {
    1: (10, [(1, 16)]), 2: (16, [(1, 28)]), 3: (26, [(1, 44)]), 4: (18, [(2, 32)]), 5: (24, [(2, 43)]),
    6: (16, [(4, 27)]), 7: (18, [(4, 31)]), 8: (22, [(2, 38), (2, 39)]), 9: (22, [(3, 36), (2, 37)]),
    10: (26, [(4, 43), (1, 44)]),
}
_ALIGN = {1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34], 7: [6, 22, 38], 8: [6, 24, 42],
          9: [6, 26, 46], 10: [6, 28, 50]}

# GF(256) with the QR polynomial x^8 + x^4 + x^3 + x^2 + 1
_EXP = [0] * 512
_LOG = [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _x
    _LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _mul(a, b):
    return 0 if a == 0 or b == 0 else _EXP[_LOG[a] + _LOG[b]]


def _ec(data, count):
    """Reed-Solomon remainder: `count` error correction codewords for `data`."""
    gen = [1]
    for i in range(count):
        nxt = [0] * (len(gen) + 1)
        for j, g in enumerate(gen):
            nxt[j] ^= g
            nxt[j + 1] ^= _mul(g, _EXP[i])
        gen = nxt
    rem = [0] * count
    for byte in data:
        factor = byte ^ rem[0]
        rem = rem[1:] + [0]
        for j in range(count):
            rem[j] ^= _mul(gen[j + 1], factor)
    return rem


def _capacity(version):
    return sum(blocks * size for blocks, size in _BLOCKS[version][1])


def _codewords(data, version):
    capacity = _capacity(version)
    bits = [0, 1, 0, 0]  # byte mode
    count_bits = 8 if version < 10 else 16
    bits += [(len(data) >> i) & 1 for i in range(count_bits - 1, -1, -1)]
    for byte in data:
        bits += [(byte >> i) & 1 for i in range(7, -1, -1)]
    bits += [0] * min(4, capacity * 8 - len(bits))
    bits += [0] * (-len(bits) % 8)
    words = [int(''.join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    pad = 0
    while len(words) < capacity:
        words.append((0xEC, 0x11)[pad % 2])
        pad += 1

    ec_count, groups = _BLOCKS[version]
    blocks, pos = [], 0
    for number, size in groups:
        for _ in range(number):
            blocks.append(words[pos:pos + size])
            pos += size
    ec_blocks = [_ec(block, ec_count) for block in blocks]
    out = []
    for i in range(max(len(b) for b in blocks)):
        out += [b[i] for b in blocks if i < len(b)]
    for i in range(ec_count):
        out += [b[i] for b in ec_blocks]
    return out


def _bch(value, poly, total_bits, data_bits):
    rem = value << (total_bits - data_bits)
    top = 1 << (total_bits - 1)
    for i in range(data_bits):
        if rem & (top >> i):
            rem ^= poly << (data_bits - 1 - i)
    return (value << (total_bits - data_bits)) | rem


_MASKS = [
    lambda r, c: (r + c) % 2 == 0, lambda r, c: r % 2 == 0, lambda r, c: c % 3 == 0, lambda r, c: (r + c) % 3 == 0,
    lambda r, c: (r // 2 + c // 3) % 2 == 0, lambda r, c: (r * c) % 2 + (r * c) % 3 == 0,
    lambda r, c: ((r * c) % 2 + (r * c) % 3) % 2 == 0, lambda r, c: ((r + c) % 2 + (r * c) % 3) % 2 == 0,
]


def _base(version):
    """The function patterns: (modules, reserved), both size x size."""
    size = 17 + 4 * version
    m = [[False] * size for _ in range(size)]
    reserved = [[False] * size for _ in range(size)]

    def put(r, c, dark):
        m[r][c] = dark
        reserved[r][c] = True

    for r0, c0 in ((0, 0), (0, size - 7), (size - 7, 0)):
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = r0 + dr, c0 + dc
                if 0 <= r < size and 0 <= c < size:
                    ring = max(abs(dr - 3), abs(dc - 3))
                    put(r, c, ring != 2 and ring <= 3)
    centres = _ALIGN[version]
    for r0 in centres:
        for c0 in centres:
            if reserved[r0][c0]:
                continue  # the three that would sit on a finder pattern
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    put(r0 + dr, c0 + dc, max(abs(dr), abs(dc)) != 1)
    for i in range(8, size - 8):
        if not reserved[6][i]:
            put(6, i, i % 2 == 0)
        if not reserved[i][6]:
            put(i, 6, i % 2 == 0)
    put(size - 8, 8, True)  # the dark module
    for i in range(9):  # format information, filled in per mask
        for r, c in ((8, i), (i, 8)):
            reserved[r][c] = True
    for i in range(8):
        reserved[8][size - 1 - i] = True
        reserved[size - 1 - i][8] = True
    if version >= 7:
        info = _bch(version, 0x1F25, 18, 6)
        for i in range(18):
            bit = bool((info >> i) & 1)
            put(i // 3, size - 11 + i % 3, bit)
            put(size - 11 + i % 3, i // 3, bit)
    return m, reserved


def _place(m, reserved, words):
    size = len(m)
    bits = []
    for word in words:
        bits += [(word >> i) & 1 for i in range(7, -1, -1)]
    k = 0
    col = size - 1
    upward = True
    while col > 0:
        if col == 6:
            col -= 1  # the timing column is skipped
        rows = range(size - 1, -1, -1) if upward else range(size)
        for r in rows:
            for c in (col, col - 1):
                if not reserved[r][c]:
                    m[r][c] = bool(bits[k]) if k < len(bits) else False
                    k += 1
        upward = not upward
        col -= 2


def _format(m, mask):
    size = len(m)
    info = _bch(mask, 0x537, 15, 5) ^ 0x5412  # level M is 00, so the five data bits are just the mask number
    bit = lambda i: bool((info >> i) & 1)
    for i in range(6):
        m[i][8] = bit(i)
    m[7][8], m[8][8], m[8][7] = bit(6), bit(7), bit(8)
    for i in range(9, 15):
        m[8][14 - i] = bit(i)
    for i in range(8):
        m[8][size - 1 - i] = bit(i)
    for i in range(8, 15):
        m[size - 15 + i][8] = bit(i)
    m[size - 8][8] = True


def _penalty(m):
    size = len(m)
    score = 0
    lines = [row for row in m] + [[m[r][c] for r in range(size)] for c in range(size)]
    for line in lines:
        run = 1
        for i in range(1, size):
            if line[i] == line[i - 1]:
                run += 1
            else:
                if run >= 5:
                    score += run - 2
                run = 1
        if run >= 5:
            score += run - 2
        for i in range(size - 10):
            window = line[i:i + 11]
            if window in ([True, False, True, True, True, False, True, False, False, False, False],
                          [False, False, False, False, True, False, True, True, True, False, True]):
                score += 40
    for r in range(size - 1):
        for c in range(size - 1):
            if m[r][c] == m[r][c + 1] == m[r + 1][c] == m[r + 1][c + 1]:
                score += 3
    dark = sum(sum(row) for row in m)
    score += int(abs(dark * 100 / (size * size) - 50) / 5) * 10
    return score


def matrix(text, mask=None):
    """The QR code for `text` as rows of booleans. Raises ValueError when it is too long for version 10."""
    data = text.encode('utf-8')
    version = next((v for v in range(1, 11) if len(data) + (2 if v < 10 else 3) <= _capacity(v)), None)
    if version is None:
        raise ValueError('text too long for a QR code')
    words = _codewords(data, version)
    best = None
    for number in (range(8) if mask is None else [mask]):
        m, reserved = _base(version)
        _place(m, reserved, words)
        size = len(m)
        for r in range(size):
            for c in range(size):
                if not reserved[r][c] and _MASKS[number](r, c):
                    m[r][c] = not m[r][c]
        _format(m, number)
        score = _penalty(m)
        if best is None or score < best[0]:
            best = (score, m)
    return best[1]


def svg(text, quiet=4):
    m = matrix(text)
    size = len(m) + 2 * quiet
    path = ''.join(f'M{c + quiet} {r + quiet}h1v1h-1z' for r, row in enumerate(m) for c, dark in enumerate(row) if dark)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" shape-rendering="crispEdges">'
            f'<rect width="{size}" height="{size}" fill="#fff"/><path d="{path}" fill="#000"/></svg>')


def terminal(text, quiet=2):
    """Two modules per character row. The colours are set explicitly (black on white), so the code is the right way
    round whether the terminal is dark or light: a camera does not read an inverted QR code reliably."""
    m = matrix(text)
    size = len(m)
    at = lambda r, c: 0 <= r < size and 0 <= c < size and m[r][c]
    lines = []
    for r in range(-quiet, size + quiet, 2):
        line = ''
        for c in range(-quiet, size + quiet):
            top, bottom = at(r, c), at(r + 1, c)
            line += '\u2588' if top and bottom else '\u2580' if top else '\u2584' if bottom else ' '
        lines.append('\x1b[30;107m' + line + '\x1b[0m')
    return '\n'.join(lines)
