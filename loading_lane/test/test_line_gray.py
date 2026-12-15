import numpy as np

from loading_lane.node import line_gray


def test_only_black_stays_dark():
    px = np.array([[[0, 0, 0],          # black lane line
                    [235, 235, 235],    # floor
                    [204, 0, 0],        # red dimension arrow
                    [30, 80, 230],      # blue waiting line
                    [40, 160, 60]]],    # green parking
                  dtype=np.uint8)
    g = line_gray(px)[0]
    assert g[0] < 50
    assert all(v > 150 for v in g[2:])
