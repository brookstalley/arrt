"""A JPEG reduced for a smaller use is decoded at twice the box it is fitted to, never at the box itself.

Pillow's `draft` decodes a JPEG at a reduced DCT scale, which averages blocks
rather than resampling them. Asked for exactly the fitted size, the decoder does
all the reducing and a detailed picture aliases; asked for twice it, the
resampler has the margin `reducing_gap` gives it elsewhere. A square box asked of
a square image is the case that lost the margin: the fitted box is the square.
"""

import math
from io import BytesIO

import pytest
from PIL import Image, ImageChops, ImageStat
from PIL.JpegImagePlugin import JpegImageFile

from arrt.library.acquisition import mat
from arrt.library.services.imaging import DRAFT_HEADROOM, encode_downscaled

#: The fidelity below which a reduction reads as aliased against a full decode
#: resampled and encoded the same way. Measured over `_detailed` (noise with a
#: stripe every third column): a square 1920 px image reduced to 240 px scores
#: about 47 dB drafted at twice the box and about 37 dB drafted at the box itself.
_PSNR_FLOOR_DB = 45.0


def _detailed(width: int, height: int) -> bytes:
    """A JPEG whose detail is finer than the reduced size can hold, so aliasing shows."""
    image = Image.effect_noise((width, height), 80).convert("RGB")
    pixels = image.load()
    assert pixels is not None
    for x in range(0, width, 3):
        for y in range(height):
            red, green, blue = pixels[x, y]
            pixels[x, y] = (255 - red, green, blue)
    buffer = BytesIO()
    image.save(buffer, format="JPEG", quality=95)
    return buffer.getvalue()


def _psnr(first: Image.Image, second: Image.Image) -> float:
    difference = ImageStat.Stat(ImageChops.difference(first, second))
    mse = sum(value * value for value in difference.rms) / len(difference.rms)
    return math.inf if mse == 0 else 20 * math.log10(255 / math.sqrt(mse))


def _fully_decoded(data: bytes, max_edge: int, *, quality: int) -> Image.Image:
    """The reduction with no draft at all, then encoded as `encode_downscaled` encodes: what fidelity is judged against."""
    with Image.open(BytesIO(data)) as image:
        frame = image.convert("RGB")
    frame.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
    buffer = BytesIO()
    frame.save(buffer, format="JPEG", quality=quality, optimize=True)
    with Image.open(buffer) as encoded:
        return encoded.convert("RGB")


@pytest.fixture
def decoded_at(monkeypatch):
    """The size each JPEG was decoded at, after its draft: the evidence of how far the decoder reduced it."""
    sizes: list[tuple[int, int]] = []
    real_draft = JpegImageFile.draft

    def draft(self, mode, size):
        answer = real_draft(self, mode, size)
        sizes.append(self.size)
        return answer

    monkeypatch.setattr(JpegImageFile, "draft", draft)
    return sizes


def test_a_square_image_reduced_is_as_faithful_as_a_full_decode_resampled():
    data = _detailed(1920, 1920)

    reduced = encode_downscaled(BytesIO(data), max_edge=240, quality=100)

    with Image.open(BytesIO(reduced.data)) as image:
        assert _psnr(image.convert("RGB"), _fully_decoded(data, 240, quality=100)) >= _PSNR_FLOOR_DB


@pytest.mark.parametrize(
    ("width", "height", "decoded", "fitted"),
    [
        (1920, 1920, (480, 480), (240, 240)),
        (1280, 1920, (320, 480), (160, 240)),
        (1920, 1280, (480, 320), (240, 160)),
    ],
    ids=["square", "portrait", "landscape"],
)
def test_the_decoder_reduces_to_twice_the_fitted_box_and_no_further(decoded_at, width, height, decoded, fitted):
    reduced = encode_downscaled(BytesIO(_detailed(width, height)), max_edge=240, quality=90)

    assert decoded_at == [decoded]
    assert (reduced.width, reduced.height) == fitted
    assert DRAFT_HEADROOM == 2


def test_an_image_already_within_twice_its_box_is_decoded_whole(decoded_at):
    encode_downscaled(BytesIO(_detailed(400, 300)), max_edge=240, quality=90)

    assert decoded_at == [(400, 300)]


def test_the_mat_engine_s_image_and_its_fallback_are_decoded_with_the_same_headroom(tmp_path, decoded_at):
    path = tmp_path / "square.jpg"
    path.write_bytes(_detailed(2048, 2048))

    mat.MatEngine(None, image_max_edge=256).choose(path)
    # What a model is shown, at the engine's own edge: the image a mat call bills for.
    mat.MatEngine(None, image_max_edge=200)._encode(path)

    # Twice the fallback's 256 px is 512, a quarter of 2048; twice the engine's 200
    # is 400, and the smallest scale holding it is the same quarter. At the box
    # itself, each would have been decoded at an eighth, 256.
    assert decoded_at == [(512, 512), (512, 512)]
