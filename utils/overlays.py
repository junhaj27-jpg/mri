"""Shared viewer overlay renderer, extracted from backend/server.py."""
import io
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np


def mask_rgba(mask_slice):
    binary = np.asarray(mask_slice) > .5
    rgba = np.zeros((*binary.shape, 4), dtype=np.float32)
    rgba[binary] = (1.0, .88, 0.0, .35)
    return rgba


def draw_slice_png(image, mask_slice=None):
    fig, ax = plt.subplots(figsize=(7, 7), dpi=120)
    ax.imshow(image, cmap='gray', vmin=0, vmax=1)
    if mask_slice is not None:
        ax.imshow(mask_rgba(mask_slice))
    ax.axis('off')
    fig.tight_layout(pad=0)
    buffer = io.BytesIO()
    fig.savefig(buffer, format='png', bbox_inches='tight', pad_inches=0)
    plt.close(fig)
    return buffer.getvalue()
