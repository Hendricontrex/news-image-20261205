"""ttffont.py — fresh pure-Python TrueType rasterizer (stdlib only).

Parses cmap (format 4 / 12), head, hhea, hmtx, maxp, loca, glyf.
Renders glyphs with 4x4 supersampled scanline coverage (non-zero winding).
Deterministic: no network, no wall clock, no randomness.
"""

import math
import struct

SS = 4  # supersampling factor per axis


def _u16(b, o):
    return struct.unpack_from(">H", b, o)[0]


def _i16(b, o):
    return struct.unpack_from(">h", b, o)[0]


def _i8(b, o):
    return struct.unpack_from(">b", b, o)[0]


def _u32(b, o):
    return struct.unpack_from(">I", b, o)[0]


def _f2dot14(b, o):
    return _i16(b, o) / 16384.0


class Font:
    """One TTF face. Glyph bitmaps are cached per (codepoint, pixel size)."""

    def __init__(self, path):
        with open(path, "rb") as f:
            self.data = f.read()
        d = self.data
        num_tables = _u16(d, 4)
        self.tables = {}
        for i in range(num_tables):
            off = 12 + 16 * i
            tag = d[off:off + 4].decode("latin-1")
            self.tables[tag] = (_u32(d, off + 8), _u32(d, off + 12))
        self.upem = _u16(d, self._off("head") + 18)
        self.index_to_loc = _i16(d, self._off("head") + 50)
        self.num_glyphs = _u16(d, self._off("maxp") + 4)
        self.num_hmetrics = _u16(d, self._off("hhea") + 34)
        self._cmap = {}
        self._build_cmap()
        self._outline_cache = {}
        self._render_cache = {}
        self._adv_cache = {}

    def _off(self, tag):
        return self.tables[tag][0]

    # ---------------------------------------------------------------- cmap
    def _build_cmap(self):
        base = self._off("cmap")
        n = _u16(self.data, base + 2)
        best = None
        for i in range(n):
            plat = _u16(self.data, base + 4 + 8 * i)
            enc = _u16(self.data, base + 6 + 8 * i)
            sub = base + _u32(self.data, base + 8 + 8 * i)
            fmt = _u16(self.data, sub)
            score = 0
            if fmt == 4:
                score = 3 if (plat, enc) == (3, 1) else 2
            elif fmt == 12:
                score = 1
            if score and (best is None or score > best[0]):
                best = (score, sub, fmt)
        if best is None:
            raise ValueError("no usable cmap subtable")
        _, sub, fmt = best
        self._cmap_fmt = fmt
        if fmt == 4:
            self._cmap4 = sub
        else:
            self._cmap12 = sub

    def glyph_index(self, cp):
        g = self._cmap.get(cp)
        if g is not None:
            return g
        if self._cmap_fmt == 4:
            g = self._cmap4_lookup(cp)
        else:
            g = self._cmap12_lookup(cp)
        self._cmap[cp] = g
        return g

    def has(self, cp):
        return self.glyph_index(cp) != 0

    def _cmap4_lookup(self, cp):
        d = self.data
        sub = self._cmap4
        seg_count = _u16(d, sub + 6) // 2
        end_base = sub + 14
        start_base = end_base + 2 * seg_count + 2
        delta_base = start_base + 2 * seg_count
        range_base = delta_base + 2 * seg_count
        for i in range(seg_count):
            end = _u16(d, end_base + 2 * i)
            if cp > end:
                continue
            start = _u16(d, start_base + 2 * i)
            if cp < start:
                return 0
            delta = _i16(d, delta_base + 2 * i)
            ro = _u16(d, range_base + 2 * i)
            if ro == 0:
                return (cp + delta) & 0xFFFF
            glyph = _u16(d, range_base + 2 * i + ro + 2 * (cp - start))
            if glyph == 0:
                return 0
            return (glyph + delta) & 0xFFFF
        return 0

    def _cmap12_lookup(self, cp):
        d = self.data
        sub = self._cmap12
        n = _u32(d, sub + 12)
        base = sub + 16
        lo, hi = 0, n - 1
        while lo <= hi:
            mid = (lo + hi) // 2
            s = _u32(d, base + 12 * mid)
            e = _u32(d, base + 12 * mid + 4)
            if cp < s:
                hi = mid - 1
            elif cp > e:
                lo = mid + 1
            else:
                return _u32(d, base + 12 * mid + 8) + (cp - s)
        return 0

    # ------------------------------------------------------------- metrics
    def advance(self, cp, px):
        gid = self.glyph_index(cp)
        key = (gid, px)
        a = self._adv_cache.get(key)
        if a is None:
            a = self._advance_units(gid) * px / self.upem
            self._adv_cache[key] = a
        return a

    def _advance_units(self, gid):
        hmtx = self._off("hmtx")
        if gid < self.num_hmetrics:
            return _u16(self.data, hmtx + 4 * gid)
        return _u16(self.data, hmtx + 4 * (self.num_hmetrics - 1))

    def width(self, text, px):
        return sum(self.advance(ord(c), px) for c in text)

    # ------------------------------------------------------------ outlines
    def _glyph_offset(self, gid):
        loca = self._off("loca")
        if self.index_to_loc == 0:
            o0 = 2 * _u16(self.data, loca + 2 * gid)
            o1 = 2 * _u16(self.data, loca + 2 * gid + 2)
        else:
            o0 = _u32(self.data, loca + 4 * gid)
            o1 = _u32(self.data, loca + 4 * gid + 4)
        return o0, o1

    def outline(self, gid):
        """List of contours; each contour is [(x, y, on_curve)] in font
        units. Composite glyphs are expanded recursively."""
        out = self._outline_cache.get(gid)
        if out is not None:
            return out
        d = self.data
        o0, o1 = self._glyph_offset(gid)
        if o1 <= o0:
            self._outline_cache[gid] = []
            return []
        g = self._off("glyf") + o0
        n_contours = _i16(d, g)
        if n_contours >= 0:
            out = self._simple_outline(g, n_contours)
        else:
            out = self._composite_outline(g)
        self._outline_cache[gid] = out
        return out

    def _simple_outline(self, g, n_contours):
        d = self.data
        if n_contours == 0:
            return []
        end_pts = [_u16(d, g + 10 + 2 * i) for i in range(n_contours)]
        n_points = end_pts[-1] + 1
        ins_len = _u16(d, g + 10 + 2 * n_contours)
        p = g + 10 + 2 * n_contours + 2 + ins_len
        flags = []
        while len(flags) < n_points:
            fl = d[p]
            p += 1
            flags.append(fl)
            if fl & 0x08:  # repeat flag
                rep = d[p]
                p += 1
                flags.extend([fl] * rep)
        flags = flags[:n_points]
        xs = []
        x = 0
        for fl in flags:
            if fl & 0x02:  # x-short vector
                dx = d[p]
                p += 1
                if not (fl & 0x10):
                    dx = -dx
            elif fl & 0x10:  # x same as previous
                dx = 0
            else:
                dx = _i16(d, p)
                p += 2
            x += dx
            xs.append(x)
        ys = []
        y = 0
        for fl in flags:
            if fl & 0x04:  # y-short vector
                dy = d[p]
                p += 1
                if not (fl & 0x20):
                    dy = -dy
            elif fl & 0x20:  # y same as previous
                dy = 0
            else:
                dy = _i16(d, p)
                p += 2
            y += dy
            ys.append(y)
        contours = []
        start = 0
        for end in end_pts:
            contour = [(xs[i], ys[i], bool(flags[i] & 0x01))
                       for i in range(start, end + 1)]
            contours.append(contour)
            start = end + 1
        return contours

    def _composite_outline(self, g):
        d = self.data
        p = g + 10
        contours = []
        while True:
            flags = _u16(d, p)
            comp_gid = _u16(d, p + 2)
            p += 4
            if flags & 0x0001:  # args are words
                a1 = _i16(d, p)
                a2 = _i16(d, p + 2)
                p += 4
            else:
                a1 = _i8(d, p)
                a2 = _i8(d, p + 1)
                p += 2
            if not (flags & 0x0002):
                raise ValueError("composite point matching unsupported")
            dx, dy = a1, a2
            if flags & 0x0008:      # uniform scale
                s = _f2dot14(d, p)
                p += 2
                m = (s, 0.0, 0.0, s)
            elif flags & 0x0040:    # x/y scale
                sx = _f2dot14(d, p)
                sy = _f2dot14(d, p + 2)
                p += 4
                m = (sx, 0.0, 0.0, sy)
            elif flags & 0x0080:    # 2x2 matrix
                m = (_f2dot14(d, p), _f2dot14(d, p + 2),
                     _f2dot14(d, p + 4), _f2dot14(d, p + 6))
                p += 8
            else:
                m = (1.0, 0.0, 0.0, 1.0)
            for contour in self.outline(comp_gid):
                new = []
                for (x, y, on) in contour:
                    nx = m[0] * x + m[2] * y + dx
                    ny = m[1] * x + m[3] * y + dy
                    new.append((nx, ny, on))
                contours.append(new)
            if not (flags & 0x0020):  # MORE_COMPONENTS
                break
        return contours

    # -------------------------------------------------------- rasterizing
    def _flatten(self, contours, scale):
        """Flatten all contours to edges [(x0,y0,x1,y1)] in pixel coords,
        y down, origin at the glyph baseline."""
        edges = []

        def quad(x0, y0, cx, cy, x1, y1):
            spread = (abs(cx - x0) + abs(cy - y0)
                      + abs(x1 - cx) + abs(y1 - cy))
            k = int(spread / 2.0) + 2
            if k < 3:
                k = 3
            if k > 24:
                k = 24
            px, py = x0, y0
            for i in range(1, k + 1):
                t = i / k
                mt = 1.0 - t
                qx = mt * mt * x0 + 2 * mt * t * cx + t * t * x1
                qy = mt * mt * y0 + 2 * mt * t * cy + t * t * y1
                if qx != px or qy != py:
                    edges.append((px, py, qx, qy))
                px, py = qx, qy

        for contour in contours:
            if not contour:
                continue
            pts = [(x * scale, -y * scale, on) for (x, y, on) in contour]
            n = len(pts)
            if pts[-1][2]:
                cur = (pts[-1][0], pts[-1][1])
            else:
                cur = ((pts[-1][0] + pts[0][0]) / 2.0,
                       (pts[-1][1] + pts[0][1]) / 2.0)
            start = cur
            prev_off = None
            for i in range(n):
                x, y, on = pts[i]
                if on:
                    if prev_off is not None:
                        quad(cur[0], cur[1], prev_off[0], prev_off[1], x, y)
                    elif x != cur[0] or y != cur[1]:
                        edges.append((cur[0], cur[1], x, y))
                    cur = (x, y)
                    prev_off = None
                else:
                    if prev_off is not None:
                        mx = (prev_off[0] + x) / 2.0
                        my = (prev_off[1] + y) / 2.0
                        quad(cur[0], cur[1], prev_off[0], prev_off[1], mx, my)
                        cur = (mx, my)
                    prev_off = (x, y)
            if prev_off is not None:
                quad(cur[0], cur[1], prev_off[0], prev_off[1],
                     start[0], start[1])
            elif start != cur:
                edges.append((cur[0], cur[1], start[0], start[1]))
        return edges

    def render_glyph(self, cp, px):
        """Return (w, h, xoff, yoff, alpha_bytes) for one glyph, or None
        for an empty glyph (e.g. space). The bitmap's top-left goes at
        (pen_x + xoff, baseline_y + yoff)."""
        key = (cp, px)
        if key in self._render_cache:
            return self._render_cache[key]
        gid = self.glyph_index(cp)
        contours = self.outline(gid)
        scale = px / self.upem
        edges = self._flatten(contours, scale)
        if not edges:
            self._render_cache[key] = None
            return None
        xs = [e[0] for e in edges] + [e[2] for e in edges]
        ys = [e[1] for e in edges] + [e[3] for e in edges]
        x0 = math.floor(min(xs))
        x1 = math.ceil(max(xs))
        y0 = math.floor(min(ys))
        y1 = math.ceil(max(ys))
        w = x1 - x0
        h = y1 - y0
        if w <= 0 or h <= 0:
            self._render_cache[key] = None
            return None
        cov = [0.0] * (w * h)
        sub = SS
        for sr in range(h * sub):
            y = y0 + (sr + 0.5) / sub
            row = sr // sub
            crossings = []
            for (ex0, ey0, ex1, ey1) in edges:
                if (ey0 <= y < ey1) or (ey1 <= y < ey0):
                    t = (y - ey0) / (ey1 - ey0)
                    cx = ex0 + t * (ex1 - ex0)
                    crossings.append((cx, 1 if ey1 > ey0 else -1))
            if not crossings:
                continue
            crossings.sort()
            winding = 0
            for i in range(len(crossings) - 1):
                winding += crossings[i][1]
                if winding != 0:
                    xa = crossings[i][0]
                    xb = crossings[i + 1][0]
                    if xb <= xa:
                        continue
                    lo = xa if xa > x0 else float(x0)
                    hi = xb if xb < x1 else float(x1)
                    p0 = int(math.floor(lo))
                    p1 = int(math.ceil(hi))
                    base = row * w - x0
                    for pxx in range(p0, p1):
                        ov = (pxx + 1 if pxx + 1 < hi else hi) - (pxx if pxx > lo else lo)
                        if ov > 0:
                            cov[base + pxx] += ov / sub
        alpha = bytes(min(255, int(c * 255 + 0.5)) for c in cov)
        res = (w, h, x0, y0, alpha)
        self._render_cache[key] = res
        return res
