import h5py
import numpy as np
from pyproj import CRS, Transformer

from watchtower.radar import tiles as T


def _file(path, signal_mm=25.0):
    crs = CRS.from_epsg(32611)
    x = 300000.0 + 30.0 * np.arange(600)
    y = 4100000.0 - 30.0 * np.arange(520)
    disp = np.full((520, 600), 0.002, np.float32)          # 2 mm everywhere
    disp[304:320, 400:416] += signal_mm / 1000.0            # one 480 m cell moves
    mask = np.ones((520, 600), np.uint8)
    mask[256:272, 256:272] = 0                              # one cell fully masked
    with h5py.File(path, "w") as h:
        h["x"], h["y"] = x, y
        h.create_dataset("spatial_ref", data=0).attrs["crs_wkt"] = crs.to_wkt()
        for n, a in (("displacement", disp), ("short_wavelength_displacement", disp - 0.002), ("recommended_mask", mask),
                     ("temporal_coherence", np.full((520, 600), 0.9, np.float32)),
                     ("connected_component_labels", np.ones((520, 600), np.uint16)),
                     ("corrections/ionospheric_delay", np.zeros((520, 600), np.float32)),
                     ("corrections/solid_earth_tide", np.full((520, 600), 0.001, np.float32))):
            h.create_dataset(n, data=a, chunks=(256, 256) if a.ndim == 2 else None, compression="gzip")
    lon, lat = Transformer.from_crs(crs, "EPSG:4326", always_xy=True).transform(x[407], y[307])
    return lon, lat


def test_tile_keeps_block_grid_and_separates_site_from_background(tmp_path):
    lon, lat = _file(tmp_path / "p.nc")
    with h5py.File(tmp_path / "p.nc", "r") as h:
        t = T.read_tile(h, lon, lat)
    assert (t["row"], t["col"], t["block_row"], t["block_col"]) == (307, 407, 256, 256)
    g = t["displacement"]
    assert g.shape == (16, 16) and g[0, 0] == T.NODATA                 # the masked cell is missing, not filled
    assert g[3, 9] == 270               # 27.0 mm in tenths
    site, bg, n = T.site_and_background(g, t["row"], t["col"], t["block_row"], t["block_col"], inner=0)
    assert abs(site - 27.0) < 0.11 and abs(bg - 2.0) < 0.11 and n > 100
    assert t["short_wavelength_displacement"][3, 9] == 250 and t["component"] == 1
    assert abs(t["solid_earth_tide_m"] - 0.001) < 1e-6
