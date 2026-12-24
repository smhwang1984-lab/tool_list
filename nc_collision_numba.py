# -*- coding: utf-8 -*-
"""nc_collision의 홀더-소재 검사 커널(Numba, v2.9.6). numba가 없으면 nc_collision이 numpy로 계산한다.

식과 순서는 nc_collision._under_depth와 같다. 다른 점은 속도용 건너뛰기뿐이다: 소재를 BLOCK x BLOCK 칸
묶음으로 나눠 묶음마다 가장 높은 칸을 기억하고, 홀더 아랫면보다 낮은 묶음은 통째로 넘긴다. 소재는 낮아지기만
하므로 기억한 값이 오래돼도 놓치는 칸은 없다(다시 훑을 때 새로 적는다)."""
import math

import numpy as np
from numba import njit

import nc_sim_numba

BLOCK = 16


@njit(cache=True, nogil=True)
def _under(heights, bmax, x0, y0, res, ax, ay, az, bx, by, bz, radius, zb, tool_radius, best):
    ny, nx = heights.shape
    dx = bx - ax
    dy = by - ay
    dz = bz - az
    floor_z = min(az, bz) + zb
    ix0 = max(np.int64(math.floor((min(ax, bx) - radius - x0) / res)), 0)
    ix1 = min(np.int64(math.ceil((max(ax, bx) + radius - x0) / res)), nx - 1)
    iy0 = max(np.int64(math.floor((min(ay, by) - radius - y0) / res)), 0)
    iy1 = min(np.int64(math.ceil((max(ay, by) + radius - y0) / res)), ny - 1)
    if ix0 > ix1 or iy0 > iy1:
        return best
    r2 = radius * radius + 1e-9
    t2 = tool_radius * tool_radius + 1e-9
    len2 = dx * dx + dy * dy
    still = len2 < 1e-18
    for jb in range(iy0 // BLOCK, iy1 // BLOCK + 1):
        for ib in range(ix0 // BLOCK, ix1 // BLOCK + 1):
            if bmax[jb, ib] - floor_z <= best or bmax[jb, ib] <= floor_z:
                continue
            j0, j1 = jb * BLOCK, min(jb * BLOCK + BLOCK, ny)
            i0, i1 = ib * BLOCK, min(ib * BLOCK + BLOCK, nx)
            top = -np.inf
            for yy in range(j0, j1):
                py = (y0 + yy * res) - ay
                for xx in range(i0, i1):
                    h = np.float64(heights[yy, xx])
                    if h > top:
                        top = h
                    if h - floor_z <= best or h <= floor_z:
                        continue
                    if xx < ix0 or xx > ix1 or yy < iy0 or yy > iy1:
                        continue
                    px = (x0 + xx * res) - ax
                    if still:
                        d2 = px * px + py * py
                        if d2 > r2 or d2 <= t2:
                            continue
                        low = min(az, bz)
                    else:
                        foot = (px * dx + py * dy) / len2
                        qx = px - foot * dx
                        qy = py - foot * dy
                        d2 = qx * qx + qy * qy
                        if d2 > r2:
                            continue
                        half = math.sqrt((r2 - d2) / len2)
                        lo = max(foot - half, 0.0)
                        hi = min(foot + half, 1.0)
                        if d2 <= t2:
                            thalf = math.sqrt((t2 - d2) / len2)
                            if foot + thalf >= 0.0 and foot - thalf <= 1.0:
                                if foot - thalf <= 0.0:
                                    continue
                                hi = min(hi, foot - thalf)
                        if lo > hi:
                            continue
                        low = az + dz * (hi if dz < 0 else lo)
                    pen = h - (low + zb)
                    if pen > best:
                        best = pen
            bmax[jb, ib] = top
    return best


@njit(cache=True, nogil=True)
def _scan(heights, colors, bmax, x0, y0, res, zlo, ztop, P0, P1, slot, rapid, faces, face_off,
          lut, loff, lrad, linv, lprof, clearance, depth, near, rapid_depth):
    ny, nx = heights.shape
    hit = np.zeros(1, dtype=np.bool_)
    color = np.zeros(1, dtype=np.int16)
    one = np.zeros(1, dtype=np.int32)
    for m in range(P0.shape[0]):
        t = slot[m]
        if t < 0 or lrad[t] <= 0.0:
            continue
        ax, ay, az = P0[m, 0], P0[m, 1], P0[m, 2]
        bx, by, bz = P1[m, 0], P1[m, 1], P1[m, 2]
        zmin = min(az, bz)
        for k in range(face_off[t], face_off[t + 1]):
            radius, zb = faces[k, 0], faces[k, 1]
            if zmin + zb - clearance >= ztop:
                continue
            near[m] = _under(heights, bmax, x0, y0, res, ax, ay, az, bx, by, bz, radius + clearance,
                             zb - clearance, lrad[t], near[m])
            if near[m] > 0.0 and zmin + zb < ztop:
                depth[m] = _under(heights, bmax, x0, y0, res, ax, ay, az, bx, by, bz, radius, zb,
                                  lrad[t], depth[m])
        if zmin >= ztop:
            continue
        one[0] = t
        if rapid[m]:
            r = lrad[t]
            ix0 = max(np.int64(math.floor((min(ax, bx) - r - x0) / res)), 0)
            ix1 = min(np.int64(math.ceil((max(ax, bx) + r - x0) / res)), nx - 1)
            iy0 = max(np.int64(math.floor((min(ay, by) - r - y0) / res)), 0)
            iy1 = min(np.int64(math.ceil((max(ay, by) + r - y0) / res)), ny - 1)
            if ix0 > ix1 or iy0 > iy1:
                continue
            before = heights[iy0:iy1 + 1, ix0:ix1 + 1].copy()
        nc_sim_numba.cut_chunk(heights, colors, x0, y0, res, zlo, ztop, P0[m:m + 1], P1[m:m + 1], one, color,
                               lut, loff, lrad, linv, lprof, hit)
        if rapid[m]:
            deepest = 0.0
            for yy in range(iy0, iy1 + 1):
                for xx in range(ix0, ix1 + 1):
                    drop = np.float64(before[yy - iy0, xx - ix0]) - np.float64(heights[yy, xx])
                    if drop > deepest:
                        deepest = drop
            rapid_depth[m] = deepest


def pack(stock, tools, holders):
    """파이썬 목록을 커널이 받는 배열로 바꾼다."""
    faces, face_off = [], [0]
    luts, loff, lrad, linv, lprof = [], [], [], [], []
    pos = 0
    for tool, holder in zip(tools, holders):
        if tool is None:
            lut, inv, radius, profile = np.zeros(2), 0.0, 0.0, None
        else:
            lut, inv = tool.radial_lut(stock.resolution)
            radius, profile = tool.radius, tool.profile_params()
            faces.extend(holder or ())
        face_off.append(len(faces))
        luts.append(lut)
        loff.append(pos)
        pos += len(lut)
        lrad.append(radius)
        linv.append(inv)
        lprof.append((-1.0, 0.0, 0.0) if profile is None else profile[:3])
    blocks = ((stock.ny + BLOCK - 1) // BLOCK, (stock.nx + BLOCK - 1) // BLOCK)
    return {
        'bmax': np.full(blocks, float(np.float32(stock.ztop))),
        'faces': np.array(faces, dtype=np.float64).reshape(-1, 2), 'face_off': np.array(face_off, dtype=np.int64),
        'lut': np.concatenate(luts) if luts else np.zeros(2), 'loff': np.array(loff, dtype=np.int64),
        'lrad': np.array(lrad, dtype=np.float64), 'linv': np.array(linv, dtype=np.float64),
        'lprof': np.array(lprof, dtype=np.float64).reshape(-1, 3),
    }


def scan(stock, packed, p0, p1, slot, rapid, clearance, depth, near, rapid_depth):
    _scan(stock.heights, stock.color_ids, packed['bmax'], stock.x0, stock.y0, stock.resolution, stock.zlo,
          stock.ztop, p0, p1, np.ascontiguousarray(slot, dtype=np.int64), np.ascontiguousarray(rapid, dtype=np.bool_),
          packed['faces'], packed['face_off'], packed['lut'], packed['loff'], packed['lrad'], packed['linv'],
          packed['lprof'], float(clearance), depth, near, rapid_depth)
