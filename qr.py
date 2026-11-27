"""Small QR code generator (byte mode, error correction M, versions 1-6)."""

# version: (data codewords per block, number of blocks, ecc codewords per block)
_TABLE = {1: (16, 1, 10), 2: (28, 1, 16), 3: (44, 1, 26),
          4: (32, 2, 18), 5: (43, 2, 24), 6: (27, 4, 16)}
_ALIGN = {1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34]}


def _gf_mul(x, y):
    z = 0
    for i in reversed(range(8)):
        z = (z << 1) ^ ((z >> 7) * 0x11D)
        z ^= ((y >> i) & 1) * x
    return z


def _rs_divisor(degree):
    result = [0] * (degree - 1) + [1]
    root = 1
    for _ in range(degree):
        for j in range(degree):
            result[j] = _gf_mul(result[j], root)
            if j + 1 < degree:
                result[j] ^= result[j + 1]
        root = _gf_mul(root, 2)
    return result


def _rs_remainder(data, divisor):
    result = [0] * len(divisor)
    for b in data:
        factor = b ^ result.pop(0)
        result.append(0)
        for i, coef in enumerate(divisor):
            result[i] ^= _gf_mul(coef, factor)
    return result


def _codewords(text):
    data = text.encode("utf-8")
    for version in range(1, 7):
        per_block, blocks, ecc_len = _TABLE[version]
        capacity = per_block * blocks
        if len(data) + 2 <= capacity:
            break
    else:
        raise ValueError("text too long for this QR generator")

    bits = [0, 1, 0, 0] + [(len(data) >> i) & 1 for i in reversed(range(8))]
    for byte in data:
        bits += [(byte >> i) & 1 for i in reversed(range(8))]
    bits += [0] * min(4, capacity * 8 - len(bits))
    bits += [0] * (-len(bits) % 8)
    words = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    pad = 0xEC
    while len(words) < capacity:
        words.append(pad)
        pad ^= 0xEC ^ 0x11

    divisor = _rs_divisor(ecc_len)
    data_blocks = [words[i * per_block:(i + 1) * per_block] for i in range(blocks)]
    ecc_blocks = [_rs_remainder(b, divisor) for b in data_blocks]
    out = [b[i] for i in range(per_block) for b in data_blocks]
    out += [b[i] for i in range(ecc_len) for b in ecc_blocks]
    return version, out


class _Grid:
    def __init__(self, version):
        self.size = version * 4 + 17
        self.dark = [[False] * self.size for _ in range(self.size)]
        self.func = [[False] * self.size for _ in range(self.size)]

    def set(self, x, y, dark):
        self.dark[y][x] = dark
        self.func[y][x] = True


def _draw_functions(g, version):
    n = g.size
    for i in range(n):
        g.set(6, i, i % 2 == 0)
        g.set(i, 6, i % 2 == 0)
    for cx, cy in ((3, 3), (n - 4, 3), (3, n - 4)):
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                x, y = cx + dx, cy + dy
                if 0 <= x < n and 0 <= y < n:
                    g.set(x, y, max(abs(dx), abs(dy)) not in (2, 4))
    pos = _ALIGN[version]
    last = len(pos) - 1
    for i, ax in enumerate(pos):
        for j, ay in enumerate(pos):
            if (i, j) in ((0, 0), (0, last), (last, 0)):
                continue
            for dy in range(-2, 3):
                for dx in range(-2, 3):
                    g.set(ax + dx, ay + dy, max(abs(dx), abs(dy)) != 1)
    _draw_format(g, 0)


def _draw_format(g, mask):
    n = g.size
    data = (0 << 3) | mask            # level M = 00
    rem = data
    for _ in range(10):
        rem = (rem << 1) ^ ((rem >> 9) * 0x537)
    bits = ((data << 10) | rem) ^ 0x5412
    bit = lambda i: (bits >> i) & 1 == 1
    for i in range(6):
        g.set(8, i, bit(i))
    g.set(8, 7, bit(6))
    g.set(8, 8, bit(7))
    g.set(7, 8, bit(8))
    for i in range(9, 15):
        g.set(14 - i, 8, bit(i))
    for i in range(8):
        g.set(n - 1 - i, 8, bit(i))
    for i in range(8, 15):
        g.set(8, n - 15 + i, bit(i))
    g.set(8, n - 8, True)


def _draw_data(g, words):
    n, i, total = g.size, 0, len(words) * 8
    right = n - 1
    while right >= 1:
        if right == 6:
            right = 5
        for vert in range(n):
            for j in range(2):
                x = right - j
                upward = ((right + 1) & 2) == 0
                y = n - 1 - vert if upward else vert
                if not g.func[y][x] and i < total:
                    g.dark[y][x] = (words[i >> 3] >> (7 - (i & 7))) & 1 == 1
                    i += 1
        right -= 2


_MASKS = [
    lambda x, y: (x + y) % 2 == 0,
    lambda x, y: y % 2 == 0,
    lambda x, y: x % 3 == 0,
    lambda x, y: (x + y) % 3 == 0,
    lambda x, y: (x // 3 + y // 2) % 2 == 0,
    lambda x, y: x * y % 2 + x * y % 3 == 0,
    lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0,
    lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0,
]


def _apply_mask(g, m):
    f = _MASKS[m]
    for y in range(g.size):
        for x in range(g.size):
            if not g.func[y][x] and f(x, y):
                g.dark[y][x] = not g.dark[y][x]


def _penalty(rows):
    n, score = len(rows), 0
    for line_set in (rows, [list(c) for c in zip(*rows)]):
        for line in line_set:
            run = 1
            for a, b in zip(line, line[1:]):
                if a == b:
                    run += 1
                else:
                    if run >= 5:
                        score += run - 2
                    run = 1
            if run >= 5:
                score += run - 2
    for y in range(n - 1):
        for x in range(n - 1):
            if rows[y][x] == rows[y][x + 1] == rows[y + 1][x] == rows[y + 1][x + 1]:
                score += 3
    dark = sum(map(sum, rows))
    score += abs(dark * 20 - n * n * 10) // (n * n) * 10
    return score


def make(text):
    """Return a square list of rows; True means a dark module."""
    version, words = _codewords(text)
    best = None
    for m in range(8):
        g = _Grid(version)
        _draw_functions(g, version)
        _draw_data(g, words)
        _apply_mask(g, m)
        _draw_format(g, m)
        p = _penalty(g.dark)
        if best is None or p < best[0]:
            best = (p, g.dark)
    return best[1]
