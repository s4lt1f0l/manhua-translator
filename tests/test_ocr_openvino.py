import numpy as np

from mt.ocr_openvino import StaticSession


class Cpu:
    """Stands in for RapidOCR's own session."""
    calls = 0

    def __call__(self, x):
        self.calls += 1
        return np.zeros((len(x), 1, 1), np.float32)

    def get_character_list(self):
        return ["a"]


def make(rec):
    shapes = []

    def compile_shape(shape):
        shapes.append(shape)
        # recognizer stand-in: one time step per 8 px, two "characters"; the score is the first pixel of the step
        return lambda x: np.stack([x[:, 0, 0, ::8], -x[:, 0, 0, ::8]], axis=-1)
    return StaticSession(Cpu(), compile_shape, rec), shapes


def test_recognizer_pads_to_a_bucket_and_crops_the_padding():
    s, shapes = make(rec=True)
    x = np.ones((3, 3, 48, 330), np.float32)
    x[1] = 2
    y = s(x)
    assert shapes == [(1, 3, 48, 480)]  # one fixed shape for all three lines
    assert y.shape == (3, 42, 2)  # ceil(330 / 8) steps, not 480 / 8
    assert y[:, 0, 0].tolist() == [1, 2, 1]
    idx, score = s.infer_argmax(x)
    assert idx.shape == (3, 42) and score[1, 0] == 2


def test_very_wide_line_goes_to_the_cpu_session():
    s, shapes = make(rec=True)
    s(np.ones((1, 3, 48, 3000), np.float32))
    assert shapes == [] and s.fallback.calls == 1


def test_detector_compiles_only_repeated_shapes():
    s, shapes = make(rec=False)
    big, last = np.ones((1, 3, 1600, 800), np.float32), np.ones((1, 3, 736, 800), np.float32)
    for x in (big, big, big, last):
        s(x)
    assert shapes == [(1, 3, 1600, 800)] and s.fallback.calls == 2


def test_other_attributes_come_from_the_original_session():
    assert make(rec=True)[0].get_character_list() == ["a"]
