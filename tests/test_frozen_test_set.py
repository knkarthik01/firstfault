"""The pre-registered test set must regenerate byte for byte. Any generator change (new stories, fixes from the
audit, a v2 split) has to leave this hash alone, or the reported results stop being reproducible."""

from firstfault import generator as G

FROZEN_TEST_SHA256 = "834d617e60dc16aa8c69cd9ac3fd86bcbbb6b3254886ed2f23b7390a0d5a49ed"   # preregistration.md


def test_frozen_test_set_regenerates_exactly():
    test = G.build(G.TEST_TEMPLATES, 240, 388, "test")
    assert len(test) == 1504
    assert G.dataset_hash(test) == FROZEN_TEST_SHA256
